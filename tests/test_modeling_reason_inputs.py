from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from marvis.feature.contracts import WOEResult
from marvis.feature.preprocessing import apply_preprocessing_steps
from marvis.packs.modeling.contracts import ModelArtifact
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.reason_inputs import prepare_reason_inputs


def _artifact(features, steps=()):
    return ModelArtifact(
        id="model", experiment_id="experiment", algorithm="lgb", model_path="model.txt",
        pmml_path=None, feature_list=tuple(features), params={"preprocessing_steps": list(steps)},
        woe_maps=None, created_at="", score_direction="higher_is_riskier",
    )


def test_reason_input_replays_once_and_preserves_explicit_lineage_and_row_order():
    frame = pd.DataFrame({"x": [1.0, -999.0, 3.0], "segment": ["a_b", None, "unknown"]}, index=[7, 7, 2])
    steps = [
        {"kind": "sentinel", "columns": ["x"], "params": {"x": [-999.0]}},
        {"kind": "missing_indicator", "columns": ["x"], "params": {"x": "x_absent"}},
        {"kind": "impute", "columns": ["x"], "params": {"x": 2.0}},
        {"kind": "normalize", "columns": ["x"], "params": {"x": {"mean": 2.0, "std": 2.0}}},
        {"kind": "onehot", "columns": ["segment"], "params": {"segment": ["a_b", "c"]}},
    ]
    artifact = _artifact(["segment_c", "x", "segment_a_b", "x_absent"], steps)
    matrix, lineage, states = prepare_reason_inputs(frame, artifact, None, replay_preprocessing=True)
    pd.testing.assert_frame_equal(matrix, apply_preprocessing_steps(frame, steps).loc[:, list(artifact.feature_list)])
    assert list(matrix.index) == [7, 7, 2]
    assert list(matrix["x"]) == [-0.5, 0.0, 0.5]
    assert lineage == {"segment_c": "segment", "x": "x", "segment_a_b": "segment", "x_absent": "x"}
    assert states["x"] == ["observed", "imputed", "observed"]
    assert states["segment_c"] == ["observed", "missing_category", "unknown_category"]
    assert frame.iloc[1]["x"] == -999.0


def test_report_preprocessed_values_are_not_transformed_again_or_missingness_invented():
    frame = pd.DataFrame({"x": [0.25, 0.5]})
    artifact = _artifact(["x"], [{"kind": "normalize", "columns": ["x"], "params": {"x": {"mean": 10.0, "std": 2.0}}}])
    matrix, _, states = prepare_reason_inputs(frame, artifact, None, replay_preprocessing=False)
    pd.testing.assert_frame_equal(matrix, frame)
    assert states["x"] == ["preprocessed_unknown", "preprocessed_unknown"]


def test_scorecard_reason_matrix_uses_exact_frozen_woe_and_missing_bin():
    frame = pd.DataFrame({"x": [-1.0, np.nan, 4.0]}, index=[9, 9, 1])
    artifact = replace(_artifact(["x"]), algorithm="scorecard", points_direction="higher_is_better")
    model = {"woe_maps": {"x": WOEResult(feature="x", edges=(-np.inf, 0.0, np.inf), woe_by_bin=(-0.3, 0.7), na_woe=0.25)}}
    matrix, lineage, states = prepare_reason_inputs(frame, artifact, model, replay_preprocessing=False)
    assert list(matrix["x"]) == [-0.3, 0.25, 0.7]
    assert lineage == {"x": "x"}
    assert states["x"] == ["observed", "missing_bin", "observed"]


def test_missing_input_and_duplicate_columns_are_rejected():
    with pytest.raises(ModelingError, match="reason_input_columns_missing"):
        prepare_reason_inputs(pd.DataFrame({"x": [1]}), _artifact(["other"]), None, replay_preprocessing=True)
    with pytest.raises(ModelingError, match="reason_input_columns_duplicated"):
        prepare_reason_inputs(pd.DataFrame([[1, 2]], columns=["x", "x"]), _artifact(["x"]), None, replay_preprocessing=True)


def test_unseen_category_is_distinct_from_missing_even_when_both_use_default_woe():
    entry = {"categories": [{"category": "known", "count": 20, "bad_count": 10,
                              "good_count": 10, "bad_rate": 0.5, "woe": 0.2, "iv_contribution": 0.0}],
             "rare_categories": [], "min_count": 1, "smoothing": 0.5,
             "default_woe": 0.7, "na_woe": None, "total_iv": 0.0}
    steps = [{"kind": "categorical_woe", "columns": ["category"], "params": {"category": entry}}]
    artifact = _artifact(["category_woe"], steps)
    frame = pd.DataFrame({"category": ["known", None, "never_seen"]})
    matrix, lineage, states = prepare_reason_inputs(frame, artifact, None, replay_preprocessing=True)
    assert list(matrix["category_woe"]) == [0.2, 0.7, 0.7]
    assert lineage == {"category_woe": "category"}
    assert states["category_woe"] == ["observed", "default_woe", "unknown_category"]
