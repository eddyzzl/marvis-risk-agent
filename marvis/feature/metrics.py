from __future__ import annotations

import hashlib

import numpy as np
from scipy.stats import rankdata

from marvis.feature.binning import assign_bins, equal_frequency_edges
from marvis.feature.contracts import FeatureMetrics
from marvis.feature.correlation import safe_correlation
from marvis.feature.errors import FeatureError
from marvis.feature.iv import compute_woe_iv
from marvis.feature.weights import woe_fit_weights


# FS-9: the equal-frequency IV binning convention used by feature_metrics() by default.
DEFAULT_IV_BINS = 10
PSI_VERSION = "psi.v2_with_missing"
LEGACY_PSI_VERSION = "psi.v1_without_missing"

# Public metric names accepted by ``selected_feature_metrics``.  The ordinary
# ``feature_metrics`` function below intentionally keeps its historical
# all-in-one contract for modeling/report callers; the V2 feature-analysis tool
# uses this selected variant so an unchecked metric does not incur hidden work.
SELECTABLE_BASE_METRICS = frozenset({"iv", "ks", "auc", "coverage", "lift"})


def feature_ks(scores: np.ndarray, target: np.ndarray) -> float:
    scores_arr, target_arr = _finite_binary_pairs(scores, target)
    if scores_arr.size == 0:
        return 0.0
    order = np.argsort(scores_arr, kind="mergesort")
    sorted_scores = scores_arr[order]
    sorted_target = target_arr[order]
    total_bad = int(np.sum(sorted_target == 1))
    total_good = int(np.sum(sorted_target == 0))
    if total_bad == 0 or total_good == 0:
        return 0.0
    cum_bad = np.cumsum(sorted_target == 1) / total_bad
    cum_good = np.cumsum(sorted_target == 0) / total_good
    change_points = np.r_[np.where(np.diff(sorted_scores) != 0)[0], len(sorted_scores) - 1]
    return float(np.max(np.abs(cum_bad[change_points] - cum_good[change_points])))


#: Rows above this count switch bootstrap_ks_ci to the reduced replicate count
#: (SEL-5) -- KS bootstrap is O(n log n) per replicate, and at a few hundred
#: thousand rows even 100 replicates already takes real wall-clock time inside
#: a multi-recipe comparison; the CI half-width barely tightens beyond 100
#: replicates once the sample itself is this large.
BOOTSTRAP_KS_LARGE_SAMPLE_ROWS = 200_000
#: Default replicate count for typical sample sizes (SEL-5 spec: n_boot=200).
BOOTSTRAP_KS_DEFAULT_N_BOOT = 200
#: Reduced replicate count for samples above BOOTSTRAP_KS_LARGE_SAMPLE_ROWS.
BOOTSTRAP_KS_LARGE_SAMPLE_N_BOOT = 100


def bootstrap_ks_ci(
    scores: np.ndarray,
    target: np.ndarray,
    *,
    seed: int,
    n_boot: int | None = None,
    confidence: float = 0.95,
) -> dict[str, float | int]:
    """Bootstrap confidence interval for the KS statistic (SEL-5).

    Stratified resampling: each bootstrap replicate resamples the bad (target==1)
    and good (target==0) rows independently, with replacement, at their original
    counts -- this holds the bad rate fixed across replicates so the CI reflects
    ranking-score sampling noise, not resampled class-balance noise. ``seed``
    fully determines the replicate draws (same seed + same scores/target always
    reproduces the same interval -- the platform's deterministic-metrics
    invariant); a fresh ``np.random.RandomState`` is derived from ``seed`` so the
    draw does not collide with any other seeded step in the training pipeline.

    ``n_boot`` defaults to ``BOOTSTRAP_KS_DEFAULT_N_BOOT`` (200); when the finite
    sample exceeds ``BOOTSTRAP_KS_LARGE_SAMPLE_ROWS`` (200k rows) and no explicit
    ``n_boot`` was passed, it is automatically lowered to
    ``BOOTSTRAP_KS_LARGE_SAMPLE_N_BOOT`` (100) to bound wall-clock cost.

    Returns ``{"ks": point estimate, "ci_low": ..., "ci_high": ..., "std": ...,
    "n_boot": replicates actually used}``. Degenerate inputs (fewer than 2 rows
    in either class, or the ``feature_ks`` point estimate itself falling back to
    0.0 because a class is empty) return a zero-width interval around the point
    estimate rather than raising -- CI computation is a reporting enhancement,
    never a hard blocker for a metric that otherwise computed fine.
    """
    scores_arr, target_arr = _finite_binary_pairs(scores, target)
    point = feature_ks(scores_arr, target_arr)
    n_rows = scores_arr.size
    if n_boot is None:
        n_boot = (
            BOOTSTRAP_KS_LARGE_SAMPLE_N_BOOT
            if n_rows > BOOTSTRAP_KS_LARGE_SAMPLE_ROWS
            else BOOTSTRAP_KS_DEFAULT_N_BOOT
        )
    bad_idx = np.flatnonzero(target_arr == 1)
    good_idx = np.flatnonzero(target_arr == 0)
    if bad_idx.size < 2 or good_idx.size < 2 or n_boot < 1:
        return {"ks": point, "ci_low": point, "ci_high": point, "std": 0.0, "n_boot": 0}
    rng = np.random.RandomState(_bootstrap_ks_seed(seed))
    replicates = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        bad_sample = bad_idx[rng.randint(0, bad_idx.size, size=bad_idx.size)]
        good_sample = good_idx[rng.randint(0, good_idx.size, size=good_idx.size)]
        sample_idx = np.concatenate([bad_sample, good_sample])
        replicates[i] = feature_ks(scores_arr[sample_idx], target_arr[sample_idx])
    alpha = (1.0 - confidence) / 2.0
    ci_low = float(np.quantile(replicates, alpha))
    ci_high = float(np.quantile(replicates, 1.0 - alpha))
    return {
        "ks": point,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "std": float(np.std(replicates, ddof=1)),
        "n_boot": int(n_boot),
    }


def _bootstrap_ks_seed(seed: int) -> int:
    """Deterministic seed derivation distinct from other seeded draws in the
    pipeline (mirrors recipes/common.py's ``_valid_fold_seed`` pattern)."""
    digest = hashlib.sha256(f"{int(seed)}:bootstrap_ks".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 2_147_483_647


def weighted_feature_ks(scores: np.ndarray, target: np.ndarray, weights: np.ndarray) -> float:
    scores_arr, target_arr, weight_arr = _finite_binary_weighted_triples(scores, target, weights)
    if scores_arr.size == 0:
        return 0.0
    order = np.argsort(scores_arr, kind="mergesort")
    sorted_scores = scores_arr[order]
    sorted_target = target_arr[order]
    sorted_weight = weight_arr[order]
    bad_weight = np.where(sorted_target == 1, sorted_weight, 0.0)
    good_weight = np.where(sorted_target == 0, sorted_weight, 0.0)
    total_bad = float(bad_weight.sum())
    total_good = float(good_weight.sum())
    if total_bad <= 0 or total_good <= 0:
        return 0.0
    cum_bad = np.cumsum(bad_weight) / total_bad
    cum_good = np.cumsum(good_weight) / total_good
    change_points = np.r_[np.where(np.diff(sorted_scores) != 0)[0], len(sorted_scores) - 1]
    return float(np.max(np.abs(cum_bad[change_points] - cum_good[change_points])))


def feature_auc(scores: np.ndarray, target: np.ndarray, *, direction_agnostic: bool = False) -> float:
    scores_arr, target_arr = _finite_binary_pairs(scores, target)
    pos = scores_arr[target_arr == 1]
    neg = scores_arr[target_arr == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.5
    ranks = rankdata(scores_arr)
    pos_ranks = ranks[target_arr == 1]
    auc = (pos_ranks.sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
    if direction_agnostic:
        auc = max(auc, 1 - auc)
    return float(auc)


def weighted_feature_auc(scores: np.ndarray, target: np.ndarray, weights: np.ndarray) -> float:
    scores_arr, target_arr, weight_arr = _finite_binary_weighted_triples(scores, target, weights)
    total_bad = float(weight_arr[target_arr == 1].sum())
    total_good = float(weight_arr[target_arr == 0].sum())
    if total_bad <= 0 or total_good <= 0:
        return 0.5
    order = np.argsort(scores_arr, kind="mergesort")
    sorted_scores = scores_arr[order]
    sorted_target = target_arr[order]
    sorted_weight = weight_arr[order]
    numerator = 0.0
    cumulative_good = 0.0
    start = 0
    n = sorted_scores.size
    while start < n:
        end = start + 1
        while end < n and sorted_scores[end] == sorted_scores[start]:
            end += 1
        group_target = sorted_target[start:end]
        group_weight = sorted_weight[start:end]
        group_bad = float(group_weight[group_target == 1].sum())
        group_good = float(group_weight[group_target == 0].sum())
        numerator += group_bad * cumulative_good + 0.5 * group_bad * group_good
        cumulative_good += group_good
        start = end
    return float(numerator / (total_bad * total_good))


def feature_lift(scores: np.ndarray, target: np.ndarray, *, bins: int = 10) -> list[float]:
    scores_arr, target_arr = _finite_binary_pairs(scores, target)
    if scores_arr.size == 0:
        return []
    base_rate = float(np.mean(target_arr == 1))
    edges = equal_frequency_edges(scores_arr, bins)
    assigned = assign_bins(scores_arr, edges)
    lifts = []
    for group in reversed(range(len(edges) - 1)):
        mask = assigned == group
        if not np.any(mask) or base_rate <= 0:
            lifts.append(0.0)
        else:
            lifts.append(float(np.mean(target_arr[mask] == 1) / base_rate))
    return lifts


def head_tail_lift(
    values: np.ndarray,
    target: np.ndarray,
    *,
    fractions: tuple[float, ...] = (0.05, 0.10),
    min_rows: int = 20,
) -> dict[str, float | None]:
    """Risk-direction-aware lift at the head (highest-risk) and tail (lowest-risk)
    extremes of a feature, at the given row fractions (spec §2 头尾 lift).

    The head is the slice of rows at the feature's high-bad-rate end and the tail the
    low-bad-rate end. Which end is which is set by the SIGN of the feature↔target
    correlation, so a positively- and a negatively-associated feature both report
    head = high-risk-end. ``lift`` = bad rate within the slice ÷ overall bad rate.

    Deterministic: stable mergesort + exact integer row counts, no RNG and no model,
    so it preserves the deterministic-metric invariant. Returns ``None`` for every key
    when there are too few labelled rows (< ``min_rows``) or the overall bad rate is 0.
    """
    keys = [f"lift_{end}_{int(round(frac * 100))}" for frac in fractions for end in ("head", "tail")]
    scores_arr, target_arr = _finite_binary_pairs(values, target)
    n = scores_arr.size
    base_rate = float(np.mean(target_arr == 1)) if n else 0.0
    if n < min_rows or base_rate <= 0:
        return {key: None for key in keys}
    # risk_sign: +1 → larger feature value = higher risk; -1 → inverted. A flat or
    # U-shaped feature yields corr≈0 → deterministic fallback to +1 (its slices land
    # at lift≈1, so the head/tail labelling is moot).
    risk_sign = float(np.sign(safe_correlation(scores_arr, target_arr.astype(float)))) or 1.0
    order = np.argsort(risk_sign * scores_arr, kind="mergesort")  # ascending risk
    result: dict[str, float | None] = {}
    for frac in fractions:
        count = max(1, int(np.floor(frac * n)))
        pct = int(round(frac * 100))
        result[f"lift_head_{pct}"] = float(np.mean(target_arr[order[-count:]] == 1) / base_rate)
        result[f"lift_tail_{pct}"] = float(np.mean(target_arr[order[:count]] == 1) / base_rate)
    return result


def compute_psi(
    expected_dist: np.ndarray,
    actual_dist: np.ndarray,
    *,
    smoothing: float = 1e-6,
    missing_bin: bool = False,
) -> float:
    expected = np.asarray(expected_dist, dtype=float)
    actual = np.asarray(actual_dist, dtype=float)
    if expected.shape != actual.shape:
        raise FeatureError("PSI distributions must have the same shape")
    if np.any(expected < 0) or np.any(actual < 0):
        raise FeatureError("PSI distributions must be non-negative")
    # An absent missing bin on both sides must not perturb historical values
    # through the zero-bin smoothing and re-normalization below.
    if missing_bin and expected.size and expected[-1] == actual[-1] == 0:
        expected, actual = expected[:-1], actual[:-1]
    expected = np.where(expected <= 0, smoothing, expected)
    actual = np.where(actual <= 0, smoothing, actual)
    expected_total = float(expected.sum())
    actual_total = float(actual.sum())
    if expected_total <= 0 or actual_total <= 0:
        return 0.0
    expected = expected / expected_total
    actual = actual / actual_total
    psi = float(np.sum((actual - expected) * np.log(actual / expected)))
    return max(0.0, psi)


def feature_psi(
    base_values: np.ndarray,
    compare_values: np.ndarray,
    edges: np.ndarray,
    *,
    smoothing: float = 1e-6,
) -> float:
    return compute_psi(
        _bin_distribution(base_values, edges),
        _bin_distribution(compare_values, edges),
        smoothing=smoothing,
        missing_bin=True,
    )


def weighted_feature_psi(
    base_values: np.ndarray,
    compare_values: np.ndarray,
    edges: np.ndarray,
    *,
    base_weights: np.ndarray,
    compare_weights: np.ndarray,
    smoothing: float = 1e-6,
) -> float:
    return compute_psi(
        _weighted_bin_distribution(base_values, edges, base_weights),
        _weighted_bin_distribution(compare_values, edges, compare_weights),
        smoothing=smoothing,
        missing_bin=True,
    )


def missing_rate_comparison(base_values, compare_values) -> dict:
    expected, actual = (np.asarray(values, dtype=float) for values in (base_values, compare_values))
    expected_rate = float(np.mean(~np.isfinite(expected))) if expected.size else 0.0
    actual_rate = float(np.mean(~np.isfinite(actual))) if actual.size else 0.0
    return {"psi_version": PSI_VERSION, "missing_rate_expected": expected_rate,
            "missing_rate_actual": actual_rate, "missing_rate_delta": actual_rate - expected_rate}


def feature_metrics(
    values: np.ndarray,
    target: np.ndarray,
    *,
    feature: str,
    bins: int = DEFAULT_IV_BINS,
    compare_values: np.ndarray | None = None,
    sample_weight: np.ndarray | None = None,
    woe_weight_mode: str = "frequency",
) -> FeatureMetrics:
    """Feature profile; sample_weight applies to IV binning and WOE counts.

    Other fields retain their existing row-based diagnostic definitions.
    """
    values_arr = np.asarray(values, dtype=float)
    weights = woe_fit_weights(sample_weight, values_arr.shape, woe_weight_mode)
    finite_values = values_arr[np.isfinite(values_arr)]
    valid_count = int(finite_values.size)
    unique_values, value_counts = np.unique(finite_values, return_counts=True)
    unique_count = int(unique_values.size)
    edges = equal_frequency_edges(values_arr, bins, sample_weight=weights, sampling_quantiles=woe_weight_mode == "sampling")
    try:
        iv = compute_woe_iv(values_arr, target, edges, feature=feature, sample_weight=weights).total_iv
    except FeatureError:
        iv = 0.0
    lift = feature_lift(values_arr, target, bins=bins)
    psi_edges = edges if weights is None else equal_frequency_edges(values_arr, bins)
    psi = feature_psi(values_arr, compare_values, psi_edges) if compare_values is not None else None
    return FeatureMetrics(
        feature=feature,
        iv=iv,
        ks=feature_ks(values_arr, target),
        auc=feature_auc(values_arr, target, direction_agnostic=True),
        psi=psi,
        missing_rate=float(np.mean(~np.isfinite(values_arr))),
        unique_count=unique_count,
        lift_top_bin=lift[0] if lift else 0.0,
        valid_count=valid_count,
        unique_rate=float(unique_count / valid_count) if valid_count else 0.0,
        mode_rate=float(value_counts.max() / valid_count) if valid_count else 0.0,
        zero_rate=float(np.mean(finite_values == 0)) if valid_count else 0.0,
        mean=float(np.mean(finite_values)) if valid_count else None,
        std=float(np.std(finite_values, ddof=1)) if valid_count > 1 else (0.0 if valid_count else None),
        min=float(np.min(finite_values)) if valid_count else None,
        q25=float(np.quantile(finite_values, 0.25)) if valid_count else None,
        median=float(np.median(finite_values)) if valid_count else None,
        q75=float(np.quantile(finite_values, 0.75)) if valid_count else None,
        max=float(np.max(finite_values)) if valid_count else None,
    )


def selected_feature_metrics(
    values: np.ndarray,
    target: np.ndarray | None,
    *,
    feature: str,
    selected: set[str] | frozenset[str],
    bins: int = DEFAULT_IV_BINS,
    compare_values: np.ndarray | None = None,
    sample_weight: np.ndarray | None = None,
    woe_weight_mode: str = "frequency",
) -> dict:
    """Compute only explicitly selected per-feature metrics.

    ``feature_metrics`` predates the FEATURE spec's checkbox contract and
    always computes IV, KS, AUC, lift, quality statistics and optional PSI.
    Keeping that API intact avoids changing modeling callers.  This companion
    is the strict opt-in seam used by ``feature.compute_feature_metrics``:
    omitted metrics are absent from the returned mapping and their underlying
    algorithms are never called.

    A missing target produces a structured ``*_reason`` payload for selected
    supervised metrics instead of failing unrelated unsupervised metrics such
    as coverage.  The caller can therefore surface an auditable ``n/a``.
    """

    requested = {str(item).strip().lower() for item in selected}
    row: dict = {"feature": str(feature)}
    values_arr = np.asarray(values, dtype=float)
    weights = woe_fit_weights(sample_weight, values_arr.shape, woe_weight_mode)

    if "coverage" in requested:
        finite_values = values_arr[np.isfinite(values_arr)]
        valid_count = int(finite_values.size)
        unique_values, value_counts = np.unique(finite_values, return_counts=True)
        unique_count = int(unique_values.size)
        total_count = int(values_arr.size)
        row.update({
            "coverage": float(valid_count / total_count) if total_count else 0.0,
            "missing_rate": float(np.mean(~np.isfinite(values_arr))) if total_count else 0.0,
            "valid_count": valid_count,
            "unique_count": unique_count,
            "unique_rate": float(unique_count / valid_count) if valid_count else 0.0,
            "mode_rate": float(value_counts.max() / valid_count) if valid_count else 0.0,
            "zero_rate": float(np.mean(finite_values == 0)) if valid_count else 0.0,
            "mean": float(np.mean(finite_values)) if valid_count else None,
            "std": (
                float(np.std(finite_values, ddof=1))
                if valid_count > 1
                else (0.0 if valid_count else None)
            ),
            "min": float(np.min(finite_values)) if valid_count else None,
            "q25": float(np.quantile(finite_values, 0.25)) if valid_count else None,
            "median": float(np.median(finite_values)) if valid_count else None,
            "q75": float(np.quantile(finite_values, 0.75)) if valid_count else None,
            "max": float(np.max(finite_values)) if valid_count else None,
        })

    supervised = requested & {"iv", "ks", "auc", "lift"}
    if supervised and target is None:
        reason = {
            "code": "missing_dependency",
            "metric_dependency": "target_col",
            "message": "未提供可用目标列；该指标需要 0/1 目标列。",
        }
        for metric in sorted(supervised):
            output_key = "lift_top_bin" if metric == "lift" else metric
            row[output_key] = None
            row[f"{output_key}_reason"] = dict(reason)
        return row

    target_arr = None if target is None else np.asarray(target, dtype=float)
    if "iv" in requested:
        edges = equal_frequency_edges(values_arr, bins, sample_weight=weights, sampling_quantiles=woe_weight_mode == "sampling")
        try:
            row["iv"] = compute_woe_iv(
                values_arr,
                target_arr,
                edges,
                feature=feature,
                sample_weight=weights,
            ).total_iv
        except FeatureError as exc:
            row["iv"] = None
            row["iv_reason"] = {
                "code": "metric_unavailable",
                "message": str(exc),
            }
    if "ks" in requested:
        row["ks"] = feature_ks(values_arr, target_arr)
    if "auc" in requested:
        row["auc"] = feature_auc(values_arr, target_arr, direction_agnostic=True)
    if "lift" in requested:
        lift = feature_lift(values_arr, target_arr, bins=bins)
        row["lift_top_bin"] = lift[0] if lift else 0.0
    if "psi" in requested:
        if compare_values is None:
            row["psi"] = None
            row["psi_reason"] = {
                "code": "missing_dependency",
                "metric_dependency": "compare_dataset_id",
                "message": "未提供对比数据集；PSI 需要基准样本和对比样本。",
            }
        else:
            edges = equal_frequency_edges(values_arr, bins)
            row["psi"] = feature_psi(values_arr, compare_values, edges)
            row.update(missing_rate_comparison(values_arr, compare_values))
    return row


def _bin_distribution(values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    assigned = assign_bins(values, edges)
    bins = np.where(assigned >= 0, assigned, len(edges) - 1)
    counts = np.bincount(bins, minlength=len(edges)).astype(float)
    return counts / counts.sum() if counts.sum() else counts


# The last bin always represents non-finite values, including all-missing data.
psi_distribution = _bin_distribution


def _weighted_bin_distribution(values: np.ndarray, edges: np.ndarray, weights: np.ndarray) -> np.ndarray:
    values_arr = np.asarray(values, dtype=float)
    weight_arr = np.asarray(weights, dtype=float)
    if values_arr.shape != weight_arr.shape:
        raise FeatureError("values and weights must have the same shape")
    assigned = assign_bins(values_arr, edges)
    valid = np.isfinite(weight_arr)
    if not np.any(valid):
        return np.zeros(len(edges), dtype=float)
    clipped_weights = np.clip(weight_arr[valid], 0.0, None)
    counts = np.bincount(
        np.where(assigned[valid] >= 0, assigned[valid], len(edges) - 1),
        weights=clipped_weights,
        minlength=len(edges),
    ).astype(float)
    total = float(counts.sum())
    return counts / total if total > 0 else np.zeros(len(edges), dtype=float)


def _finite_binary_pairs(scores: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    scores_arr = np.asarray(scores, dtype=float)
    target_arr = np.asarray(target, dtype=float)
    if scores_arr.shape != target_arr.shape:
        raise FeatureError("scores and target must have the same shape")
    mask = np.isfinite(scores_arr) & np.isfinite(target_arr)
    scores_arr = scores_arr[mask]
    target_arr = target_arr[mask]
    if target_arr.size and not np.all(np.isin(target_arr, [0, 1])):
        raise FeatureError("target must be binary 0/1")
    return scores_arr, target_arr.astype(int)


def _finite_binary_weighted_triples(
    scores: np.ndarray,
    target: np.ndarray,
    weights: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    scores_arr = np.asarray(scores, dtype=float)
    target_arr = np.asarray(target, dtype=float)
    weight_arr = np.asarray(weights, dtype=float)
    if scores_arr.shape != target_arr.shape or scores_arr.shape != weight_arr.shape:
        raise FeatureError("scores, target, and weights must have the same shape")
    mask = np.isfinite(scores_arr) & np.isfinite(target_arr) & np.isfinite(weight_arr) & (weight_arr >= 0)
    scores_arr = scores_arr[mask]
    target_arr = target_arr[mask]
    weight_arr = weight_arr[mask]
    if target_arr.size and not np.all(np.isin(target_arr, [0, 1])):
        raise FeatureError("target must be binary 0/1")
    return scores_arr, target_arr.astype(int), weight_arr


__all__ = [
    "DEFAULT_IV_BINS",
    "PSI_VERSION",
    "LEGACY_PSI_VERSION",
    "bootstrap_ks_ci",
    "compute_psi",
    "feature_auc",
    "feature_ks",
    "feature_lift",
    "feature_metrics",
    "selected_feature_metrics",
    "SELECTABLE_BASE_METRICS",
    "feature_psi",
    "head_tail_lift",
    "missing_rate_comparison",
    "psi_distribution",
    "weighted_feature_auc",
    "weighted_feature_ks",
    "weighted_feature_psi",
]
