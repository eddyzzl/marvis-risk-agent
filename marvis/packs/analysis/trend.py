"""稳定性趋势内核 (score_stability_trend + feature_csi_trend).

复用 modeling monitor_run 的同一 PSI/CSI 内核与训练期 baseline 快照 (score_edges /
score_distribution.train.bin_proportions / feature_distributions[f].quantile_edges)，
把"某月一张打分表 vs baseline"的 PSI/CSI 沿时间轴排成趋势，逐月给 green/amber/red。

阈值默认沿用 modeling 的 MONITOR_RUN_THRESHOLDS（score_psi / feature_csi_max：
<0.10 green, 0.10-0.25 amber, >=0.25 red）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from marvis.feature.metrics import PSI_VERSION, compute_psi, psi_distribution
from marvis.packs.analysis.errors import AnalysisError
from marvis.packs.modeling.monitor_tools import (
    MONITOR_RUN_THRESHOLDS,
    _baseline_psi_version,
    _missing_rates,
    _versioned_distribution,
)
from marvis.validation.binning import bin_distribution

#: green/amber 边界与 amber/red 边界（沿用 monitor_run score_psi 档位）。
_PSI_WARN = float(MONITOR_RUN_THRESHOLDS["score_psi"]["warn"])
_PSI_FAIL = float(MONITOR_RUN_THRESHOLDS["score_psi"]["fail"])


@dataclass(frozen=True)
class TrendPoint:
    month: str
    metric: float | None
    level: str  # green | amber | red | n/a
    sample_count: int
    psi_version: str | None = None
    missing_rate_expected: float | None = None
    missing_rate_actual: float | None = None
    missing_rate_delta: float | None = None


@dataclass(frozen=True)
class FeatureTrendPoint:
    feature: str
    month: str
    csi: float | None
    sample_count: int
    psi_version: str | None = None
    missing_rate_expected: float | None = None
    missing_rate_actual: float | None = None
    missing_rate_delta: float | None = None


@dataclass(frozen=True)
class StabilityTrendResult:
    metric_name: str  # "psi" or "max_csi"
    trend: list[TrendPoint]
    per_feature_trend: list[FeatureTrendPoint]
    red_flags: list[dict] = field(default_factory=list)
    psi_version: str | None = None


def level_for(value: float | None, *, warn: float = _PSI_WARN, fail: float = _PSI_FAIL) -> str:
    if value is None:
        return "n/a"
    if value >= fail:
        return "red"
    if value >= warn:
        return "amber"
    return "green"


def score_stability_trend(
    baseline: dict,
    month_frames: list[tuple[str, pd.DataFrame]],
    *,
    score_col: str,
    warn: float = _PSI_WARN,
    fail: float = _PSI_FAIL,
) -> StabilityTrendResult:
    """逐月 score PSI 趋势（每月一张打分表 vs baseline train 分布）。

    ``month_frames`` 是 (month, frame) 列表，已按月排好；每个 frame 至少含 ``score_col``。
    v2 保留独立缺失箱；无版本的历史 baseline 沿用只看非缺失值的旧口径。
    """
    edges = np.asarray(baseline.get("score_edges") or [], dtype=float)
    with_missing = _baseline_psi_version(baseline) == PSI_VERSION
    train = (baseline.get("score_distribution") or {}).get("train") or {}
    train_dist = train.get("bin_proportions")
    if edges.size < 2 or not train_dist:
        raise AnalysisError("baseline 缺少 score_edges 或 train 分布，无法计算 score PSI 趋势。")
    expected = _versioned_distribution(train, edges.size - 1) if with_missing else np.asarray(train_dist, dtype=float)

    trend: list[TrendPoint] = []
    for month, frame in month_frames:
        if score_col not in frame.columns:
            raise AnalysisError(f"打分表缺少评分列 `{score_col}`（月 {month}）。")
        scores = pd.to_numeric(frame[score_col], errors="coerce").to_numpy(dtype=float)
        finite = scores[np.isfinite(scores)]
        extra = {"psi_version": PSI_VERSION, **_missing_rates(train, scores)} if with_missing else {}
        if scores.size == 0 or (not with_missing and finite.size == 0):
            trend.append(TrendPoint(month=month, metric=None, level="n/a", sample_count=0, **extra))
            continue
        actual = psi_distribution(scores, edges) if with_missing else bin_distribution(finite, edges)
        psi = float(compute_psi(expected, actual, missing_bin=with_missing))
        trend.append(TrendPoint(month=month, metric=psi, level=level_for(psi, warn=warn, fail=fail),
                                sample_count=int(finite.size), **extra))

    red_flags = _month_gap_flags([month for month, _ in month_frames])
    return StabilityTrendResult(metric_name="psi", trend=trend, per_feature_trend=[], red_flags=red_flags,
                                psi_version=PSI_VERSION if with_missing else None)


def feature_csi_trend(
    baseline: dict,
    month_frames: list[tuple[str, pd.DataFrame]],
    *,
    feature_cols: list[str] | None = None,
    warn: float = _PSI_WARN,
    fail: float = _PSI_FAIL,
    top_features: int = 10,
) -> StabilityTrendResult:
    """逐月 max feature CSI 趋势 + 前 top_features 特征逐月 CSI。

    v2 使用训练期实际分布及独立缺失箱；历史 baseline 保留原均匀期望。
    每月取所有特征 CSI 的最大值作为该月趋势点，缺失率对应该最差特征。
    """
    feature_baselines = baseline.get("feature_distributions") or {}
    if not feature_baselines:
        raise AnalysisError("baseline 缺少 feature_distributions，无法计算 CSI 趋势。")
    with_missing = _baseline_psi_version(baseline) == PSI_VERSION
    features = list(feature_cols) if feature_cols else list(feature_baselines.keys())

    trend: list[TrendPoint] = []
    per_feature: list[FeatureTrendPoint] = []
    for month, frame in month_frames:
        month_csis: dict[str, tuple[float, int, dict]] = {}
        for feature in features:
            feature_baseline = feature_baselines.get(feature)
            if not isinstance(feature_baseline, dict) or feature not in frame.columns:
                continue
            edges = np.asarray(feature_baseline.get("quantile_edges") or [], dtype=float)
            if edges.size < 2:
                continue
            values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
            finite = values[np.isfinite(values)]
            if values.size == 0 or (not with_missing and finite.size == 0):
                continue
            actual = psi_distribution(values, edges) if with_missing else bin_distribution(finite, edges)
            bin_count = edges.size - 1
            expected = (_versioned_distribution(feature_baseline, bin_count) if with_missing
                        else np.full(bin_count, 1.0 / bin_count, dtype=float))
            csi = float(compute_psi(expected, actual, missing_bin=with_missing))
            extra = {"psi_version": PSI_VERSION, **_missing_rates(feature_baseline, values)} if with_missing else {}
            month_csis[feature] = (csi, int(finite.size), extra)
        if not month_csis:
            trend.append(TrendPoint(month=month, metric=None, level="n/a", sample_count=0,
                                    psi_version=PSI_VERSION if with_missing else None))
            continue
        worst = max(month_csis.values(), key=lambda item: item[0])
        trend.append(
            TrendPoint(
                month=month,
                metric=worst[0],
                level=level_for(worst[0], warn=warn, fail=fail),
                sample_count=worst[1],
                **worst[2],
            )
        )
        # per-feature rows for the top_features most-drifted features this month
        ranked = sorted(month_csis.items(), key=lambda item: (-item[1][0], item[0]))[:top_features]
        for feature, (csi, count, extra) in ranked:
            per_feature.append(FeatureTrendPoint(feature=feature, month=month, csi=csi, sample_count=count, **extra))

    red_flags = _month_gap_flags([month for month, _ in month_frames])
    return StabilityTrendResult(
        metric_name="max_csi", trend=trend, per_feature_trend=per_feature, red_flags=red_flags,
        psi_version=PSI_VERSION if with_missing else None,
    )


def _month_gap_flags(months: list[str]) -> list[dict]:
    """趋势月份不连续 -> month_gap 红旗（月份需为 YYYY-MM）。"""
    parsed = []
    for month in months:
        text = str(month)
        if len(text) >= 7 and text[4] == "-" and text[:4].isdigit() and text[5:7].isdigit():
            parsed.append((int(text[:4]), int(text[5:7])))
        else:
            return []  # non YYYY-MM labels: skip gap detection rather than false-flag
    gaps: list[str] = []
    for prev, current in zip(parsed[:-1], parsed[1:], strict=False):
        prev_index = prev[0] * 12 + prev[1]
        current_index = current[0] * 12 + current[1]
        if current_index - prev_index != 1:
            gaps.append(f"{prev[0]:04d}-{prev[1]:02d} -> {current[0]:04d}-{current[1]:02d}")
    if gaps:
        return [
            {
                "kind": "month_gap",
                "gaps": gaps,
                "message": f"趋势月份不连续：{'; '.join(gaps)}。",
            }
        ]
    return []


__all__ = [
    "FeatureTrendPoint",
    "StabilityTrendResult",
    "TrendPoint",
    "feature_csi_trend",
    "level_for",
    "score_stability_trend",
]
