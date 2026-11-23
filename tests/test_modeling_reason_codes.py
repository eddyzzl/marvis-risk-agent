"""Real model explanations plus independent numerical and identity checks."""

from dataclasses import replace
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from marvis.data.reason_dictionary import parse_reason_dictionary
from marvis.packs.modeling.contracts import ModelArtifact
from marvis.packs.modeling.reason_codes import (
    ReasonCodeError,
    _normalize_binary_shap,
    compute_reason_codes,
    flatten_reason_code_rows,
)


def _artifact(algorithm, columns):
    return ModelArtifact(
        id="synthetic-model", experiment_id="synthetic-experiment", algorithm=algorithm,
        model_path="unused", pmml_path=None, feature_list=tuple(columns), params={},
        woe_maps=None, created_at="2026-11-23", score_direction="higher_is_riskier",
        points_direction="higher_is_better" if algorithm == "scorecard" else None,
    )


def _dictionary(columns):
    return parse_reason_dictionary(pd.DataFrame({
        "feature": columns, "importance": np.ones(len(columns)),
        "meaning": [f"业务含义_{name}" for name in columns],
        "reason_code": [f"REASON_{i}" for i in range(len(columns))],
    }))


def _worked_scorecard(frame=None):
    frame = frame if frame is not None else pd.DataFrame({
        "a": [2.0, -1.0, 0.0], "b": [-1.0, 1.0, 0.0], "c": [1.0, 0.0, 0.0],
    }, index=[7, 7, 2])
    coefficients = np.array([0.2, -0.4, 0.1])
    estimator = SimpleNamespace(
        coef_=coefficients[None, :], intercept_=np.array([0.1]), classes_=np.array([0, 1]),
        feature_names_in_=np.array(frame.columns),
    )
    margin = 0.1 + frame.to_numpy() @ coefficients
    return {
        "artifact": _artifact("scorecard", frame.columns),
        "model": {"model": estimator, "params": {"factor": 50.0, "offset": 600.0}},
        "feature_frame": frame, "raw_pd": expit(margin), "points": 600.0 - 50.0 * margin,
        "top_n": 2, "dictionary": _dictionary(list(frame.columns)),
    }


def test_scorecard_worked_example_ranks_adverse_points_and_reconstructs_total():
    inputs = _worked_scorecard()
    original = inputs["feature_frame"].copy(deep=True)
    payload = compute_reason_codes(**inputs)
    assert payload["schema_version"] == "modeling.reason_codes.v1"
    assert payload["method"] == "scorecard_woe_zero"
    first = payload["rows"][0]
    assert first["reference_value"] == 595.0
    assert first["model_output"] == pytest.approx(550.0)
    assert [r["source_feature"] for r in first["reasons"]] == ["a", "b"]
    assert [r["adverse_contribution"] for r in first["reasons"]] == [20.0, 20.0]
    assert first["other_contribution_sum"] == pytest.approx(-5.0)
    assert payload["rows"][1]["reasons"] == []
    assert payload["rows"][2]["reasons"] == []
    assert [row["row_position"] for row in payload["rows"]] == [0, 1, 2]
    for row in payload["rows"]:
        assert row["reference_value"] + row["other_contribution_sum"] + sum(
            r["contribution"] for r in row["reasons"]
        ) == pytest.approx(row["model_output"])
    json.dumps(payload, allow_nan=False)
    pd.testing.assert_frame_equal(inputs["feature_frame"], original)


def test_trained_scorecard_explanations_match_real_logistic_probabilities_and_points():
    rng = np.random.default_rng(42)
    frame = pd.DataFrame(rng.normal(size=(160, 3)), columns=["woe_a", "woe_b", "woe_c"])
    target = (frame.woe_a - frame.woe_b + rng.normal(size=len(frame)) > 0).astype(int)
    estimator = LogisticRegression(random_state=42).fit(frame, target)
    points = 317.0 - 72.0 * estimator.decision_function(frame)
    payload = compute_reason_codes(
        artifact=_artifact("scorecard", frame.columns),
        model={"model": estimator, "params": {"factor": 72.0, "offset": 317.0}},
        feature_frame=frame, raw_pd=estimator.predict_proba(frame)[:, 1], points=points,
        top_n=3, dictionary=_dictionary(list(frame.columns)),
    )
    assert payload["status"] == "available"
    assert payload["validation"]["max_abs_residual"] < 1e-10
    assert payload["validation"]["max_pd_residual"] < 1e-12


@pytest.mark.parametrize("field,code", [("raw_pd", "reason_raw_pd_mismatch"), ("points", "reason_points_mismatch")])
def test_scores_from_another_model_or_calibration_cannot_be_explained(field, code):
    inputs = _worked_scorecard()
    inputs[field] = inputs[field] + (0.02 if field == "raw_pd" else 1.0)
    with pytest.raises(ReasonCodeError, match=code):
        compute_reason_codes(**inputs)


def test_lineage_groups_contributions_before_ranking_without_parsing_feature_names():
    inputs = _worked_scorecard()
    inputs.update(feature_lineage={"a": "shared", "b": "shared", "c": "remaining"},
                  dictionary=_dictionary(["shared", "remaining"]), top_n=1)
    payload = compute_reason_codes(**inputs)
    reason = payload["rows"][0]["reasons"][0]
    assert reason["source_feature"] == "shared"
    assert reason["model_features"] == ["a", "b"]
    assert reason["adverse_contribution"] == 40.0
    assert payload["rows"][0]["other_contribution_sum"] == -5.0


@pytest.mark.parametrize("missing_state", ["imputed", "missing_category", "missing_bin", "default_woe"])
def test_missing_and_unknown_states_use_only_the_matching_dictionary_copy(missing_state):
    inputs = _worked_scorecard()
    inputs["dictionary"]["a"]["reason_text_missing"] = "字典中的缺失原因"
    inputs["dictionary"]["b"]["reason_text_missing"] = "不得把未知类别当成缺失"
    inputs["missing_states"] = {
        "a": np.array([missing_state, "observed", "observed"]),
        "b": ["unknown_category", "observed", "observed"],
    }
    reasons = compute_reason_codes(**inputs)["rows"][0]["reasons"]
    assert reasons[0]["reason_text"] == "字典中的缺失原因"
    assert reasons[0]["missing_state"] == missing_state
    assert reasons[1]["reason_text"] == "业务含义_b使模型风险高于参考水平"
    assert reasons[1]["missing_state"] == "unknown_category"


def test_missing_dictionary_keeps_measured_evidence_without_inventing_text():
    inputs = _worked_scorecard()
    inputs["dictionary"] = None
    row = compute_reason_codes(**inputs)["rows"][0]
    assert row["status"] == "dictionary_missing"
    assert all(r["reason_text"] is None for r in row["reasons"])
    assert all(r["status"] == "dictionary_missing" for r in row["reasons"])
    assert row["reasons"][0]["adverse_contribution"] == 20.0


@pytest.mark.parametrize("state", ["imputed", "missing_bin", "default_woe", "unknown_category", "preprocessed_unknown"])
def test_unobserved_value_cannot_inherit_a_value_specific_adverse_reason(state):
    inputs = _worked_scorecard()
    inputs["dictionary"]["a"].update(meaning="收入", reason_text_adverse="收入偏低")
    inputs["missing_states"] = {"a": [state, "observed", "observed"]}
    reason = compute_reason_codes(**inputs)["rows"][0]["reasons"][0]
    assert reason["reason_text"] == "收入使模型风险高于参考水平"
    assert "偏低" not in reason["reason_text"]


def test_unobserved_value_without_safe_copy_is_dictionary_missing():
    inputs = _worked_scorecard()
    inputs["dictionary"]["a"].update(meaning="", reason_text_adverse="收入偏低")
    inputs["missing_states"] = {"a": ["imputed", "observed", "observed"]}
    reason = compute_reason_codes(**inputs)["rows"][0]["reasons"][0]
    assert reason["reason_text"] is None
    assert reason["status"] == "dictionary_missing"
    assert reason["adverse_contribution"] == 20.0


def test_dictionary_importance_cannot_change_measured_ranking():
    inputs = _worked_scorecard()
    before = compute_reason_codes(**inputs)
    inputs["dictionary"] = parse_reason_dictionary(pd.DataFrame({
        "feature": ["a", "b", "c"], "importance": [0, 1e12, -1e12],
        "meaning": ["业务含义_a", "业务含义_b", "业务含义_c"],
        "reason_code": ["REASON_0", "REASON_1", "REASON_2"],
    }))
    assert compute_reason_codes(**inputs) == before


def test_unknown_positive_class_is_unavailable_not_a_guessed_pd_direction():
    inputs = _worked_scorecard()
    inputs["model"]["model"].classes_ = np.array([1, 0])
    payload = compute_reason_codes(**inputs)
    assert payload["status"] == "unavailable"
    assert payload["unavailable_reason"] == "positive_class_unavailable"


@pytest.mark.parametrize("top_n", [0, -1, 1.5, True, "3"])
def test_top_n_is_an_explicit_positive_integer(top_n):
    inputs = _worked_scorecard()
    inputs["top_n"] = top_n
    with pytest.raises(ReasonCodeError, match="reason_top_n_invalid"):
        compute_reason_codes(**inputs)


def test_feature_order_missing_columns_and_nonfinite_scores_fail_closed():
    inputs = _worked_scorecard()
    with pytest.raises(ReasonCodeError, match="reason_feature_order_mismatch"):
        compute_reason_codes(**(inputs | {"feature_frame": inputs["feature_frame"][["b", "a", "c"]]}))
    with pytest.raises(ReasonCodeError, match="reason_feature_order_mismatch"):
        compute_reason_codes(**(inputs | {"feature_frame": inputs["feature_frame"][["a", "b"]]}))
    with pytest.raises(ReasonCodeError, match="reason_raw_pd_invalid"):
        compute_reason_codes(**(inputs | {"raw_pd": [np.nan, 0.5, 0.5]}))


@pytest.mark.parametrize("algorithm,direction,code", [
    ("lr", "higher_is_riskier", "unsupported_model"),
    ("scorecard", None, "score_direction_unavailable"),
    ("scorecard", "higher_is_better", "score_direction_unavailable"),
])
def test_unavailable_explanations_are_explicit_and_keep_row_alignment(algorithm, direction, code):
    inputs = _worked_scorecard()
    inputs["artifact"] = replace(inputs["artifact"], algorithm=algorithm, score_direction=direction)
    payload = compute_reason_codes(**inputs)
    assert payload["status"] == "unavailable" and payload["unavailable_reason"] == code
    assert len(payload["rows"]) == 3
    assert all(row["reasons"] == [] for row in payload["rows"])


def test_flattened_export_is_scalar_and_does_not_repeat_raw_inputs():
    payload = compute_reason_codes(**_worked_scorecard())
    rows = flatten_reason_code_rows(payload)
    assert rows[0]["reason_1_code"] == "REASON_0"
    assert rows[0]["reason_1_contribution"] == -20.0
    assert rows[1]["reason_1_code"] is None
    assert set(rows[0]) == set(rows[1])
    assert all(not isinstance(value, (dict, list, tuple)) for row in rows for value in row.values())
    assert not {"a", "b", "c", "raw_pd", "points"} & set(rows[0])


@pytest.fixture(scope="module", params=["lgb", "xgb", "catboost"])
def trained_tree(request):
    rng = np.random.default_rng(44)
    frame = pd.DataFrame(rng.normal(size=(220, 3)), columns=["income", "debt", "age"])
    target = (frame.income - frame.debt + 0.25 * rng.normal(size=len(frame)) > 0).astype(int)
    train, validation = frame.iloc[:150], frame.iloc[150:]
    train_y, validation_y = target.iloc[:150], target.iloc[150:]
    if request.param == "lgb":
        import lightgbm as lgb

        model = lgb.LGBMClassifier(n_estimators=24, max_depth=3, num_leaves=7,
                                  min_child_samples=5, n_jobs=1, random_state=44, verbosity=-1)
        model.fit(train, train_y, eval_set=[(validation, 1 - validation_y)],
                  callbacks=[lgb.early_stopping(3, verbose=False)])
        assert model.best_iteration_ < 24
    elif request.param == "xgb":
        import xgboost as xgb

        model = xgb.XGBClassifier(n_estimators=24, max_depth=3, n_jobs=1, random_state=44,
                                  objective="binary:logistic", early_stopping_rounds=3)
        model.fit(train, train_y, eval_set=[(validation, 1 - validation_y)], verbose=False)
        assert model.best_iteration + 1 < model.get_booster().num_boosted_rounds()
    else:
        from catboost import CatBoostClassifier

        model = CatBoostClassifier(iterations=24, depth=3, thread_count=1, random_seed=44,
                                   verbose=False, allow_writing_files=False)
        model.fit(train, train_y, eval_set=(validation, 1 - validation_y), early_stopping_rounds=3)
        assert model.tree_count_ < 24
    sample = frame.iloc[:12].copy()
    sample.index = [9] * len(sample)
    return request.param, model, sample


def _tree_kwargs(trained_tree):
    algorithm, model, sample = trained_tree
    return dict(artifact=_artifact(algorithm, sample.columns), model=model, feature_frame=sample,
                raw_pd=model.predict_proba(sample)[:, 1], top_n=2,
                dictionary=_dictionary(list(sample.columns)))


def test_real_tree_shap_matches_actual_prediction_and_early_stopping(trained_tree):
    inputs = _tree_kwargs(trained_tree)
    payload = compute_reason_codes(**inputs)
    assert payload["status"] == "available" and payload["method"] == "tree_shap"
    assert payload["output_space"] == "raw_margin"
    assert payload["library_versions"]["shap"]
    assert payload["validation"]["max_abs_residual"] < 1e-5
    assert payload["validation"]["max_pd_residual"] < 1e-7
    for index, row in enumerate(payload["rows"]):
        assert row["row_position"] == index
        assert expit(row["reference_value"] + row["total_contribution"]) == pytest.approx(inputs["raw_pd"][index], abs=1e-7)
        assert len(row["reasons"]) <= 2
        assert all(r["adverse_contribution"] > 0 for r in row["reasons"])
    json.dumps(payload, allow_nan=False)


def test_real_native_booster_uses_its_actual_scoring_range(trained_tree):
    algorithm, model, frame = trained_tree
    if algorithm == "catboost":
        return  # Its already-tested classifier is the native CatBoost object.
    inputs = _tree_kwargs(trained_tree)
    if algorithm == "xgb":
        import xgboost as xgb

        inputs["model"] = model.get_booster()
        inputs["raw_pd"] = inputs["model"].predict(xgb.DMatrix(frame))
        assert not np.allclose(inputs["raw_pd"], model.predict_proba(frame)[:, 1])
    else:
        inputs["model"] = model.booster_
        inputs["raw_pd"] = inputs["model"].predict(frame)
    assert compute_reason_codes(**inputs)["status"] == "available"


def test_real_tree_missing_values_share_native_scoring_semantics(trained_tree):
    inputs = _tree_kwargs(trained_tree)
    frame = inputs["feature_frame"].copy()
    frame.iloc[0, 0] = np.nan
    inputs.update(feature_frame=frame, raw_pd=inputs["model"].predict_proba(frame)[:, 1],
                  missing_states={"income": ["missing_bin", *(["observed"] * (len(frame) - 1))]})
    payload = compute_reason_codes(**inputs)
    assert payload["status"] == "available"
    assert payload["validation"]["max_pd_residual"] < 1e-7


def test_absent_shap_is_an_explicit_unavailable_state(trained_tree, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "shap", None)
    payload = compute_reason_codes(**_tree_kwargs(trained_tree))
    assert payload["status"] == "unavailable" and payload["unavailable_reason"] == "shap_unavailable"
    assert all(not row["reasons"] for row in payload["rows"])


def test_empty_scoring_batch_has_no_fabricated_reason_rows(trained_tree):
    inputs = _tree_kwargs(trained_tree)
    inputs.update(feature_frame=inputs["feature_frame"].iloc[:0], raw_pd=np.empty(0))
    payload = compute_reason_codes(**inputs)
    assert payload["status"] == "available" and payload["rows"] == []
    assert payload["validation"]["max_abs_residual"] == 0.0


def test_real_tree_refuses_calibrated_pd_as_raw_explanation_target(trained_tree):
    inputs = _tree_kwargs(trained_tree)
    inputs["raw_pd"] = np.clip(inputs["raw_pd"] + 0.05, 0.0, 1.0)
    with pytest.raises(ReasonCodeError, match="reason_raw_pd_mismatch"):
        compute_reason_codes(**inputs)


@pytest.mark.parametrize("kind", ["scalar", "legacy_list", "class_axis"])
def test_binary_shap_output_shapes_select_bad_class_explicitly(kind):
    positive = np.array([[0.2, -0.1], [0.0, 0.3]])
    if kind == "scalar":
        values, expected = positive, 0.4
    elif kind == "legacy_list":
        values, expected = [-positive, positive], [-0.4, 0.4]
    else:
        values, expected = np.stack([-positive, positive], axis=-1), [-0.4, 0.4]
    normalized, reference = _normalize_binary_shap(values, expected, rows=2, columns=2)
    np.testing.assert_array_equal(normalized, positive)
    np.testing.assert_array_equal(reference, [0.4, 0.4])


def test_ambiguous_multioutput_shape_is_not_silently_squeezed():
    with pytest.raises(ReasonCodeError, match="reason_shap_shape_invalid"):
        _normalize_binary_shap(np.zeros((2, 3, 3)), np.zeros(3), rows=2, columns=3)


def test_platform_additivity_check_rejects_invalid_explainer_result(trained_tree, monkeypatch):
    import shap

    class BrokenExplainer:
        expected_value = 10.0

        def __init__(self, *args, **kwargs):
            pass

        def shap_values(self, frame, **kwargs):
            assert kwargs["check_additivity"] is True
            return np.zeros(frame.shape)

    monkeypatch.setattr(shap, "TreeExplainer", BrokenExplainer)
    with pytest.raises(ReasonCodeError, match="reason_additivity_failed"):
        compute_reason_codes(**_tree_kwargs(trained_tree))
