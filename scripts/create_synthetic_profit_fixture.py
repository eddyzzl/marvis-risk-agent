"""Create a deterministic, explicitly synthetic profit comparison bundle.

Run from the repository with its development environment:
    conda run -n py_313 python scripts/create_synthetic_profit_fixture.py \
        --output-dir workspace/eval/synthetic-profit-20261113

This calls the production calculators without invoking a model, touching a task
database, adopting a strategy, or claiming historical/production acceptance.
Existing nonempty output directories are preserved.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
import sys

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from marvis.agent.presenters.strategy_lifecycle import _render_backtest_strategy  # noqa: E402
from marvis.packs.strategy.backtest import backtest_strategy  # noqa: E402
from marvis.packs.strategy.dsl import StrategyAction, StrategySpec  # noqa: E402
from marvis.packs.strategy.pricing import PricingParams, limit_pricing_matrix  # noqa: E402
from marvis.packs.strategy.profit import ProfitParams, profit_calc, profit_convention  # noqa: E402
from marvis.packs.strategy.strategy import build_strategy  # noqa: E402
from marvis.packs.strategy.typed_backtest import StrategyBacktestResult, run_typed_backtest  # noqa: E402


PD_PERCENTAGES = (2, 4, 6, 8, 10, 12, 15, 18, 22, 26, 30, 34, 40)
SOURCE = {
    "kind": "synthetic",
    "synthetic_only": True,
    "generation": "fixed risk bands; no random sampling or external data",
    "acceptance_scope": "本地合成算例，不代表真实历史策略、真实客户或生产验收",
}


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_bytes(json_bytes(value))


def synthetic_input() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "source_kind": "synthetic",
            "loan_id": f"SYN-R{band:02d}-{row + 1:03d}",
            "risk_band": f"R{band:02d}",
            "ead": 10_000.0,
            "pd": percentage / 100.0,
            "good_score": 1000 - percentage * 10,
            # A deterministic illustrative label, not an observed performance.
            "synthetic_bad_flag": int(row < percentage),
            "annual_rate": 0.24,
            "funding_rate": 0.04,
            "lgd": 0.6,
            "operating_cost_per_loan": 50.0,
            "term_months": 12,
            "pd_horizon_months": 12,
        }
        for band, percentage in enumerate(PD_PERCENTAGES, start=1)
        for row in range(100)
    ])


def _params(frame: pd.DataFrame, timing: float) -> ProfitParams:
    fields = ("annual_rate", "funding_rate", "lgd", "operating_cost_per_loan",
              "term_months", "pd_horizon_months")
    if any(frame[field].nunique() != 1 for field in fields):
        raise ValueError("This example requires constant loan economics across the input rows")
    values = {field: float(frame[field].iloc[0]) for field in fields}
    for field in ("term_months", "pd_horizon_months"):
        values[field] = int(values[field])
    return ProfitParams(**values, default_timing_fraction=timing)


def calculate_scenario(frame: pd.DataFrame, timing: float) -> dict:
    params = _params(frame, timing)
    scores = sorted(frame.good_score.unique().tolist())
    edges = [scores[0] - 1] + [(a + b) / 2 for a, b in zip(scores, scores[1:])] + [scores[-1] + 1]
    pricing = limit_pricing_matrix(
        frame, score_col="good_score", pd_col="pd", band_edges=edges,
        limit_grid=[float(frame.ead.iloc[0])], rate_grid=[params.annual_rate],
        params=PricingParams(
            lgd=params.lgd, funding_rate=params.funding_rate, term_months=params.term_months,
            cost_per_loan=params.operating_cost_per_loan, default_timing_fraction=timing,
            pd_horizon_months=params.pd_horizon_months,
        ),
    )
    cutoffs = []
    for score in scores:
        strategy = replace(build_strategy(
            "approval", [{"condition": f"good_score < {score}", "decision": "reject"}],
            score_col="good_score", default_decision="approve",
            description="合成示例：仅用于比较利润口径，不得采纳为生产策略",
        ), id=f"synthetic-approve-score-ge-{score}")
        result = backtest_strategy(
            frame, strategy, target_col="synthetic_bad_flag", profit_params=params,
            ead_col="ead", pd_col="pd",
        )
        cutoffs.append({
            "minimum_good_score": score,
            "maximum_approved_pd": float(frame.loc[frame.good_score >= score, "pd"].max()),
            "result": asdict(result),
        })
    best = max(cutoffs, key=lambda row: (row["result"]["expected_profit"], row["minimum_good_score"]))
    return {
        "source": SOURCE,
        "scenario": "old_full_interest_reproduction" if timing == 1.0 else "new_half_interest",
        "note": "两组均调用现行计算器；fraction=1.0 显式复现旧算法，不能把本次输出冒充历史产物。",
        "profit_params": asdict(params),
        "profit_convention": profit_convention(
            default_timing_fraction=timing, pd_horizon_months=params.pd_horizon_months,
            term_months=params.term_months,
        ),
        "overall_profit": asdict(profit_calc(
            frame, segment_col=None, ead_col="ead", pd_col="pd", params=params,
        )[0]),
        "profit_by_risk_band": [asdict(row) for row in profit_calc(
            frame, segment_col="risk_band", ead_col="ead", pd_col="pd", params=params,
        )],
        "limit_pricing": asdict(pricing),
        "cutoff_backtests": cutoffs,
        "best_cutoff": best,
    }


def _comparisons(frame: pd.DataFrame, old: dict, new: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    bands = []
    for old_band, new_band in zip(old["profit_by_risk_band"], new["profit_by_risk_band"]):
        group = frame.loc[frame.risk_band == old_band["segment"]]
        pd_value = float(group.pd.iloc[0])
        old_cell, new_cell = [
            next(cell for cell in scenario["limit_pricing"]["matrix"] if math.isclose(cell["pd"], pd_value))
            for scenario in (old, new)
        ]
        bands.append({
            "source_kind": "synthetic", "risk_band": old_band["segment"],
            "pd": pd_value, "good_score": int(group.good_score.iloc[0]), "count": len(group),
            "old_net_profit": old_band["net_profit"], "new_net_profit": new_band["net_profit"],
            "profit_reduction": old_band["net_profit"] - new_band["net_profit"],
            "old_profit_per_loan": old_band["net_profit"] / len(group),
            "new_profit_per_loan": new_band["net_profit"] / len(group),
            "old_roa": old_band["roa"], "new_roa": new_band["roa"],
            "old_pricing_profit": old_cell["expected_profit"],
            "new_pricing_profit": new_cell["expected_profit"],
            "old_pricing_feasible": old_cell["feasible"], "new_pricing_feasible": new_cell["feasible"],
        })
    cutoffs = [{
        "source_kind": "synthetic", "minimum_good_score": old_row["minimum_good_score"],
        "maximum_approved_pd": old_row["maximum_approved_pd"],
        "approved_count": old_row["result"]["approved_count"],
        "approval_rate": old_row["result"]["approval_rate"],
        "synthetic_approved_bad_rate": old_row["result"]["approved_bad_rate"],
        "old_expected_profit": old_row["result"]["expected_profit"],
        "new_expected_profit": new_row["result"]["expected_profit"],
        "old_optimal": old_row["minimum_good_score"] == old["best_cutoff"]["minimum_good_score"],
        "new_optimal": new_row["minimum_good_score"] == new["best_cutoff"]["minimum_good_score"],
    } for old_row, new_row in zip(old["cutoff_backtests"], new["cutoff_backtests"])]
    return pd.DataFrame(bands), pd.DataFrame(cutoffs)


def _legacy_roundtrip(output_dir: Path, frame: pd.DataFrame) -> dict:
    # Construct a NEW synthetic fixture in the historical shape; this is not a
    # recovered historical artifact. The read proof below never rewrites it.
    example = frame.loc[frame.pd == 0.1].tail(1).reset_index(drop=True)
    params = _params(example, 1.0)
    result = run_typed_backtest(
        example, StrategySpec(strategy_type="pricing", rules=(),
                              default_action=StrategyAction(type="pricing", value=params.annual_rate)),
        strategy_id="synthetic-legacy-pricing-one-loan", target_col="synthetic_bad_flag",
        economics_inputs={
            "ead": float(example.ead.iloc[0]), "pd": float(example.pd.iloc[0]),
            "lgd": params.lgd, "funding_rate": params.funding_rate,
            "term_months": params.term_months, "operating_cost_per_loan": params.operating_cost_per_loan,
            "default_timing_fraction": 1.0,
        },
    ).to_dict()
    result["normalized_input"].pop("profit_convention")
    for key in ("economics_input_kinds", "economics_input_evidence"):
        result["normalized_input"][key].pop("default_timing_fraction")
    result["warnings"] = []
    path = output_dir / "synthetic_legacy_profit_artifact.json"
    _write_json(path, result)
    before = path.read_bytes()
    loaded = StrategyBacktestResult.from_dict(json.loads(before)).to_dict()
    readback = json_bytes(loaded)
    rendered = _render_backtest_strategy(loaded)[0]
    (output_dir / "synthetic_legacy_readback.json").write_bytes(readback)
    (output_dir / "synthetic_legacy_display.txt").write_text("合成旧格式夹具\n" + rendered + "\n", encoding="utf-8")
    return {
        "source": {**SOURCE, "construction": "newly generated legacy-format fixture, never a real historical artifact",
                   "synthetic_input_loan_id": example.loan_id.iloc[0]},
        "reader": "StrategyBacktestResult.from_dict(...).to_dict()",
        "source_file_sha256_before": sha256(before),
        "source_file_sha256_after": sha256(path.read_bytes()),
        "readback_sha256": sha256(readback),
        "source_file_unchanged": before == path.read_bytes(),
        "readback_bytes_identical": before == readback,
        "no_formula_metadata_injected": "profit_convention" not in loaded["normalized_input"],
        "old_formula_label_shown": "旧利润口径（违约户计全额利息）" in rendered,
        "retained_net_profit": loaded["economics"]["profit"],
    }


def _report(frame: pd.DataFrame, old: dict, new: dict, bands: pd.DataFrame,
            cutoffs: pd.DataFrame, legacy: dict, checks: dict) -> str:
    old_best, new_best = old["best_cutoff"], new["best_cutoff"]
    old_score, new_score = old_best["minimum_good_score"], new_best["minimum_good_score"]
    old_choice = cutoffs.loc[cutoffs.minimum_good_score == old_score].iloc[0]
    new_choice = cutoffs.loc[cutoffs.minimum_good_score == new_score].iloc[0]
    hand = bands.loc[bands.pd == 0.1].iloc[0]
    marginal = bands.loc[bands.pd == 0.3].iloc[0]
    lines = [
        "# 合成利润口径对比", "",
        "**本材料全部为确定性合成数据，不是真实历史策略或客户数据，也不构成生产策略建议。**", "",
        f"实际计算结果：旧口径最优最低分为 **{old_score}**，新口径为 **{new_score}**；分数越高风险越低，所以新阈值更严格。",
        "这里的最优仅指：固定额度、利率与成本，在本例 13 个非空嵌套通过集合中最大化总预期利润；并列时选更严格的阈值。", "",
        "## 输入与方法", "",
        f"共 {len(frame):,} 笔，13 个风险档、每档 100 笔，PD 从 2% 到 40%。每笔 EAD 10,000 元、年利率 24%、资金成本 4%、LGD 60%、运营成本 50 元；贷款期限和 PD 观察期均为 12 个月，无期限换算。",
        "好分数 `good_score = 1000 × (1 − PD)`。每档前 `PD×100` 行的 `synthetic_bad_flag=1`，只用于回测接口需要的演示标签，不是观测到的坏账，也不证明 PD 校准。",
        "旧口径通过现行计算器设置 `default_timing_fraction=1.0` 复现，新口径设为 `0.5`；两个新生成的场景结果都保留实际 `profit.v2` 版本号和完整参数，不能冒充旧历史文件。",
        "利润使用 `profit_calc`，定价单元使用 `limit_pricing_matrix`，每个 cutoff 使用 `backtest_strategy`；没有在脚本里另造一套利润计算结果。定价仅验证相同的 10,000 元额度×24% 利率单元，默认 EL/EAD 上限为 20%，未进行价格优化。", "",
        "## 单笔手算核对", "",
        "PD 10% 时，旧收入 2,400；新收入 `2,400×0.9 + 2,400×0.1×0.5 = 2,280`。两者均减预期损失 600、资金成本 400、运营成本 50。",
        f"实际计算器的单笔净利润：旧 **{hand.old_profit_per_loan:,.2f} 元**，新 **{hand.new_profit_per_loan:,.2f} 元**，与手算 1,350 / 1,230 一致。", "",
        "## 各风险档", "",
        "以下利润是每笔净利润；每档总利润见 CSV（每档均为 100 笔）。",
        "", "| PD | 好分数 | 旧净利润/笔 | 新净利润/笔 | 减少/笔 | 旧/新定价可行 |",
        "|---:|---:|---:|---:|---:|:---:|",
    ]
    for row in bands.itertuples():
        lines.append(
            f"| {row.pd:.0%} | {row.good_score} | {row.old_profit_per_loan:,.2f} | "
            f"{row.new_profit_per_loan:,.2f} | {row.profit_reduction / row.count:,.2f} | "
            f"{'是' if row.old_pricing_feasible else '否'} / {'是' if row.new_pricing_feasible else '否'} |"
        )
    lines += [
        "", "所有风险档利润均下降，且 PD 越高减少越多。"
        f"PD 30% 档的单笔净利从 {marginal.old_profit_per_loan:,.2f} 元变为 {marginal.new_profit_per_loan:,.2f} 元；"
        f"定价可行性为 {'是' if marginal.old_pricing_feasible else '否'} → {'是' if marginal.new_pricing_feasible else '否'}。", "",
        "## 最优阈值与同口径比较", "",
        "| 口径 | 最低好分数 | 最高通过 PD | 通过笔数 | 通过率 | 该口径下总预期利润 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for label, best in (("旧", old_best), ("新", new_best)):
        result = best["result"]
        lines.append(f"| {label} | {best['minimum_good_score']} | {best['maximum_approved_pd']:.0%} | "
                     f"{result['approved_count']} | {result['approval_rate']:.2%} | {result['expected_profit']:,.2f} 元 |")
    lines += [
        "", f"在**新口径**下统一比较：沿用旧阈值 {old_score} 的利润为 {old_choice.new_expected_profit:,.2f} 元，"
        f"改用 {new_score} 为 {new_choice.new_expected_profit:,.2f} 元，增加 "
        f"{new_choice.new_expected_profit - old_choice.new_expected_profit:,.2f} 元，少通过 "
        f"{int(old_choice.approved_count - new_choice.approved_count)} 笔。",
        f"若全部通过，旧/新口径总预期利润分别为 {old['overall_profit']['net_profit']:,.2f} / "
        f"{new['overall_profit']['net_profit']:,.2f} 元。不同口径的利润不能直接当作策略收益提升来比较。", "",
        "## 合成旧格式文件读取", "",
        "另取输入里的一个 PD 10% 合成样本，用实际 typed pricing 回测生成 1,350 元结果，移除当时旧格式没有的利润版本元数据，构造**本次新生成的合成旧格式夹具**。它不是从真实环境取得的历史文件。",
        "文件写入后，调用实际 `StrategyBacktestResult.from_dict(...).to_dict()` 读取；只把读回结果写到另一个文件，原夹具不覆盖、不重算。真实 presenter 显示“旧利润口径（违约户计全额利息）”。",
        f"原文件读前、读后及单独读回文件的 SHA-256 均为 `{legacy['readback_sha256']}`；净利润仍为 {legacy['retained_net_profit']:,.2f} 元，未注入新口径字段。", "",
        "## 自动核验", "",
    ]
    lines += [f"- {'通过' if passed else '失败'}：{name}" for name, passed in checks.items()]
    lines += [
        "", "## 文件与重跑", "",
        "- [完整合成输入 CSV](synthetic_input.csv)：包含 EAD、PD、LGD、利率、期限、成本及标签来源。",
        "- [分档比较 CSV](risk_band_comparison.csv)、[阈值比较 CSV](cutoff_comparison.csv)。",
        "- [旧口径复现原始输出](old_full_interest.json)、[新口径原始输出](new_half_interest.json)：含利润、定价、全部回测及参数。",
        "- [输入说明](input_contract.json)、[旧格式读回证据](legacy_read_evidence.json)、[文件校验清单](manifest.json)。", "",
        "在项目根目录运行，输出目录须为空：", "", "```bash",
        "conda run -n py_313 python scripts/create_synthetic_profit_fixture.py --output-dir /tmp/marvis-synthetic-profit-replay",
        "```", "",
        "本例支持本地合成场景下的公式、定价一致性、阈值方向和旧格式读取验证。没有验证真实材料、真实收益、提前结清、摊还、利用率、价格弹性或生产采纳；P1-1 的真实带利润产物验收仍需真实材料。", "",
    ]
    return "\n".join(lines)


def create_bundle(output_dir: Path) -> dict:
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError("Output directory must be empty; existing artifacts are preserved")
    output_dir.mkdir(parents=True, exist_ok=True)
    synthetic_input().to_csv(output_dir / "synthetic_input.csv", index=False, lineterminator="\n")
    # The calculators consume the actual delivered CSV, not a separate in-memory source.
    frame = pd.read_csv(output_dir / "synthetic_input.csv")
    _write_json(output_dir / "input_contract.json", {
        "source": SOURCE, "rows": len(frame), "pd_percentages": PD_PERCENTAGES,
        "rows_per_band": 100, "score_direction": "higher is safer",
        "target": "synthetic_bad_flag; deterministic labels, not observed outcomes",
        "objective": "maximum total expected profit among 13 nonempty nested score cutoffs; strictest on ties",
        "legacy_artifact_provenance": "newly generated synthetic legacy-format fixture",
        "scenarios": {"old": asdict(_params(frame, 1.0)), "new": asdict(_params(frame, 0.5))},
    })
    old, new = calculate_scenario(frame, 1.0), calculate_scenario(frame, 0.5)
    _write_json(output_dir / "old_full_interest.json", old)
    _write_json(output_dir / "new_half_interest.json", new)
    bands, cutoffs = _comparisons(frame, old, new)
    bands.to_csv(output_dir / "risk_band_comparison.csv", index=False, lineterminator="\n")
    cutoffs.to_csv(output_dir / "cutoff_comparison.csv", index=False, lineterminator="\n")
    legacy = _legacy_roundtrip(output_dir, frame)
    _write_json(output_dir / "legacy_read_evidence.json", legacy)
    hand = bands.loc[bands.pd == 0.1].iloc[0]
    checks = {
        "手算旧 1350 / 新 1230": math.isclose(hand.old_profit_per_loan, 1350.0)
            and math.isclose(hand.new_profit_per_loan, 1230.0),
        "各风险档新利润低于旧利润": bool((bands.new_net_profit < bands.old_net_profit).all()),
        "PD 越高利润降幅越大": bool((bands.profit_reduction.diff().dropna() > 0).all()),
        "利润与定价 API 逐档一致": all(
            math.isclose(row[f"{mode}_net_profit"], row[f"{mode}_pricing_profit"], abs_tol=1e-8)
            for row in bands.to_dict("records") for mode in ("old", "new")
        ),
        "实际回测最优阈值更严格": new["best_cutoff"]["minimum_good_score"] > old["best_cutoff"]["minimum_good_score"],
        "最优净利润优于不通过任何样本的零利润": all(
            scenario["best_cutoff"]["result"]["expected_profit"] > 0 for scenario in (old, new)
        ),
        "旧文件读前读后哈希一致": legacy["source_file_unchanged"],
        "读回序列化字节一致": legacy["readback_bytes_identical"],
        "旧文件不注入新口径且展示旧口径标签": legacy["no_formula_metadata_injected"] and legacy["old_formula_label_shown"],
    }
    (output_dir / "comparison.md").write_text(_report(frame, old, new, bands, cutoffs, legacy, checks), encoding="utf-8")
    files = {path.name: sha256(path.read_bytes()) for path in sorted(output_dir.iterdir()) if path.is_file()}
    source_files = ["scripts/create_synthetic_profit_fixture.py"] + [
        f"marvis/packs/strategy/{name}.py" for name in ("profit", "pricing", "backtest", "typed_backtest", "economics")
    ]
    manifest = {
        "source": SOURCE, "checks": checks, "all_checks_passed": all(checks.values()),
        "files_sha256": files,
        "calculator_source_sha256": {name: sha256((REPO_ROOT / name).read_bytes()) for name in source_files},
        "optima": {"old": old["best_cutoff"], "new": new["best_cutoff"]},
    }
    _write_json(output_dir / "manifest.json", manifest)
    if not manifest["all_checks_passed"]:
        raise ValueError("Synthetic comparison checks failed; inspect manifest.json")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = create_bundle(args.output_dir)
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    print(f"Synthetic only: {args.output_dir.resolve() / 'comparison.md'}")
    print(f"Checks: {sum(manifest['checks'].values())}/{len(manifest['checks'])}")
    for name, result in manifest["optima"].items():
        print(f"{name}: minimum_good_score={result['minimum_good_score']}; "
              f"expected_profit={result['result']['expected_profit']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
