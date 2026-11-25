"""Governed adapter around the existing deterministic CSI trend kernel."""

import numpy as np
import pandas as pd

from marvis.feature.metrics import PSI_VERSION
from marvis.packs.analysis.trend import feature_csi_trend
from marvis.packs.modeling.diagnostic_binding import (
    authenticated_model_diagnostic,
    diagnostic_month_frames,
)


def reviewed_feature_csi(inputs, ctx, runtime, output_fn):
    with authenticated_model_diagnostic(
        runtime.settings, str(ctx.task_id), "feature_csi_trend", inputs,
    ) as (registry, bindings, _experiment, artifact, _directory):
        frames, members = diagnostic_month_frames(registry, inputs, bindings)
        features = inputs["feature_cols"]
        baseline = artifact.baseline_distributions
        result = feature_csi_trend(
            baseline, frames, feature_cols=features, top_features=len(features),
            warn=inputs["thresholds"]["warn"], fail=inputs["thresholds"]["fail"],
        )
        output = output_fn(result)
        by_key = {(row["month"], row["feature"]): row for row in output["per_feature_trend"]}
        rows = []
        for month, frame in frames:
            for feature in features:
                values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=float)
                finite_count = int(np.isfinite(values).sum())
                row = by_key.get((month, feature), {
                    "feature": feature, "month": month, "csi": None, "sample_count": finite_count,
                })
                row["total_sample_count"] = len(frame)
                row["sample_status"] = "empty_month" if not len(frame) else "all_missing" if not finite_count else "small_sample" if len(frame) < 30 else "available"
                row["unavailable_reason"] = (
                    "empty_month" if not len(frame) else
                    "legacy_baseline_excludes_all_missing" if not finite_count and result.psi_version != PSI_VERSION else
                    "missing_feature_distribution" if row["csi"] is None else None
                )
                rows.append(row)
        output["per_feature_trend"] = rows
        context = dict(inputs["diagnostic_binding"])
        context.update({
            "threshold_source": "reviewed_technical_thresholds", "thresholds": dict(inputs["thresholds"]),
            "requested_features": list(features), "feature_row_count": len(rows), "truncated": False,
            "members": members, "small_sample_threshold": 30,
            "baseline_distribution_mode": "actual_training_with_missing" if result.psi_version == PSI_VERSION else "legacy_uniform_nonmissing",
            "psi_version": result.psi_version or "legacy_nonmissing",
        })
        output["diagnostic_context"] = context
        return output
