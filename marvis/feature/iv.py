from __future__ import annotations

import numpy as np

from marvis.feature.binning import assign_bins, chimerge_edges, monotonic_direction, monotonic_edges
from marvis.feature.contracts import Bin, BinningResult, WOEResult
from marvis.feature.errors import FeatureError
from marvis.feature.weights import validated_sample_weight


def scorecard_binning(values, target, *, feature, max_bins, enforce_monotonic, direction,
                      fit_weights, weight_mode) -> tuple[BinningResult, str]:
    """Fit one scorecard feature using the masses of this training partition."""
    edges = chimerge_edges(values, target, max_bins=max_bins, min_bin_pct=0.05,
                           sample_weight=fit_weights, sampling_quantiles=weight_mode == "sampling")
    resolved = "not_enforced"
    if enforce_monotonic:
        resolved = monotonic_direction(values, target, edges, direction=direction, sample_weight=fit_weights)
        edges = monotonic_edges(values, target, edges, direction=resolved, sample_weight=fit_weights)
    return compute_woe_iv(values, target, edges, feature=feature, sample_weight=fit_weights), resolved


def _smoothed_woe_iv(
    bad: float,
    good: float,
    total_bad: float,
    total_good: float,
    n_groups: int,
    *,
    smoothing: float,
) -> tuple[float, float]:
    """Single platform-wide Laplace-smoothed WOE/IV kernel (T2-5).

    ``WOE = ln(good_dist / bad_dist)`` and ``IV_contribution = (good_dist - bad_dist) * WOE``,
    where each distribution is Laplace-smoothed by ``smoothing`` over ``n_groups`` groups.
    Shared verbatim by :func:`compute_woe_iv` (numeric bins) and
    :func:`marvis.feature.encode.categorical_woe_encode` (raw categories + NaN bucket) so
    the two never drift. Higher WOE means the group is more good-customer heavy.
    """
    bad_dist = (bad + smoothing) / (total_bad + smoothing * n_groups)
    good_dist = (good + smoothing) / (total_good + smoothing * n_groups)
    woe = float(np.log(good_dist / bad_dist))
    iv_contribution = float((good_dist - bad_dist) * woe)
    return woe, iv_contribution


def compute_woe_iv(
    values: np.ndarray,
    target: np.ndarray,
    edges: np.ndarray,
    *,
    feature: str,
    smoothing: float = 0.5,
    na_as_bin: bool = True,
    sample_weight: np.ndarray | None = None,
) -> BinningResult:
    """Compute WOE/IV with a single platform-wide convention.

    WOE_i = ln(good_i_dist / bad_i_dist), with Laplace smoothing.
    IV_i = (good_i_dist - bad_i_dist) * WOE_i.

    Higher WOE means the bin is more good-customer heavy.
    """
    arr = np.asarray(values, dtype=float)
    tgt = np.asarray(target, dtype=float)
    if arr.shape != tgt.shape:
        raise FeatureError("values and target must have the same shape")
    weights = validated_sample_weight(sample_weight, arr.shape)
    valid_target = np.isfinite(tgt)
    if weights is not None:
        valid_target &= weights > 0
        weights = weights[valid_target]
    target_values = tgt[valid_target]
    if target_values.size == 0 or not np.all(np.isin(target_values, [0, 1])):
        raise FeatureError("target must be binary 0/1")
    unique_target = set(np.unique(target_values).astype(int).tolist())
    if len(unique_target) < 2:
        raise FeatureError("target must contain both good and bad classes")

    bin_index = assign_bins(arr[valid_target], np.asarray(edges, dtype=float))
    target_int = target_values.astype(int)
    if na_as_bin:
        groups = list(range(len(edges) - 1))
        if np.any(bin_index == -1):
            groups.append(-1)
        denominator_mask = np.ones_like(target_int, dtype=bool)
    else:
        groups = list(range(len(edges) - 1))
        denominator_mask = bin_index != -1

    denominator_target = target_int[denominator_mask]
    if weights is None:
        total_bad = int(np.sum(denominator_target == 1))
        total_good = int(np.sum(denominator_target == 0))
    else:
        denominator_weights = weights[denominator_mask]
        total_bad = float(denominator_weights[denominator_target == 1].sum())
        total_good = float(denominator_weights[denominator_target == 0].sum())
    if total_bad == 0 or total_good == 0:
        raise FeatureError("target must contain both good and bad classes")

    bins = []
    total_iv = 0.0
    group_count = len(groups)
    for group in groups:
        mask = bin_index == group
        count = int(np.sum(mask)) if weights is None else float(weights[mask].sum())
        bad = int(np.sum(target_int[mask] == 1)) if weights is None else float(weights[mask & (target_int == 1)].sum())
        good = count - bad
        woe, iv_contribution = _smoothed_woe_iv(
            bad, good, total_bad, total_good, group_count, smoothing=smoothing
        )
        total_iv += iv_contribution
        bins.append(
            Bin(
                index=group,
                lower=_lower_edge(edges, group),
                upper=_upper_edge(edges, group),
                count=count,
                bad_count=bad,
                good_count=good,
                bad_rate=(bad / count if count else 0.0),
                woe=woe,
                iv_contribution=iv_contribution,
            )
        )

    na_bin = next((item for item in bins if item.index == -1), None)
    real_bins = tuple(item for item in bins if item.index != -1)
    return BinningResult(
        feature=feature,
        method="given",
        bins=real_bins,
        edges=tuple(float(value) for value in edges),
        total_iv=round(float(total_iv), 6),
        monotonic=_is_monotonic([item.bad_rate for item in real_bins]),
        na_bin=na_bin,
    )


def woe_result_from_binning(binning: BinningResult) -> WOEResult:
    return WOEResult(
        feature=binning.feature,
        edges=binning.edges,
        woe_by_bin=tuple(item.woe for item in binning.bins),
        na_woe=binning.na_bin.woe if binning.na_bin is not None else None,
    )


def _lower_edge(edges: np.ndarray, group: int) -> float:
    if group == -1:
        return float("nan")
    return float(edges[group])


def _upper_edge(edges: np.ndarray, group: int) -> float:
    if group == -1:
        return float("nan")
    return float(edges[group + 1])


def _is_monotonic(values: list[float]) -> bool:
    if len(values) <= 2:
        return True
    increasing = all(left <= right for left, right in zip(values, values[1:]))
    decreasing = all(left >= right for left, right in zip(values, values[1:]))
    return increasing or decreasing


__all__ = ["compute_woe_iv", "woe_result_from_binning"]
