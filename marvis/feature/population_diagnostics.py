"""Read-only PSI and correlation diagnostics over explicitly defined members.

Both diagnostics keep "could not be computed" apart from a measured value: an
identical pair of populations is refused rather than reported as PSI=0, and an
undefined correlation stays ``None`` instead of the historical matrix's 0.0.
"""
from decimal import Decimal

import numpy as np
import pandas as pd
from pandas.api.types import is_complex_dtype, is_numeric_dtype

from marvis.feature.binning import assign_bins, equal_frequency_edges
from marvis.feature.correlation import vif
from marvis.feature.errors import FeatureError
from marvis.feature.metrics import PSI_VERSION, feature_psi, missing_rate_comparison

PSI_SMOOTHING = 1e-6  # The platform PSI convention (``feature_psi``) uses the same constant.


def _bound(value):
    return "-inf" if value == -np.inf else "+inf" if value == np.inf else float(value)


def numeric_values(frame, feature, sentinel_values):
    """Exact numeric feature values with declared sentinels as missing; text is never coerced."""
    if feature not in frame.columns:
        raise FeatureError("诊断字段不存在。")
    source = frame[feature]
    if is_complex_dtype(source.dtype) or (not is_numeric_dtype(source.dtype) and
            not all(isinstance(value, Decimal) for value in source.dropna())):
        raise FeatureError("诊断只接受数值字段；不会把文本隐式转为数值。")
    if any(isinstance(value, (int, np.integer)) and int(float(value)) != int(value) for value in source.dropna()):
        raise FeatureError("诊断字段含无法无损表示的超大整数，请先明确处理其精度。")
    sentinel_mask = source.isin(sentinel_values or []).to_numpy(dtype=bool)
    values = source.mask(sentinel_mask).to_numpy(dtype=float, na_value=np.nan)
    if np.isinf(values).any():
        raise FeatureError("诊断字段含无穷值，请先明确处理；不会把无穷值当缺失。")
    return values, sentinel_mask


def population_mask(frame, population):
    """Members whose text value equals a declared value; every declared value must occur."""
    if population.column not in frame.columns:
        raise FeatureError("人群定义的字段不存在。")
    series = frame[population.column]
    present = series.notna().to_numpy(dtype=bool)
    text = series.astype(str).to_numpy()
    observed = set(text[present].tolist())
    if set(population.values) - observed:
        raise FeatureError("人群定义里有取值在数据中不存在，请核对字段原值（不会做模糊匹配）。")
    return present & np.isin(text, list(population.values))


def psi_members(frame, request):
    base = population_mask(frame, request.base)
    compare = population_mask(frame, request.compare)
    if np.array_equal(base, compare):
        raise FeatureError("两个人群的成员完全相同，不能作为稳定性比较。")
    return base, compare


def correlation_members(frame, request):
    if request.population is None:
        return np.ones(len(frame), dtype=bool)
    return population_mask(frame, request.population)


def _distribution_counts(values, edges):
    assigned = assign_bins(values, edges)
    return np.bincount(np.where(assigned >= 0, assigned, len(edges) - 1), minlength=len(edges)).astype(int)


def _psi_contributions(base_counts, compare_counts):
    """Per-bin terms of ``compute_psi`` with missing_bin=True, reproduced term by term."""
    expected = base_counts / base_counts.sum()
    actual = compare_counts / compare_counts.sum()
    keep = np.ones(len(expected), dtype=bool)
    if expected[-1] == actual[-1] == 0:
        keep[-1] = False
    expected = np.where(expected[keep] <= 0, PSI_SMOOTHING, expected[keep])
    actual = np.where(actual[keep] <= 0, PSI_SMOOTHING, actual[keep])
    expected, actual = expected / expected.sum(), actual / actual.sum()
    terms = np.full(len(keep), np.nan)
    terms[keep] = (actual - expected) * np.log(actual / expected)
    return terms


def _population_profile(values, sentinel_mask, mask, digest, population):
    x = values[mask]
    finite = np.isfinite(x)
    return {"column": population.column, "values": list(population.values), "membership_sha256": digest,
            "rows": int(mask.sum()), "finite_rows": int(finite.sum()), "missing_rows": int((~finite).sum()),
            "sentinel_rows": int(sentinel_mask[mask].sum()),
            "finite_distinct_values": int(len(np.unique(x[finite])))}


def measure_psi(frame, request, members):
    values, sentinel_mask = numeric_values(frame, request.feature, request.sentinel_values)
    base_mask, compare_mask = psi_members(frame, request)
    base = _population_profile(values, sentinel_mask, base_mask, members["base"]["membership_sha256"], request.base)
    compare = _population_profile(values, sentinel_mask, compare_mask, members["compare"]["membership_sha256"],
                                  request.compare)
    base_values, compare_values = values[base_mask], values[compare_mask]
    edges = equal_frequency_edges(base_values, request.bins)
    reason = ("insufficient_rows" if min(base["rows"], compare["rows"]) < request.min_population_rows
              else "base_not_binnable" if len(edges) - 1 < 2 else None)
    base_counts, compare_counts = (_distribution_counts(base_values, edges), _distribution_counts(compare_values, edges))
    terms = _psi_contributions(base_counts, compare_counts) if reason is None else None
    psi = None
    if reason is None:
        psi = float(feature_psi(base_values, compare_values, edges, smoothing=PSI_SMOOTHING))
        # The table's terms and the platform PSI must be the same number.
        if not np.isfinite(psi) or abs(float(np.nansum(terms)) - psi) > 1e-9 * max(1.0, psi):
            raise FeatureError("PSI 分箱明细与平台 PSI 不一致，结果未发布。")
    rows = []
    for index in range(len(edges)):
        missing = index == len(edges) - 1
        term = None if terms is None or not np.isfinite(terms[index]) else float(terms[index])
        rows.append({"bin_index": -1 if missing else index, "missing": missing,
                     "lower": None if missing else _bound(edges[index]),
                     "upper": None if missing else _bound(edges[index + 1]),
                     "base_count": int(base_counts[index]), "compare_count": int(compare_counts[index]),
                     "base_share": float(base_counts[index] / base_counts.sum()) if base_counts.sum() else None,
                     "compare_share": float(compare_counts[index] / compare_counts.sum()) if compare_counts.sum() else None,
                     "psi_contribution": term})
    overlap = int((base_mask & compare_mask).sum())
    return {"schema_version": "reviewed-feature-psi.v1", "feature": request.feature, "psi_version": PSI_VERSION,
            "requested_bins": request.bins, "actual_bins": len(edges) - 1,
            "edges": [_bound(value) for value in edges], "base": base, "compare": compare,
            "overlap_rows": overlap, "min_population_rows": request.min_population_rows,
            "status": "available" if reason is None else "limited", "unavailable_reason": reason, "psi": psi,
            **missing_rate_comparison(base_values, compare_values), "bins": rows,
            "psi_definition": "equal-frequency edges from the base population; missing is its own bin; "
                              "shares smoothed at 1e-6; sum((compare-base)*ln(compare/base))",
            "degraded_binning": len(edges) - 1 < request.bins,
            "stability_claim": "not_established_by_psi_alone",
            "mutation_policy": "diagnostic_only_no_data_or_parameter_update"}


def _correlation(x, y, method):
    if method == "spearman":
        x, y = pd.Series(x).rank().to_numpy(), pd.Series(y).rank().to_numpy()
    value = float(np.corrcoef(x, y)[0, 1])
    return max(-1.0, min(1.0, value)) if np.isfinite(value) else None


def measure_correlation(frame, request, members):
    mask = correlation_members(frame, request)
    columns = {feature: numeric_values(frame, feature, request.sentinel_values) for feature in request.features}
    matrix = {feature: values[mask] for feature, (values, _sentinels) in columns.items()}
    profiles = []
    for feature in request.features:
        x = matrix[feature]
        finite = np.isfinite(x)
        distinct = int(len(np.unique(x[finite])))
        profiles.append({"feature": feature, "non_missing_rows": int(finite.sum()), "distinct_values": distinct,
                         "sentinel_rows": int(columns[feature][1][mask].sum()),
                         "status": "all_missing" if not finite.any() else "constant" if distinct < 2 else "varying"})
    size = len(request.features)
    values = [[None] * size for _ in range(size)]
    pair_rows = [[0] * size for _ in range(size)]
    pairs = []
    for i, left in enumerate(request.features):
        pair_rows[i][i] = profiles[i]["non_missing_rows"]
        values[i][i] = 1.0 if profiles[i]["status"] == "varying" else None
        for j in range(i + 1, size):
            right = request.features[j]
            both = np.isfinite(matrix[left]) & np.isfinite(matrix[right])
            n = int(both.sum())
            x, y = matrix[left][both], matrix[right][both]
            reason = ("insufficient_pairs" if n < request.min_pair_rows else
                      "constant_on_paired_rows" if len(np.unique(x)) < 2 or len(np.unique(y)) < 2 else None)
            r = None if reason else _correlation(x, y, request.method)
            if r is None and reason is None:
                reason = "not_computable"
            values[i][j] = values[j][i] = r
            pair_rows[i][j] = pair_rows[j][i] = n
            pairs.append({"left": left, "right": right, "correlation": r, "paired_rows": n,
                          "status": "available" if reason is None else "limited", "unavailable_reason": reason,
                          "exceeds_threshold": None if r is None else abs(r) >= request.threshold})
    usable = [row["feature"] for row in profiles if row["status"] == "varying"]
    complete = pd.DataFrame({feature: matrix[feature] for feature in usable}).dropna()
    constant_in_complete = ([feature for feature in usable if complete[feature].nunique() < 2]
                            if len(complete) else [])
    design = [feature for feature in usable if feature not in constant_in_complete]
    # ``vif`` returns 0.0 when no complete rows exist; that would read as "no
    # collinearity", so the same row floor it applies is checked here first.
    enough_rows = len(design) >= 2 and len(complete) >= max(30, 2 * len(design))
    estimated = vif(complete, design) if enough_rows else {}
    vif_rows = []
    for row in profiles:
        feature = row["feature"]
        value = estimated.get(feature)
        reason = ("excluded_all_missing" if row["status"] == "all_missing" else
                  "excluded_constant" if row["status"] == "constant" else
                  "constant_on_complete_rows" if feature in constant_in_complete else
                  "fewer_than_two_usable_features" if len(design) < 2 else
                  "insufficient_complete_rows" if not enough_rows or value is None else None)
        vif_rows.append({"feature": feature, "vif": None if reason else float(value),
                         "status": "available" if reason is None else "limited", "unavailable_reason": reason})
    return {"schema_version": "reviewed-feature-correlation.v1", "features": list(request.features),
            "method": request.method, "threshold": request.threshold, "min_pair_rows": request.min_pair_rows,
            "members": {"scope": "population" if request.population is not None else "all_rows",
                        "rows": int(mask.sum()), "membership_sha256": members["members"]["membership_sha256"],
                        **({"column": request.population.column, "values": list(request.population.values)}
                           if request.population is not None else {})},
            "feature_profiles": profiles, "matrix": values, "pair_rows": pair_rows, "pairs": pairs,
            "high_correlation_pairs": [row for row in pairs if row["exceeds_threshold"]],
            "vif": vif_rows, "vif_complete_rows": int(len(complete)),
            "vif_method": "linear OLS on listwise-complete rows; does not change with the correlation method",
            "undefined_correlation_policy": "null_not_zero",
            "causal_claim": "none", "mutation_policy": "diagnostic_only_no_column_removed"}
