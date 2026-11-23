"""Prepare one scoring matrix and explicit explanation lineage without guessing names."""

from __future__ import annotations

import numpy as np
import pandas as pd

from marvis.feature.encode import woe_encode
from marvis.feature.preprocessing import apply_preprocessing_steps
from marvis.packs.modeling.errors import ModelingError


def prepare_reason_inputs(dataframe, artifact, model, *, replay_preprocessing):
    """Return the exact model frame, lineage and per-row missing treatment.

    Report data is already transformed. Its original missingness is unknown
    unless an explicit persisted indicator is available; it is never inferred
    from an imputed numeric value.
    """
    features = list(artifact.feature_list)
    if dataframe.columns.has_duplicates or len(set(features)) != len(features):
        raise ModelingError("reason_input_columns_duplicated")
    steps = list((artifact.params or {}).get("preprocessing_steps") or [])
    frame = dataframe
    lineage = {str(column): str(column) for column in frame.columns}
    states = {
        str(column): np.where(frame[column].isna(), "missing", "observed").astype(object)
        for column in frame.columns
    }
    if not replay_preprocessing:
        # Replay only the declarative lineage below, never the numeric transforms.
        changed = {str(c) for step in steps for c in step.get("columns", [])}
        for column in changed & set(states):
            states[column][:] = "preprocessed_unknown"
    for step in steps:
        kind = str(step.get("kind") or "")
        columns = [str(c) for c in step.get("columns") or []]
        params = step.get("params") or {}
        before = frame
        if replay_preprocessing:
            frame = apply_preprocessing_steps(frame, [step])
        for column in columns:
            source = lineage.get(column, column)
            state = states.get(column, np.full(len(frame), "preprocessed_unknown", dtype=object)).copy()
            missing = (
                before[column].isna().to_numpy()
                if replay_preprocessing and column in before.columns
                else np.zeros(len(frame), dtype=bool)
            )
            if kind == "sentinel" and replay_preprocessing and column in frame:
                state[frame[column].isna().to_numpy()] = "missing"
                states[column] = state
            elif kind == "impute":
                state[missing] = "imputed"
                states[column] = state
            elif kind == "missing_indicator":
                output = params.get(column)
                if output:
                    lineage[str(output)] = source
                    states[str(output)] = state.copy()
                    if not replay_preprocessing and str(output) in frame:
                        known_missing = frame[str(output)].eq(1).to_numpy()
                        state[known_missing] = "imputed"
                        states[column] = state
            elif kind == "onehot":
                categories = params.get(column) or []
                if replay_preprocessing and column in before:
                    unknown = before[column].notna() & ~before[column].isin(categories)
                    state[unknown.to_numpy()] = "unknown_category"
                    state[missing] = "missing_category"
                # These names come from this transform's persisted mapping.
                for category in categories:
                    output = f"{column}_{category}"
                    lineage[output] = source
                    states[output] = state.copy()
            elif kind in {"woe", "categorical_woe"}:
                entry = params.get(column) or {}
                output = f"{column}_woe"
                state[missing] = "missing_bin" if entry.get("na_woe") is not None else "default_woe"
                if kind == "categorical_woe" and replay_preprocessing and column in before:
                    known = {str(row["category"]) for row in entry.get("categories", [])}
                    known.update(str(value) for value in entry.get("rare_categories", []))
                    unknown = before[column].notna() & ~before[column].astype(str).isin(known)
                    # The same default WOE may cover missing and unseen values,
                    # but an unseen category must never get missing-value prose.
                    state[unknown.to_numpy()] = "unknown_category"
                lineage[output] = source
                states[output] = state
        if replay_preprocessing and kind in {"derive", "group_aggregate", "fitted_rank"}:
            for output in set(frame.columns) - set(before.columns):
                # Multi-source expressions have no single dictionary meaning.
                # Preserve the model feature instead of inventing a source.
                lineage.pop(str(output), None)
                states[str(output)] = np.full(len(frame), "lineage_unavailable", dtype=object)

    missing_columns = set(features) - set(frame.columns)
    if missing_columns:
        raise ModelingError("reason_input_columns_missing: " + ", ".join(sorted(missing_columns)))
    feature_frame = frame.loc[:, features].copy()
    if artifact.algorithm == "scorecard" and isinstance(model, dict):
        for feature in features:
            woe = model["woe_maps"][feature]
            values = pd.to_numeric(frame[feature], errors="raise").to_numpy(dtype=float)
            unassigned = ~np.isfinite(values)
            current = states.get(feature, np.full(len(frame), "observed", dtype=object)).copy()
            current[unassigned] = "missing_bin" if woe.na_woe is not None else "default_woe"
            states[feature] = current
            feature_frame[feature] = woe_encode(frame, feature, woe).to_numpy(dtype=float)
    return (
        feature_frame,
        {feature: lineage[feature] for feature in features if feature in lineage},
        {feature: list(states.get(feature, np.full(len(frame), "lineage_unavailable", dtype=object))) for feature in features},
    )
