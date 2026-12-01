from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

import numpy as np
import pandas as pd

from marvis.feature.errors import FeatureError
from marvis.feature.metrics import feature_metrics
from marvis.llm_prompts import CROSS_SYS as _CROSS_SYS_SPEC


ALLOWED_CROSS_OPS = {"add", "sub", "mul", "div", "ratio"}
ALLOWED_AGGS = {"mean", "max", "min", "std", "sum", "count"}
ALLOWED_DATE_KINDS = {"datediff", "month", "tenure_months"}
# FS-11: single-column transform operators (log1p/rank). Time-window operators like
# diff/ratio_over_time need a per-entity ordering/history concept that this platform's
# one-row-per-entity sample-table architecture does not have (no panel/history column
# exists anywhere in marvis.data or marvis.feature) — scoped out until that exists.
ALLOWED_TRANSFORMS = {"log1p", "rank"}
CONFIDENCE_LEVELS = {"high", "medium", "low"}
# LLM-10: text/version now live in marvis.llm_prompts; kept as a module-level
# constant so existing imports of CROSS_SYS from here keep working unchanged.
CROSS_SYS = _CROSS_SYS_SPEC.text


@dataclass(frozen=True)
class CrossRecommendation:
    col_a: str
    col_b: str
    ops: tuple[str, ...]
    rationale: str
    confidence: str


def cross_arithmetic(
    df: pd.DataFrame,
    col_a: str,
    col_b: str,
    ops: list[str],
) -> tuple[pd.DataFrame, list[str]]:
    _assert_columns(df, [col_a, col_b])
    if not ops:
        raise FeatureError("cross ops must not be empty")
    invalid = [op for op in ops if op not in ALLOWED_CROSS_OPS]
    if invalid:
        raise FeatureError(f"unsupported cross ops: {', '.join(invalid)}")

    left = pd.to_numeric(df[col_a], errors="raise")
    right = pd.to_numeric(df[col_b], errors="raise")
    out = {}
    denominator = right.replace(0, np.nan)
    if "add" in ops:
        out[f"{col_a}_add_{col_b}"] = left + right
    if "sub" in ops:
        out[f"{col_a}_sub_{col_b}"] = left - right
    if "mul" in ops:
        out[f"{col_a}_mul_{col_b}"] = left * right
    if "div" in ops:
        out[f"{col_a}_div_{col_b}"] = left / denominator
    if "ratio" in ops:
        out[f"{col_a}_ratio_{col_b}"] = left / denominator

    _assert_no_conflicts(df, out)
    return df.assign(**out), list(out.keys())


def transform_feature(
    df: pd.DataFrame,
    col: str,
    transforms: list[str],
) -> tuple[pd.DataFrame, list[str]]:
    """Single-column transform operators (FS-11): ``log1p`` and ``rank``.

    Deterministic, no groupby, no target read -- there is no target-leakage surface here
    (unlike ``aggregate_feature``'s group-level statistics), so no ``target_col`` guard is
    needed. ``log1p`` follows the platform's "missing over wrong" convention (see
    ``cross_arithmetic``'s divide-by-zero -> NaN handling): ``np.log1p`` on a value <= -1
    is mathematically undefined (would be -inf or complex), so those inputs are masked to
    NaN before the transform rather than silently producing -inf. ``rank`` is a fractional
    rank in [0, 1] (average rank on ties, NaN stays NaN) -- a monotonic, scale-free
    recoding that is often more robust to outliers/skew than the raw value.
    """
    _assert_columns(df, [col])
    if not transforms:
        raise FeatureError("transform ops must not be empty")
    invalid = [op for op in transforms if op not in ALLOWED_TRANSFORMS]
    if invalid:
        raise FeatureError(f"unsupported transform ops: {', '.join(invalid)}")

    values = pd.to_numeric(df[col], errors="raise")
    out = {}
    if "log1p" in transforms:
        safe = values.where(values > -1)  # <= -1 -> NaN (missing over wrong), not -inf
        out[f"{col}__log1p"] = np.log1p(safe)
    if "rank" in transforms:
        out[f"{col}__rank"] = values.rank(pct=True)

    _assert_no_conflicts(df, out)
    return df.assign(**out), list(out.keys())


def aggregate_feature(
    df: pd.DataFrame,
    group_col: str,
    value_col: str,
    aggs: list[str],
    *,
    target_col: str | None = None,
    fit_mask: np.ndarray | None = None,
    min_group_size: int = 30,
) -> tuple[pd.DataFrame, list[str]]:
    """Group-level aggregate features (e.g. mean income by city) (PREP-10).

    ``target_col`` is a hard leakage-channel reject: aggregating the label itself
    (``value_col == target_col``) would encode a per-group historical bad-rate
    straight into a "feature" -- half of FS-11's target-encoding leakage, blocked
    here regardless of ``fit_mask`` (this is a full-pool poison, not something
    train-only fitting fixes).

    ``fit_mask`` restricts *which rows* the group statistic is computed from
    (train-only, PREP-10/PREP-1-style discipline) -- the mapping is then applied
    to every row via a left join, same as before. ``fit_mask=None`` fits on the
    full frame (the pre-PREP-10 pooled behavior); passing it is the caller's
    (``tools.py``) job, mirroring ``_stat_fit_mask``'s ``FitRequiresSplitError``
    contract for impute/cap/normalize.

    Groups with fewer than ``min_group_size`` fit rows fall back to the *global*
    fit-frame statistic instead of their own (noisy, small-sample) group value --
    the same overfitting guard ``tree_edges``'s ``min_samples_leaf`` and WOE's
    rare-category pooling already apply elsewhere in the feature pack.
    """
    from marvis.feature.derived_parameters import fit_aggregate_parameters, apply_aggregate_parameters

    params = fit_aggregate_parameters(
        df, group_col, value_col, aggs, fit_mask=fit_mask,
        min_group_size=min_group_size, target_col=target_col,
    )
    return apply_aggregate_parameters(df, params)


def derive_date_features(df: pd.DataFrame, recipe: list[dict], *, diagnostics=None) -> tuple[pd.DataFrame, list[str]]:
    """Derive deterministic numeric features from date/datetime columns (PREP-7).

    Each ``recipe`` item is one of:

    - ``{"kind": "datediff", "col": <date col>, "anchor": <date col or ISO date
      string>, "unit": "days"|"months"}`` -> ``{col}__{unit}_since_{anchor}`` (a
      literal anchor date is named ``{col}__{unit}_since_ref``). Positive when
      ``col`` is *after* the anchor.
    - ``{"kind": "month", "col": <date col>}`` -> ``{col}__month`` (calendar
      month, 1-12).
    - ``{"kind": "tenure_months", "col": <date col>, "anchor": <date col or ISO
      date string>}`` -> ``{col}__months_on_book``: whole months between ``col``
      and the anchor (a account-age / months-on-book style measure; an alias of
      ``datediff`` with ``unit="months"`` under the tenure-specific name so the
      derived column is self-describing in the feature dictionary).

    Unparseable dates produce NaN (never a silent zero), matching the platform's
    existing "missing over wrong" convention (see ``cross_arithmetic``'s
    divide-by-zero -> NaN handling). Column-name / kind validation mirrors
    :func:`derive_batch`: unsupported kinds and duplicate output columns raise
    :class:`FeatureError` up front rather than partially applying the recipe.
    """
    out = df.copy()
    new_cols: list[str] = []
    for item in recipe:
        kind = item.get("kind")
        if kind not in ALLOWED_DATE_KINDS:
            raise FeatureError(f"unsupported date derive kind: {kind}")
        col = str(item["col"])
        _assert_columns(out, [col])
        explicit = "date_format" in item
        counts = None
        if explicit:
            from marvis.feature.date_parsing import parse_dates
            col_dates, counts = parse_dates(out[col], item["date_format"], item.get("invalid_dates"))
        else:
            col_dates = pd.to_datetime(out[col], errors="coerce")
        if kind == "month":
            new_col = item.get("output_col", f"{col}__month")
            _assert_no_conflicts(out, {new_col: None})
            out[new_col] = col_dates.dt.month.to_numpy(dtype=float)
            new_cols.append(new_col)
            if diagnostics is not None and explicit:
                diagnostics.append({"output_col": new_col, "input": counts, "negative_values": 0})
            continue

        anchor = item.get("anchor")
        if explicit:
            from marvis.feature.date_parsing import explicit_anchor
            anchor_dates, anchor_label, anchor_counts = explicit_anchor(out, item)
            if col_dates.notna().any() and anchor_dates.notna().any() and str(col_dates.dt.tz) != str(anchor_dates.dt.tz):
                raise FeatureError("输入与参考日期时区不同，不会隐式转换。")
        else:
            anchor_dates, anchor_label = _resolve_date_anchor(out, anchor)
        unit = "months" if kind == "tenure_months" else str(item.get("unit") or "days")
        if unit not in {"days", "months"}:
            raise FeatureError("unit must be 'days' or 'months'")
        try:
            delta_days = ((col_dates - anchor_dates).dt.days.to_numpy(dtype=float)
                          if col_dates.notna().any() and anchor_dates.notna().any() else np.full(len(out), np.nan))
        except (ValueError, TypeError, OverflowError) as exc:
            raise FeatureError("日期差无法在当前时间精度内无损表示。") from exc
        if unit == "days":
            values = delta_days
        else:
            values = np.floor(delta_days / 30.436875)
        if kind == "tenure_months":
            new_col = f"{col}__months_on_book"
        else:
            new_col = f"{col}__{unit}_since_{anchor_label}"
        new_col = item.get("output_col", new_col)
        _assert_no_conflicts(out, {new_col: None})
        out[new_col] = values
        new_cols.append(new_col)
        if diagnostics is not None and explicit:
            diagnostics.append({"output_col": new_col, "input": counts, "anchor": anchor_counts,
                                "negative_values": int((values < 0).sum())})

    repeated = _duplicates(new_cols)
    if repeated:
        raise FeatureError(f"duplicate derived columns: {', '.join(sorted(repeated))}")
    return out, new_cols


def _resolve_date_anchor(df: pd.DataFrame, anchor: Any) -> tuple[pd.Series, str]:
    """Resolve a ``datediff``/``tenure_months`` anchor: either another column in
    ``df`` (row-wise anchor, e.g. application date) or a literal ISO date string
    (a single reference date broadcast to every row, e.g. a report-run date)."""
    if anchor is None:
        raise FeatureError("datediff/tenure_months requires an anchor")
    anchor_name = str(anchor)
    if anchor_name in df.columns:
        return pd.to_datetime(df[anchor_name], errors="coerce"), anchor_name
    literal = pd.to_datetime(anchor_name, errors="coerce")
    if pd.isna(literal):
        raise FeatureError(f"anchor is not a column or a parseable date: {anchor_name}")
    return pd.Series(literal, index=df.index), "ref"


def _duplicates(values: list[str]) -> set[str]:
    seen: set[str] = set()
    dupes: set[str] = set()
    for value in values:
        if value in seen:
            dupes.add(value)
        seen.add(value)
    return dupes


def derive_batch(
    df: pd.DataFrame, recipe: list[dict], *, dataset_id: str = ""
) -> tuple[pd.DataFrame, list[str]]:
    """Apply a batch of derive recipe items in order.

    An ``agg`` item may carry the same train-only fitting knobs as
    :func:`aggregate_feature` (PREP-10): ``target_col`` (leakage reject),
    ``split_col``/``train_values``/``holdout_values``/``allow_full_fit`` (explicit training rows,
    resolved the same way ``tools.py``'s ``_stat_fit_mask`` does for
    impute/cap/normalize -- no ``split_col`` raises :class:`FitRequiresSplitError`
    unless ``allow_full_fit`` is explicitly set), and ``min_group_size``. The
    optional ``dataset_id`` is only used for that error's diagnostics.
    """
    out = df.copy()
    new_cols = []
    for item in recipe:
        kind = item.get("kind")
        if kind == "cross":
            out, cols = cross_arithmetic(out, str(item["a"]), str(item["b"]), list(item["ops"]))
        elif kind == "agg":
            fit_mask, _fit_split = _agg_fit_mask(out, item, dataset_id=dataset_id)
            out, cols = aggregate_feature(
                out,
                str(item["group"]),
                str(item["value"]),
                list(item["aggs"]),
                target_col=str(item["target_col"]) if item.get("target_col") else None,
                fit_mask=fit_mask,
                min_group_size=int(item.get("min_group_size", 30)),
            )
        elif kind == "ratio":
            out, cols = cross_arithmetic(out, str(item["num"]), str(item["den"]), ["ratio"])
        elif kind == "transform":
            out, cols = transform_feature(out, str(item["col"]), list(item["ops"]))
        else:
            raise FeatureError(f"unsupported derive recipe kind: {kind}")
        repeated = set(new_cols).intersection(cols)
        if repeated:
            raise FeatureError(f"duplicate derived columns: {', '.join(sorted(repeated))}")
        new_cols.extend(cols)
    return out, new_cols


def _agg_fit_mask(df: pd.DataFrame, item: dict, *, dataset_id: str) -> tuple[np.ndarray | None, str]:
    from marvis.feature.fit_scope import fit_membership

    return fit_membership(df, item, tool="aggregate_feature", dataset_id=dataset_id)


def recommend_feature_crosses(
    feature_dictionary: dict,
    existing_metrics: dict,
    *,
    llm_factory,
    max_candidates: int = 30,
) -> list[CrossRecommendation]:
    from marvis.llm_outbound import OutboundContextError, application_schema

    try:
        prompt = build_cross_prompt(feature_dictionary, existing_metrics, max_candidates)
        schema = application_schema("feature_cross_recommendations", features=list(feature_dictionary), max_candidates=max_candidates)
        raw = llm_factory().complete(
            system_prompt=CROSS_SYS,
            user_prompt=prompt,
            json_schema=schema,
            response_format={"type": "json_object"},
            stream=False,
            caller="feature_cross_recommendations", prompt_name=_CROSS_SYS_SPEC.name, prompt_version=_CROSS_SYS_SPEC.version,
        )
        recs = _parse_recommendations(str(raw))
    except OutboundContextError as exc:
        raise FeatureError(str(exc)) from exc
    except Exception as exc:
        raise FeatureError("特征交叉建议未完成，请核对模型配置或稍后重试；未执行任何交叉计算。") from exc
    valid_features = set(feature_dictionary)
    valid = [
        rec
        for rec in recs
        if rec.col_a in valid_features and rec.col_b in valid_features and rec.col_a != rec.col_b
    ]
    if recs and not valid:
        raise FeatureError("特征交叉建议没有符合当前字段边界的候选，未标记建议完成；请核对字段后重试。")
    if len(valid) > max_candidates:
        raise FeatureError("特征交叉建议超过当前候选上限，未截断或执行候选。")
    return valid


def evaluate_crosses(
    df: pd.DataFrame,
    target: np.ndarray,
    recommendations: list[CrossRecommendation],
    *,
    selected_pairs: list[tuple[str, str]] | None = None,
) -> tuple[pd.DataFrame, list[dict]]:
    out = df.copy()
    rec_by_pair = {(rec.col_a, rec.col_b): rec for rec in recommendations}
    pairs = selected_pairs or list(rec_by_pair)
    results = []
    for pair in pairs:
        if pair not in rec_by_pair:
            raise FeatureError(f"selected pair not found in recommendations: {pair[0]}, {pair[1]}")
        rec = rec_by_pair[pair]
        out, cols = cross_arithmetic(out, rec.col_a, rec.col_b, list(rec.ops))
        for col in cols:
            metrics = feature_metrics(out[col].to_numpy(dtype=float), target, feature=col)
            results.append({
                "new_col": col,
                "iv": metrics.iv,
                "ks": metrics.ks,
                "from": (rec.col_a, rec.col_b),
                "op": _op_from_col(col, rec.col_a, rec.col_b),
            })
    return out, results


def build_cross_prompt(feature_dictionary: dict, existing_metrics: dict, max_candidates: int) -> str:
    from marvis.llm_outbound_analysis import feature_cross_prompt

    return feature_cross_prompt(feature_dictionary, existing_metrics, max_candidates)


def _parse_recommendations(raw: str) -> list[CrossRecommendation]:
    data = json.loads(raw)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and "recommendations" in data:
        items = data["recommendations"]
    else:
        raise FeatureError("特征交叉返回缺少候选列表，未标记建议完成。")
    if not isinstance(items, list):
        raise FeatureError("特征交叉候选列表格式无效，未标记建议完成。")
    recs = []
    for item in items:
        if not isinstance(item, dict):
            continue
        ops = _parse_ops(item.get("ops"))
        if not ops:
            continue
        confidence = str(item.get("confidence") or "low").lower()
        recs.append(
            CrossRecommendation(
                col_a=str(item.get("col_a") or item.get("a") or ""),
                col_b=str(item.get("col_b") or item.get("b") or ""),
                ops=tuple(ops),
                rationale=str(item.get("rationale") or item.get("reason") or ""),
                confidence=confidence if confidence in CONFIDENCE_LEVELS else "low",
            )
        )
    if items and not recs:
        raise FeatureError("特征交叉建议没有可用的运算候选，未标记建议完成。")
    return recs


def _parse_ops(raw: Any) -> list[str]:
    values = [raw] if isinstance(raw, str) else list(raw or [])
    ops = []
    for value in values:
        op = str(value).lower()
        if op in ALLOWED_CROSS_OPS and op not in ops:
            ops.append(op)
    return ops


def _assert_columns(df: pd.DataFrame, columns: list[str]) -> None:
    missing = [col for col in columns if col not in df.columns]
    if missing:
        raise FeatureError(f"missing columns: {', '.join(missing)}")


def _assert_no_conflicts(df: pd.DataFrame, new_values: dict) -> None:
    conflicts = [col for col in new_values if col in df.columns]
    if conflicts:
        raise FeatureError(f"derived columns already exist: {', '.join(conflicts)}")


def _op_from_col(col: str, col_a: str, col_b: str) -> str:
    prefix = f"{col_a}_"
    suffix = f"_{col_b}"
    if col.startswith(prefix) and col.endswith(suffix):
        return col[len(prefix):-len(suffix)]
    return ""


__all__ = [
    "ALLOWED_DATE_KINDS",
    "ALLOWED_TRANSFORMS",
    "CROSS_SYS",
    "CrossRecommendation",
    "aggregate_feature",
    "build_cross_prompt",
    "cross_arithmetic",
    "derive_batch",
    "derive_date_features",
    "evaluate_crosses",
    "recommend_feature_crosses",
    "transform_feature",
]
