"""Missing-population drift, unchanged finite arithmetic and legacy snapshots."""
import copy
import math
import json
import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marvis.feature.metrics import (
    LEGACY_PSI_VERSION, PSI_VERSION, compute_psi, feature_psi, psi_distribution,
    weighted_feature_psi,
)
from marvis.packs.modeling.monitor_tools import (
    MONITOR_RUN_THRESHOLDS, _monitor_run_feature_csi_checks, _monitor_run_missing_rate_check,
    _monitor_run_score_psi_check,
)


def _populations():
    return np.array([0.] * 49 + [1.] * 49 + [np.nan] * 2), np.array([0.] * 35 + [1.] * 35 + [np.nan] * 30)


def _baseline():
    stored = {"sample_count": 98, "missing_rate": .02, "bin_proportions": [.49, .49, .02]}
    return {"schema_version": 2, "psi_version": PSI_VERSION, "score_edges": [-math.inf, .5, math.inf],
            "score_distribution": {"train": dict(stored)},
            "feature_distributions": {"x": {**stored, "quantile_edges": [-math.inf, .5, math.inf]}}}


def test_missing_change_matches_manual_08525_and_weighted_population():
    base, actual = _populations()
    edges = np.array([-math.inf, .5, math.inf])
    expected = 2 * (.35 - .49) * math.log(.35 / .49) + (.30 - .02) * math.log(.30 / .02)
    assert expected == pytest.approx(.8525, abs=.00005)
    assert feature_psi(base, actual, edges) == pytest.approx(expected)
    assert weighted_feature_psi(base, actual, edges, base_weights=np.ones(100),
                                compare_weights=np.ones(100)) == pytest.approx(expected)
    assert psi_distribution(base, edges).tolist() == [.49, .49, .02]


def test_finite_population_retains_exact_old_zero_bin_smoothing():
    edges = np.array([-math.inf, .25, .5, math.inf])
    base, actual = np.array([0., 0., 1., 1.]), np.array([0., 1., 1., 1.])
    assert feature_psi(base, actual, edges) == compute_psi(np.array([.5, 0., .5]), np.array([.25, 0., .75]))


@pytest.mark.parametrize("base,actual", [([0., 1.], [np.nan, np.nan]), ([np.nan, np.nan], [0., 1.]),
                                        ([np.nan, np.nan], [np.nan, np.nan])])
def test_one_sided_zero_or_all_missing_retains_existing_smoothing(base, actual):
    edges = np.array([-math.inf, .5, math.inf])
    expected, observed = psi_distribution(np.array(base), edges), psi_distribution(np.array(actual), edges)
    # Independent smoothing formula: replace zeros then normalize all occupied populations.
    left = [v if v > 0 else 1e-6 for v in expected]
    right = [v if v > 0 else 1e-6 for v in observed]
    left, right = [v / sum(left) for v in left], [v / sum(right) for v in right]
    hand = sum((a - e) * math.log(a / e) for e, a in zip(left, right, strict=True))
    assert feature_psi(np.array(base), np.array(actual), edges) == pytest.approx(hand)


def test_new_monitoring_includes_missing_and_has_independent_alert():
    base, actual = _populations()
    baseline = _baseline()
    frozen = copy.deepcopy(baseline)
    score = _monitor_run_score_psi_check(actual, baseline, MONITOR_RUN_THRESHOLDS["score_psi"])
    summary, rows = _monitor_run_feature_csi_checks(pd.DataFrame({"x": actual}), ("x",), baseline,
                                                   MONITOR_RUN_THRESHOLDS["feature_csi_max"])
    missing = _monitor_run_missing_rate_check(pd.DataFrame({"x": actual}), base, ("x",), baseline,
                                               MONITOR_RUN_THRESHOLDS["missing_rate_delta_max"])
    assert score["value"] == pytest.approx(.8525, abs=.00005)
    assert rows[0]["csi"] == score["value"]
    assert summary[0]["level"] == "red"
    assert rows[0]["psi_version"] == PSI_VERSION
    assert rows[0]["missing_rate_expected"] == .02
    assert rows[0]["missing_rate_actual"] == .30
    assert rows[0]["missing_rate_delta"] == pytest.approx(.28)
    assert missing["top_feature"] == "x"
    assert missing["level"] == "amber"
    assert missing["value"] == pytest.approx(.28)
    assert baseline == frozen


def test_legacy_baseline_keeps_legacy_psi_without_rewriting_snapshot():
    _, actual = _populations()
    baseline = _baseline()
    baseline.pop("psi_version")
    baseline["schema_version"] = 1
    baseline["score_distribution"]["train"].pop("missing_rate")
    baseline["score_distribution"]["train"]["bin_proportions"] = [.5, .5]
    baseline["feature_distributions"]["x"]["bin_proportions"] = [.5, .5]
    frozen = copy.deepcopy(baseline)
    score = _monitor_run_score_psi_check(actual, baseline, MONITOR_RUN_THRESHOLDS["score_psi"])
    _, rows = _monitor_run_feature_csi_checks(pd.DataFrame({"x": actual}), ("x",), baseline,
                                             MONITOR_RUN_THRESHOLDS["feature_csi_max"])
    assert score["value"] == rows[0]["csi"] == 0
    assert score["psi_version"] == rows[0]["psi_version"] == LEGACY_PSI_VERSION
    assert score["missing_rate_expected"] is None
    assert baseline == frozen


def test_all_missing_live_population_is_measured_and_missing_drop_also_alerts():
    baseline = _baseline()
    frame = pd.DataFrame({"x": [np.nan] * 100})
    _, rows = _monitor_run_feature_csi_checks(frame, ("x",), baseline, MONITOR_RUN_THRESHOLDS["feature_csi_max"])
    assert rows[0]["csi"] > 1
    assert rows[0]["missing_rate_actual"] == 1
    baseline["feature_distributions"]["x"]["missing_rate"] = .30
    check = _monitor_run_missing_rate_check(pd.DataFrame({"x": [1.] * 100}), np.ones(100), ("x",),
                                             baseline, MONITOR_RUN_THRESHOLDS["missing_rate_delta_max"])
    assert check["level"] == "amber"
    assert check["missing_rate_delta"] == -.30


def test_missing_alert_scans_features_outside_csi_top_ten():
    baseline = _baseline()
    for index in range(12):
        baseline["feature_distributions"][f"x{index}"] = {"missing_rate": .0}
    frame = pd.DataFrame({f"x{i}": [1., np.nan] if i == 11 else [1., 1.] for i in range(12)})
    check = _monitor_run_missing_rate_check(frame, np.ones(2), tuple(frame.columns), baseline,
                                             MONITOR_RUN_THRESHOLDS["missing_rate_delta_max"])
    assert check["top_feature"] == "x11" and check["value"] == .5


def test_independent_monitoring_and_feature_reference_match_manual_case():
    from marvis.orchestrator.eval.runtime_monitoring_reference import monitoring_reference
    from marvis.orchestrator.eval.runtime_feature_extended_reference import psi_reference

    base, actual = _populations()
    ref = psi_reference(base.tolist(), actual.tolist(), bins=2)
    assert ref["psi"] == pytest.approx(.8525, abs=.00005)
    assert ref["missing_rate_delta"] == pytest.approx(.28)
    output = monitoring_reference(pd.DataFrame({"x": actual}), actual.tolist(), features=["x"],
        target=None, baseline=_baseline(), development_metrics={}, thresholds=MONITOR_RUN_THRESHOLDS)
    by_id = {row["id"]: row for row in output["checks"]}
    assert by_id["score_psi"]["value"] == pytest.approx(.8525, abs=.00005)
    assert by_id["missing_rate_delta_max"]["level"] == "amber"
    assert output["psi_version"] == PSI_VERSION


def test_development_baseline_captures_all_missing_features_and_verifies_independently():
    from marvis.packs.modeling.development_refit_baseline import development_baseline
    from marvis.orchestrator.eval.runtime_modeling_baseline_reference import baseline_reference, validate_baseline

    base, _ = _populations()
    frame = pd.DataFrame({"x": base, "empty": [np.nan] * 100})
    scores = np.linspace(.1, .9, 100)
    source = SimpleNamespace(id="source", content_hash="source-hash")
    baseline = development_baseline(frame, scores, ("x", "empty"), source=source, membership={"sha256": "members"})
    assert baseline["psi_version"] == PSI_VERSION
    assert baseline["feature_distributions"]["x"]["bin_proportions"][-1] == pytest.approx(.02)
    assert baseline["feature_distributions"]["empty"]["bin_proportions"] == [0., 1.]
    reference = baseline_reference(frame, lambda _: scores, {"features": ["x", "empty"]},
        development_mask=[True] * 100, source=vars(source), membership_sha256="members")
    validate_baseline(baseline, reference, tolerance={})
    # A retained pre-upgrade baseline is independently reconstructed as v1,
    # without inserting version or missing-bin fields into its hashed payload.
    legacy = copy.deepcopy(baseline)
    legacy.pop("psi_version")
    legacy["schema_version"] = 1
    legacy["score_distribution"]["train"].pop("missing_rate")
    legacy["score_distribution"]["train"]["bin_proportions"].pop()
    legacy["feature_distributions"].pop("empty")
    proportions = legacy["feature_distributions"]["x"]["bin_proportions"][:-1]
    legacy["feature_distributions"]["x"]["bin_proportions"] = [v / .98 for v in proportions]
    reference_v1 = baseline_reference(frame, lambda _: scores, {"features": ["x", "empty"]},
        development_mask=[True] * 100, source=vars(source), membership_sha256="members", psi_version=None)
    validate_baseline(legacy, reference_v1, tolerance={})


def test_tool_schema_and_excel_and_renderer_expose_missing_evidence(tmp_path):
    from marvis.agent.renderers import _render_feature_metrics, _render_monitor_run
    from marvis.output.feature_report import render_feature_report
    from marvis.plugins.manifest import ToolRef
    from openpyxl import load_workbook
    from test_feature_pack import _runtime

    runner, registry, _, _ = _runtime(tmp_path)
    base, actual = _populations()
    frame = pd.DataFrame({"x": np.concatenate([base, actual]), "split": ["train"] * 100 + ["oot"] * 100})
    path = tmp_path / "missing.csv"
    frame.to_csv(path, index=False)
    dataset = registry.register_from_upload("task-feature", path, role="sample")
    result = runner.invoke(ToolRef("feature", "compute_psi"), {"dataset_id": dataset.id,
        "feature": "x", "base_filter": {"split": "train"}, "compare_filter": {"split": "oot"}, "bins": 2},
        task_id="task-feature")
    assert result.ok, result.error
    assert result.output["psi"] == pytest.approx(.8525, abs=.00005)
    assert result.output["psi_version"] == PSI_VERSION
    point = {"base": "train", "compare": "oot", **result.output}
    row = {"feature": "x", "psi_split": point["psi"], "psi_split_series": [point]}
    _, tables = _render_feature_metrics({"features": ["x"], "metrics": [row]})
    detail = next(table for table in tables if table["title"] == "PSI 明细")
    assert detail["rows"][0][-4:] == ["2.0%", "30.0%", "28.0%", "含缺失箱"]
    report = tmp_path / "missing-evidence.xlsx"
    render_feature_report([row], report)
    book = load_workbook(report, data_only=False)
    sheet = book["PSI明细"]
    assert [sheet.cell(1, i).value for i in range(6, 10)] == ["基准缺失率", "当前缺失率", "缺失率变化", "PSI版本"]
    assert [sheet.cell(2, i).value for i in range(6, 9)] == pytest.approx([.02, .30, .28])
    assert sheet.cell(2, 9).value == PSI_VERSION
    book.close()
    old = {"overall_level": "green", "checks": [], "top_drifted_features": [{"feature": "x", "csi": .123}]}
    text, tables = _render_monitor_run(old)
    assert "旧版（不含缺失箱）" in text and "不同版本" in text
    assert tables[1]["rows"][0][1] == "0.1230"
    assert "psi_version" not in old  # rendering never migrates retained outputs


def test_external_explanations_retain_version_and_missing_aggregates_only():
    from marvis.llm_outbound_gates import _screen
    from marvis.llm_outbound_reports import modeling_report_prompt

    measured = {"psi_version": PSI_VERSION, "missing_rate_expected": .02,
                "missing_rate_actual": .30, "missing_rate_delta": .28}
    univariate = {"feature": "x", "split": "oot", "psi_vs_train": .8525, **measured,
                  "note": "private narrative", "raw_values": ["private row"]}
    report = json.loads(modeling_report_prompt({"univariate": [univariate]}))["structured_summary"]["univariate"][0]
    screen = _screen({"scores": {"x": {"psi_split": .8525, **measured, "note": "private narrative"}}})["feature_metrics"][0]
    for row in (report, screen):
        assert {key: row[key] for key in measured} == measured
        assert "note" not in row and "raw_values" not in row


def test_parallel_numerical_convention_labels_translate_without_user_text_changes():
    from marvis.ui_locale_prose import translate_prose
    from marvis.ui_locale_en import EN_LABELS

    labels = ["旧利润口径（违约户计全额利息）", "现行利润口径（违约户仅计违约前利息）",
              "未知利润口径（请核对产物版本）", "未声明 PD 观察期，按与贷款期限一致处理", "利润口径"]
    for label in labels:
        assert translate_prose(label) == EN_LABELS[label]
    assert translate_prose("用户自定义利润模型") == "用户自定义利润模型"


@pytest.mark.parametrize("version", [None, PSI_VERSION])
def test_monitoring_and_trend_version_prose_translate(version):
    from marvis.agent.renderers import _render_monitor_run, _render_stability_trend
    from marvis.ui_locale_prose import translate_prose

    for render in (_render_monitor_run, _render_stability_trend):
        text, _ = render({"psi_version": version, "metric_name": "max_csi", "per_feature_trend": [{"feature": "x"}]})
        translated = translate_prose(text)
        assert re.search("[\u4e00-\u9fff]", translated) is None, translated
        assert "different versions" in translated
