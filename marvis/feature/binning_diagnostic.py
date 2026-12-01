"""Read-only diagnostics from frozen fit boundaries and explicit sample members."""
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pandas as pd
from pandas.api.types import is_complex_dtype, is_numeric_dtype

from marvis.data.inferred_labels import inferred_label_mask
from marvis.feature.binning import assign_bins, monotonic_direction, monotonic_edges
from marvis.feature.errors import FeatureError
from marvis.feature.fit_scope import fit_membership
from marvis.feature.iv import compute_woe_iv


def inspect_inputs(frame, request):
    required = {request.feature, request.labels.target_col}
    if request.fit.split_col:
        required.add(request.fit.split_col)
    if required - set(frame.columns):
        raise FeatureError("分箱字段、标签或分区列不存在。")
    fit_mask, _scope = fit_membership(frame, request.fit.tool_inputs(), tool="bin_feature", dataset_id=request.dataset_id)
    evaluations = {}
    if request.fit.scope == "training":
        split = frame[request.fit.split_col].astype(str)
        declared = [*request.fit.train_values, *request.fit.holdout_values]
        if not split.isin(declared).all() or set(declared) - set(split):
            raise FeatureError("请明确全部实际分区取值；拟合和评估分区均须存在。")
        evaluations = {value: split.eq(value).to_numpy(dtype=bool) for value in request.fit.holdout_values}
    if inferred_label_mask(frame).any():
        raise FeatureError("观察标签声明与已记录的推断标签来源冲突。")
    labels = frame[request.labels.target_col]
    if (labels.isna().any() and request.labels.missing_policy == "reject") or not labels.dropna().isin([0, 1]).all():
        raise FeatureError("分箱标签须为 0/1；缺失标签必须明确排除或先修复。")
    if labels.loc[fit_mask].dropna().nunique() != 2:
        raise FeatureError("拟合成员须同时包含好、坏两类观察标签。")
    source = frame[request.feature]
    if is_complex_dtype(source.dtype) or (not is_numeric_dtype(source.dtype) and
            not all(isinstance(value, Decimal) for value in source.dropna())):
        raise FeatureError("分箱只接受数值字段；不会把文本隐式转为数值。")
    if any(isinstance(value, (int, np.integer)) and int(float(value)) != int(value) for value in source.dropna()):
        raise FeatureError("分箱字段含无法无损表示的超大整数，请先明确处理其精度。")
    sentinel_mask = source.isin(request.sentinel_values or []).to_numpy(dtype=bool)
    cleaned = source.mask(sentinel_mask)
    values = cleaned.to_numpy(dtype=float, na_value=np.nan)
    if np.isinf(values).any():
        raise FeatureError("分箱字段含无穷值，请先明确处理；不会把无穷值当缺失。")
    if not np.isfinite(values[fit_mask]).any():
        raise FeatureError("拟合特征全部缺失，无法确定数值分箱边界。")
    return values, labels.to_numpy(dtype=float, na_value=np.nan), fit_mask, evaluations, sentinel_mask


def _bound(value):
    return "-inf" if value == -np.inf else "+inf" if value == np.inf else float(value)


def _sample_result(values, labels, mask, edges, *, scope, member_digest, sentinel_mask):
    x, y = values[mask], labels[mask]
    valid = np.isfinite(y)
    assigned = assign_bins(x[valid], edges)
    observed_groups = np.unique(assigned)
    label_classes = np.unique(y[valid])
    unavailable = ("no_observed_labels" if not valid.any() else "single_label_class" if len(label_classes) < 2
                   else "no_observed_feature_variation" if len(observed_groups) < 2 else None)
    result = compute_woe_iv(x, y, edges, feature="") if unavailable is None else None
    native = {item.index: item for item in [*result.bins, *([result.na_bin] if result.na_bin else [])]} if result else {}
    groups = [*range(len(edges) - 1), *([-1] if np.any(assigned == -1) else [])]
    bins = []
    for group in groups:
        selected = assigned == group
        count = int(selected.sum())
        bad = int(y[valid][selected].sum())
        row = native.get(group)
        bins.append({"bin_index": group, "lower": None if group == -1 else _bound(edges[group]),
                     "upper": None if group == -1 else _bound(edges[group + 1]), "missing": group == -1,
                     "count": count, "bad_count": bad, "good_count": count - bad,
                     "bad_rate": bad / count if count else None,
                     "woe": float(row.woe) if row else None,
                     "iv_contribution": float(row.iv_contribution) if row else None})
    for row in bins:
        for metric in ("bad_rate", "woe", "iv_contribution"):
            value = row[metric]
            if value is not None and (not np.isfinite(value) or (metric != "woe" and value < 0)
                                      or (metric == "bad_rate" and value > 1)):
                raise FeatureError("分箱指标不在有效范围内，结果未发布。")
    if result and (not np.isfinite(result.total_iv) or result.total_iv < 0):
        raise FeatureError("分箱 IV 不在有效范围内，结果未发布。")
    rates = [row["bad_rate"] for row in bins if not row["missing"] and row["count"]]
    monotonic = None if len(rates) < 2 else (all(a <= b for a, b in zip(rates, rates[1:]))
                                          or all(a >= b for a, b in zip(rates, rates[1:])))
    return {"scope": scope, "membership_sha256": member_digest, "source_rows": int(mask.sum()),
            "label_rows": int(valid.sum()), "missing_label_rows": int((~valid).sum()),
            "feature_missing_rows": int(np.isnan(x).sum()), "sentinel_rows": int(sentinel_mask[mask].sum()),
            "finite_distinct_values": int(len(np.unique(x[np.isfinite(x)]))),
            "empty_numeric_bins": sum(row["count"] == 0 for row in bins if not row["missing"]),
            "status": "available" if unavailable is None else "limited", "unavailable_reason": unavailable,
            "total_iv": float(result.total_iv) if result else None, "monotonic": monotonic, "bins": bins,
            "independent_performance_claim": "not_established"}


def measure_binning(frame, request, members, *, edge_builder):
    values, labels, fit_mask, evaluations, sentinel_mask = inspect_inputs(frame, request)
    # Keep source rows/index intact; the existing trusted builder controls every
    # supported method, including its documented fixed algorithm constants.
    fit_frame = pd.DataFrame({request.feature: values[fit_mask], request.labels.target_col: labels[fit_mask]})
    inputs = request.tool_inputs()
    edges = np.asarray(edge_builder(fit_frame, inputs, SimpleNamespace(seed=request.binning.seed)), dtype=float)
    before = edges.copy()
    direction = None
    if request.binning.monotonic != "none":
        direction = monotonic_direction(values[fit_mask], labels[fit_mask], edges, direction=request.binning.monotonic)
        edges = monotonic_edges(values[fit_mask], labels[fit_mask], edges, direction=direction)
    if len(edges) < 2 or np.isnan(edges).any() or not np.all(np.diff(edges) > 0):
        raise FeatureError("分箱内核未能给出有效有序边界。")
    requested = request.binning.max_bins if request.binning.method != "manual" else len(request.binning.breakpoints) + 1
    fit = _sample_result(values, labels, fit_mask, edges, scope="fit_sample",
                         member_digest=members["fit"]["membership_sha256"], sentinel_mask=sentinel_mask)
    reports = [{"partition": partition, **_sample_result(values, labels, mask, edges, scope="disjoint_evaluation",
               member_digest=members["evaluations"][partition]["membership_sha256"], sentinel_mask=sentinel_mask)}
               for partition, mask in evaluations.items()]
    return {"schema_version": "reviewed-feature-binning.v1", "feature": request.feature,
            "method": request.binning.method, "requested_bins": requested, "initial_bins": len(before) - 1,
            "actual_bins": len(edges) - 1, "edges": [_bound(value) for value in edges],
            "edges_before_monotonic": [_bound(value) for value in before],
            "monotonic_requested": request.binning.monotonic, "monotonic_resolved": direction,
            "boundary_selection_uses_labels": request.binning.method in {"chimerge", "tree"} or direction is not None,
            "fit": fit, "evaluations": reports, "total_iv": fit["total_iv"],
            "woe_definition": "ln(smoothed_good_distribution / smoothed_bad_distribution); Laplace=0.5; recomputed per sample",
            "edge_interval_convention": "[lower, upper); infinite endpoints; missing is separate",
            "degraded_binning": len(edges) - 1 < requested,
            "empty_bin_semantics": "bad_rate=null; no observed risk evidence",
            "mutation_policy": "diagnostic_only_no_encoded_data_or_parameter_update"}
