"""Validation shared by frequency-weighted feature fitting."""

import numpy as np

from marvis.feature.errors import FeatureError


WOE_WEIGHTING_VERSION = "marvis.woe.frequency_weighted.v1"
WOE_WEIGHTING_NOTE = "分箱与 WOE 按样本权重计算"


def woe_weighting_metadata(sample_weight_col: str | None = None) -> dict:
    return {
        "version": WOE_WEIGHTING_VERSION,
        "count_unit": "sample_weight_sum",
        "smoothing": 0.5,
        "prebin_quantiles": "integer_frequency_linear_or_fractional_weighted_cdf",
        "note": WOE_WEIGHTING_NOTE,
        **({"sample_weight_col": sample_weight_col} if sample_weight_col else {}),
    }


def validated_sample_weight(sample_weight: np.ndarray | None, shape: tuple[int, ...]) -> np.ndarray | None:
    """Validate before filtering labels/values; unit weights use the legacy path.

    Individual zero weights have no influence. Negative, non-finite, misaligned
    and all-zero weights are errors, never silently dropped or replaced.
    """
    if sample_weight is None:
        return None
    try:
        weights = np.asarray(sample_weight, dtype=float)
    except (TypeError, ValueError) as exc:
        raise FeatureError("sample_weight must be a numeric one-dimensional array") from exc
    if weights.ndim != 1 or weights.shape != shape:
        raise FeatureError("sample_weight must have the same one-dimensional shape as values")
    if not np.all(np.isfinite(weights)) or np.any(weights < 0):
        raise FeatureError("sample_weight must contain finite, non-negative values")
    with np.errstate(over="ignore"):
        total = float(weights.sum())
    if not np.isfinite(total) or total <= 0:
        raise FeatureError("sample_weight must have a finite positive total")
    return None if np.all(weights == 1) else weights
