"""Weight conventions used when fitting scorecard bins and WOE."""

import numpy as np

from marvis.feature.errors import FeatureError


WOE_WEIGHTING_VERSION = "marvis.woe.frequency_weighted.v1"
WOE_WEIGHTING_NOTE = "分箱与 WOE 按样本权重计算"
SAMPLING_WOE_VERSION = "marvis.woe.sampling_weighted.v1"
WOE_WEIGHT_UNITS = {
    WOE_WEIGHTING_VERSION: "sample_weight_sum",
    SAMPLING_WOE_VERSION: "normalized_sample_weight_sum",
}


def woe_weighting_version(mode: str) -> str:
    if mode == "sampling":
        return SAMPLING_WOE_VERSION
    if mode == "frequency":
        return WOE_WEIGHTING_VERSION
    raise FeatureError("woe_weight_mode must be 'frequency' or 'sampling'")


def resolve_woe_weight_mode(mode: str, sample_weight_col: str | None) -> str:
    woe_weighting_version(mode)
    if mode == "sampling" and not (isinstance(sample_weight_col, str) and sample_weight_col.strip()):
        raise FeatureError("sampling WOE requires sample_weight_col")
    return mode


def woe_weighting_metadata(sample_weight_col: str | None = None, *, mode: str = "frequency") -> dict:
    version = woe_weighting_version(mode)
    return {
        "version": version,
        "count_unit": WOE_WEIGHT_UNITS[version],
        "smoothing": 0.5,
        "prebin_quantiles": ("weighted_cdf_midpoints" if mode == "sampling"
                             else "integer_frequency_linear_or_fractional_weighted_cdf"),
        "note": ("分箱与 WOE 按抽样权重计算，拟合集中正权重的均值归一为 1"
                 if mode == "sampling" else WOE_WEIGHTING_NOTE),
        **({"sample_weight_col": sample_weight_col} if sample_weight_col else {}),
    }


def woe_fit_weights(sample_weight, shape: tuple[int, ...], mode: str) -> np.ndarray | None:
    """Set the mass used by WOE smoothing, ChiMerge and scorecard LR regularization."""
    woe_weighting_version(mode)
    if mode == "frequency":
        validated_sample_weight(sample_weight, shape)
        return None if sample_weight is None else np.asarray(sample_weight, dtype=float)
    if sample_weight is None:
        raise FeatureError("sampling WOE requires sample_weight_col")
    weights = _weight_vector(sample_weight, shape)
    positive = weights > 0
    if not positive.any():
        raise FeatureError("sample_weight must have a positive total")
    # Dividing by the maximum first also supports finite weights whose sum
    # would overflow. Stabilize relative masses at 44 binary significant bits
    # to keep ChiMerge tie-breaking stable across changes of units.
    mantissa, exponent = np.frexp(weights / weights.max())
    relative = np.ldexp(np.rint(np.ldexp(mantissa, 44)), exponent - 44)
    if np.any(relative[positive] == 0):
        raise FeatureError("sampling weight range exceeds floating-point precision")
    return relative * (np.count_nonzero(positive) / relative.sum())


def validated_sample_weight(sample_weight: np.ndarray | None, shape: tuple[int, ...]) -> np.ndarray | None:
    """Validate before filtering labels/values; unit weights use the legacy path.

    Individual zero weights have no influence. Negative, non-finite, misaligned
    and all-zero weights are errors, never silently dropped or replaced.
    """
    if sample_weight is None:
        return None
    weights = _weight_vector(sample_weight, shape)
    with np.errstate(over="ignore"):
        total = float(weights.sum())
    if not np.isfinite(total) or total <= 0:
        raise FeatureError("sample_weight must have a finite positive total")
    return None if np.all(weights == 1) else weights


def _weight_vector(sample_weight, shape: tuple[int, ...]) -> np.ndarray:
    try:
        weights = np.asarray(sample_weight, dtype=float)
    except (TypeError, ValueError) as exc:
        raise FeatureError("sample_weight must be a numeric one-dimensional array") from exc
    if weights.ndim != 1 or weights.shape != shape:
        raise FeatureError("sample_weight must have the same one-dimensional shape as values")
    if not np.all(np.isfinite(weights)) or np.any(weights < 0):
        raise FeatureError("sample_weight must contain finite, non-negative values")
    return weights
