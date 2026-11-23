"""Deterministic per-account explanations over the matrix actually scored.

The caller owns loading, preprocessing, row identity, and publication. This
module does not read artifacts, replay transformations, or generate prose.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import re

import numpy as np
import pandas as pd
from scipy.special import expit

from marvis.data.reason_dictionary import validate_reason_dictionary

SCHEMA_VERSION = "modeling.reason_codes.v1"
_SUPPORTED = frozenset({"scorecard", "lgb", "xgb", "catboost"})
_PD_ATOL, _PD_RTOL = 1e-7, 1e-6


class ReasonCodeError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _vector(values, size: int, code: str) -> np.ndarray:
    try:
        array = np.asarray(values)
    except (TypeError, ValueError, OverflowError):
        raise ReasonCodeError(code) from None
    if array.shape != (size,) or array.dtype.kind not in "iuf":
        raise ReasonCodeError(code)
    array = np.asarray(array, dtype=np.float64)
    if not np.isfinite(array).all():
        raise ReasonCodeError(code)
    return array


def _positive_class(model) -> bool:
    classes = getattr(model, "classes_", None)
    if classes is None:
        return False
    values = np.asarray(classes)
    return values.shape == (2,) and values.dtype.kind in "iuf" and values.tolist() == [0, 1]


def _feature_names(model, feature_order):
    names = getattr(model, "feature_names_in_", None)
    if names is None:
        names = getattr(model, "feature_names", None)
    if names is not None and list(names) != feature_order:
        raise ReasonCodeError("reason_model_feature_order_mismatch")


def _scorecard(model, frame, pd_values, points):
    if not isinstance(model, dict) or "model" not in model:
        raise ReasonCodeError("reason_scorecard_payload_invalid")
    estimator = model["model"]
    if not _positive_class(estimator):
        return None, "positive_class_unavailable"
    _feature_names(estimator, list(frame.columns))
    coefficients = np.asarray(getattr(estimator, "coef_", None))
    intercept = np.asarray(getattr(estimator, "intercept_", None))
    if coefficients.shape != (1, frame.shape[1]) or intercept.shape != (1,):
        raise ReasonCodeError("reason_scorecard_coefficients_invalid")
    try:
        matrix = frame.to_numpy(dtype=float)
        coefficients = coefficients.astype(float)
        intercept = float(intercept[0])
        params = model["params"]
        factor, offset = float(params["factor"]), float(params["offset"])
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ReasonCodeError("reason_scorecard_payload_invalid") from None
    if (
        not np.isfinite(matrix).all()
        or not np.isfinite(coefficients).all()
        or not np.isfinite([intercept, factor, offset]).all()
        or factor <= 0
        or isinstance(params["factor"], (bool, np.bool_))
        or isinstance(params["offset"], (bool, np.bool_))
    ):
        raise ReasonCodeError("reason_scorecard_payload_invalid")
    if points is None:
        raise ReasonCodeError("reason_scorecard_points_required")
    margin = intercept + matrix @ coefficients[0]
    calculated_points = offset - factor * margin
    _assert_close(calculated_points, points, atol=1e-9, rtol=1e-10,
                  code="reason_points_mismatch")
    _assert_close(expit(margin), pd_values, atol=_PD_ATOL, rtol=_PD_RTOL,
                  code="reason_raw_pd_mismatch")
    return {
        "contributions": -factor * matrix * coefficients[0],
        "reference": np.full(len(frame), offset - factor * intercept),
        "output": points,
        "pd_residual": expit(margin) - pd_values,
        "adverse_sign": -1.0,
        "method": "scorecard_woe_zero",
        "output_space": "scorecard_points",
        "atol": 1e-9, "rtol": 1e-10,
        "versions": {}, "tree_limit": None,
    }, None


def _assert_close(actual, expected, *, atol, rtol, code):
    if not np.allclose(actual, expected, atol=atol, rtol=rtol):
        raise ReasonCodeError(code)


def _normalize_binary_shap(values, expected_value, *, rows, columns):
    """Normalize documented scalar, legacy list, and last-axis binary outputs."""
    expected = np.asarray(expected_value)
    if isinstance(values, list):
        if len(values) != 2 or expected.shape != (2,):
            raise ReasonCodeError("reason_shap_shape_invalid")
        values, expected = values[1], expected[1]
    else:
        values = np.asarray(values)
        if values.shape == (rows, columns, 2):
            if expected.shape != (2,):
                raise ReasonCodeError("reason_shap_shape_invalid")
            values, expected = values[:, :, 1], expected[1]
    array = np.asarray(values)
    expected = np.asarray(expected)
    if array.shape != (rows, columns) or array.dtype.kind not in "iuf":
        raise ReasonCodeError("reason_shap_shape_invalid")
    if expected.size != 1 or expected.dtype.kind not in "iuf":
        raise ReasonCodeError("reason_shap_shape_invalid")
    array = array.astype(np.float64)
    reference = float(expected.reshape(-1)[0])
    if not np.isfinite(array).all() or not np.isfinite(reference):
        raise ReasonCodeError("reason_shap_nonfinite")
    return array, np.full(rows, reference)


def _tree_inputs(algorithm, model, frame):
    """Return the exact tree range and raw margin used by the existing scorer."""
    tree_limit = None
    versions = {}
    if algorithm == "xgb":
        import xgboost as xgb

        versions["xgboost"] = xgb.__version__
        wrapped = hasattr(model, "predict_proba")
        if wrapped and not _positive_class(model):
            return None
        booster = model.get_booster() if wrapped else model
        config = json.loads(booster.save_config())
        if config["learner"]["objective"]["name"] != "binary:logistic":
            return None
        _feature_names(booster, list(frame.columns))
        if wrapped:
            margin = model.predict(frame, output_margin=True) if len(frame) else np.empty(0)
            # sklearn predict_proba defaults to best_iteration; native Booster
            # predict (used for historical artifacts) defaults to all trees.
            best = getattr(model, "best_iteration", None)
            if best is not None:
                tree_limit = int(best) + 1
                booster = booster[:tree_limit]
        else:
            margin = booster.predict(xgb.DMatrix(frame), output_margin=True) if len(frame) else np.empty(0)
        # SHAP otherwise infers best_iteration even for a native Booster whose
        # scorer uses every tree. Use all trees in the exact (possibly sliced)
        # model selected above; do not inherit another implicit tree limit.
        tree_limit = tree_limit or int(booster.num_boosted_rounds())
        return booster, np.asarray(margin), -1, tree_limit, versions
    if algorithm == "lgb":
        import lightgbm as lgb

        versions["lightgbm"] = lgb.__version__
        wrapped = hasattr(model, "predict_proba")
        if wrapped and not _positive_class(model):
            return None
        booster = model.booster_ if wrapped else model
        objective = str(booster.dump_model().get("objective", ""))
        # Non-unit sigmoid uses a different inverse link; do not pretend the
        # native margin is the bad-event log odds in that case.
        if objective not in {"binary sigmoid:1", "binary"}:
            return None
        if list(booster.feature_name()) != list(frame.columns):
            raise ReasonCodeError("reason_model_feature_order_mismatch")
        margin = model.predict(frame, raw_score=True) if len(frame) else np.empty(0)
        best = int(getattr(booster, "best_iteration", 0) or 0)
        tree_limit = best if best > 0 else None
        return booster, np.asarray(margin), tree_limit, tree_limit, versions
    import catboost

    versions["catboost"] = catboost.__version__
    if not _positive_class(model):
        return None
    if model.get_all_params().get("loss_function") not in {"Logloss", "CrossEntropy"}:
        return None
    names = getattr(model, "feature_names_", None)
    if names and list(names) != list(frame.columns):
        raise ReasonCodeError("reason_model_feature_order_mismatch")
    margin = model.predict(frame, prediction_type="RawFormulaVal", thread_count=1) if len(frame) else np.empty(0)
    return model, np.asarray(margin), None, int(model.tree_count_), versions


def _tree(algorithm, model, frame, pd_values):
    try:
        import shap
    except ImportError:
        return None, "shap_unavailable"
    try:
        prepared = _tree_inputs(algorithm, model, frame)
        if prepared is None:
            return None, "positive_class_or_link_unavailable"
        tree_model, margin, shap_limit, tree_limit, versions = prepared
        margin = _vector(margin, len(frame), "reason_tree_margin_invalid")
        explainer = shap.TreeExplainer(
            tree_model, model_output="raw", feature_perturbation="tree_path_dependent",
        )
        if len(frame):
            values = explainer.shap_values(
                frame, tree_limit=shap_limit, approximate=False, check_additivity=True,
            )
            contributions, reference = _normalize_binary_shap(
                values, explainer.expected_value, rows=len(frame), columns=frame.shape[1],
            )
        else:
            contributions = np.empty((0, frame.shape[1]))
            reference = np.empty(0)
        _assert_close(expit(margin), pd_values, atol=_PD_ATOL, rtol=_PD_RTOL,
                      code="reason_raw_pd_mismatch")
    except ReasonCodeError:
        raise
    except Exception:
        raise ReasonCodeError("reason_tree_explanation_failed") from None
    return {
        "contributions": contributions, "reference": reference, "output": margin,
        "pd_residual": expit(margin) - pd_values,
        "adverse_sign": 1.0, "method": "tree_shap", "output_space": "raw_margin",
        "atol": 1e-5, "rtol": 1e-6,
        "versions": {"shap": shap.__version__, **versions}, "tree_limit": tree_limit,
    }, None


def _lineage_and_missing(features, size, feature_lineage, missing_states):
    if feature_lineage is not None and (
        not isinstance(feature_lineage, Mapping)
        or set(feature_lineage) - set(features)
        or any(not isinstance(v, str) or not v for v in feature_lineage.values())
    ):
        raise ReasonCodeError("reason_feature_lineage_invalid")
    lineage = {feature: (feature_lineage or {}).get(feature, feature) for feature in features}
    groups: dict[str, list[int]] = {}
    for index, feature in enumerate(features):
        groups.setdefault(lineage[feature], []).append(index)
    missing = {}
    if missing_states is not None:
        if not isinstance(missing_states, Mapping) or set(missing_states) - (set(features) | set(groups)):
            raise ReasonCodeError("reason_missing_states_invalid")
        for feature, states in missing_states.items():
            if not isinstance(states, (Sequence, np.ndarray, pd.Series)) or isinstance(states, str) or len(states) != size:
                raise ReasonCodeError("reason_missing_states_invalid")
            if any(not isinstance(s, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", s) for s in states):
                raise ReasonCodeError("reason_missing_states_invalid")
            missing[feature] = tuple(states)
    return lineage, groups, missing


def _reason_entry(source, indices, features, row, contribution, adverse, dictionary, missing, lineage):
    states = set()
    for key in [source, *(features[index] for index in indices)]:
        if key in missing:
            states.add(missing[key][row])
    states.discard("observed")
    missing_state = "+".join(sorted(states)) if states else "observed"
    entry = dictionary.get(source, {})
    meaning = entry.get("meaning", "")
    is_missing = bool(states & {"missing", "missing_category", "imputed", "missing_bin", "default_woe"})
    # A fitted fallback value does not establish the customer's real value.
    # Value-specific text (e.g. "income is low") is valid only for observed
    # inputs, never for imputation, unknown categories, or unknown provenance.
    text = entry.get("reason_text_missing", "") if is_missing else (
        entry.get("reason_text_adverse", "") if not states else ""
    )
    if not text and meaning:
        text = f"{meaning}使模型风险高于参考水平"
    code = entry.get("reason_code") or "model_feature_" + hashlib.sha256(source.encode()).hexdigest()[:16]
    return {
        "feature": features[indices[0]], "source_feature": source,
        "model_features": [features[index] for index in indices],
        "reason_code": code, "reason_text": text or None,
        "contribution": float(contribution), "adverse_contribution": float(adverse),
        "missing_state": missing_state,
        "status": "available" if text else "dictionary_missing",
        "lineage_status": (
            "available" if lineage is None or all(features[i] in lineage for i in indices)
            else "lineage_unavailable"
        ),
    }


def compute_reason_codes(
    *, artifact, model, feature_frame: pd.DataFrame, raw_pd, points=None, top_n: int,
    dictionary: Mapping[str, Mapping[str, str]] | None = None,
    feature_lineage: Mapping[str, str] | None = None,
    missing_states: Mapping[str, Sequence[str]] | None = None,
    provenance: Mapping[str, str] | None = None,
) -> dict:
    """Explain prepared WOE (scorecard) or final tree inputs, without replay.

    Numerical or identity mismatches raise a bounded error. Supported scores
    whose explanation is unavailable retain an explicit unavailable result.
    Only Top N rows and additive residuals leave this kernel, not the matrix.
    """
    if type(top_n) is not int or top_n < 1:
        raise ReasonCodeError("reason_top_n_invalid")
    features = list(artifact.feature_list)
    if (
        not isinstance(feature_frame, pd.DataFrame) or not features
        or any(not isinstance(f, str) or not f for f in features)
        or len(set(features)) != len(features) or list(feature_frame.columns) != features
    ):
        raise ReasonCodeError("reason_feature_order_mismatch")
    size = len(feature_frame)
    pd_values = _vector(raw_pd, size, "reason_raw_pd_invalid")
    if np.any((pd_values < 0) | (pd_values > 1)):
        raise ReasonCodeError("reason_raw_pd_invalid")
    point_values = None if points is None else _vector(points, size, "reason_points_invalid")
    dictionary = validate_reason_dictionary(dictionary)
    _, groups, missing = _lineage_and_missing(features, size, feature_lineage, missing_states)
    if provenance is not None and (
        not isinstance(provenance, Mapping)
        or any(not isinstance(k, str) or not isinstance(v, str) for k, v in provenance.items())
    ):
        raise ReasonCodeError("reason_provenance_invalid")
    payload = {
        "schema_version": SCHEMA_VERSION, "status": "unavailable", "unavailable_reason": None,
        "method": None, "output_space": None, "top_n": top_n, "tree_limit": None,
        "positive_class": 1, "score_direction": artifact.score_direction,
        "feature_order": features, "source_feature_order": list(groups),
        "provenance": dict(provenance or {}),
        "library_versions": {"numpy": np.__version__, "pandas": pd.__version__},
        "validation": {"max_abs_residual": None, "max_pd_residual": None, "atol": None, "rtol": None},
        "rows": [],
    }
    result = None
    if artifact.algorithm not in _SUPPORTED:
        reason = "unsupported_model"
    elif artifact.score_direction != "higher_is_riskier" or (
        artifact.algorithm == "scorecard" and artifact.points_direction != "higher_is_better"
    ):
        reason = "score_direction_unavailable"
    elif artifact.algorithm == "scorecard":
        result, reason = _scorecard(model, feature_frame, pd_values, point_values)
    else:
        result, reason = _tree(artifact.algorithm, model, feature_frame, pd_values)
    if result is None:
        payload["unavailable_reason"] = reason
        payload["positive_class"] = None
        payload["rows"] = [
            {"row_position": i, "status": "unavailable", "raw_pd": float(pd_values[i]),
             "points": None if point_values is None else float(point_values[i]),
             "model_output": None, "reference_value": None, "total_contribution": None,
             "other_contribution_sum": None, "residual": None, "reasons": []}
            for i in range(size)
        ]
        return payload
    contributions = result["contributions"]
    output, reference = result["output"], result["reference"]
    totals = contributions.sum(axis=1)
    residual = reference + totals - output
    _assert_close(reference + totals, output, atol=result["atol"], rtol=result["rtol"],
                  code="reason_additivity_failed")
    payload.update(status="available", method=result["method"], output_space=result["output_space"],
                   tree_limit=result["tree_limit"])
    payload["library_versions"].update(result["versions"])
    payload["validation"] = {
        "max_abs_residual": float(np.max(np.abs(residual))) if size else 0.0,
        "max_pd_residual": float(np.max(np.abs(result["pd_residual"]))) if size else 0.0,
        "atol": result["atol"], "rtol": result["rtol"], "pd_atol": _PD_ATOL, "pd_rtol": _PD_RTOL,
    }
    grouped = np.column_stack([contributions[:, indices].sum(axis=1) for indices in groups.values()])
    for row in range(size):
        adverse = result["adverse_sign"] * grouped[row]
        ranking = sorted((i for i, value in enumerate(adverse) if value > 0), key=lambda i: (-adverse[i], i))[:top_n]
        entries = []
        for rank, index in enumerate(ranking, 1):
            source = payload["source_feature_order"][index]
            entry = _reason_entry(source, groups[source], features, row, grouped[row, index], adverse[index],
                                  dictionary, missing, feature_lineage)
            entries.append({"rank": rank, **entry})
        payload["rows"].append({
            "row_position": row,
            "status": "dictionary_missing" if any(e["status"] == "dictionary_missing" for e in entries) else "available",
            "raw_pd": float(pd_values[row]), "points": None if point_values is None else float(point_values[row]),
            "model_output": float(output[row]), "reference_value": float(reference[row]),
            "total_contribution": float(totals[row]),
            "other_contribution_sum": float(totals[row] - sum(e["contribution"] for e in entries)),
            "residual": float(residual[row]), "reasons": entries,
        })
    # A final guard also covers overflow in grouped arithmetic or residuals.
    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError, OverflowError):
        raise ReasonCodeError("reason_payload_nonfinite") from None
    return payload


def flatten_reason_code_rows(payload: Mapping, prefix: str = "reason") -> list[dict]:
    """Produce scalar export columns; never copy source inputs or customer IDs."""
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", prefix):
        raise ReasonCodeError("reason_column_prefix_invalid")
    rows = []
    for row in payload["rows"]:
        flat = {
            f"{prefix}_status": row["status"], f"{prefix}_method": payload["method"],
            f"{prefix}_reference": row["reference_value"],
            f"{prefix}_other_contribution_sum": row["other_contribution_sum"],
            f"{prefix}_residual": row["residual"],
        }
        by_rank = {entry["rank"]: entry for entry in row["reasons"]}
        for rank in range(1, payload["top_n"] + 1):
            entry = by_rank.get(rank, {})
            for name, key in (("code", "reason_code"), ("text", "reason_text"), ("feature", "source_feature"),
                              ("contribution", "contribution"), ("adverse_contribution", "adverse_contribution"),
                              ("missing_state", "missing_state"), ("status", "status")):
                flat[f"{prefix}_{rank}_{name}"] = entry.get(key)
        rows.append(flat)
    return rows


__all__ = ["SCHEMA_VERSION", "ReasonCodeError", "compute_reason_codes", "flatten_reason_code_rows"]
