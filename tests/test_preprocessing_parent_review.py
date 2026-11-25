"""A new review must not reclassify earlier fitting as evaluation-safe."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name

import pytest

from marvis.feature.errors import FeatureError
from marvis.feature.preprocessing import sidecar_path, write_preprocessing_chain
from marvis.feature.preprocessing_contracts import PreprocessingRequest
from marvis.feature.preprocessing_review import prepare_preprocessing
from marvis.plugins.manifest import ToolRef
from tests.test_reviewed_preprocessing import TRANSFORMS, request_for, scenario  # noqa: F401


@pytest.mark.parametrize("parent", ["full", "unverified", "repartitioned"])
def test_prior_fit_cannot_be_relabelled_by_current_training_request(scenario, parent):
    runner, registry, settings, frame, register = scenario
    if parent == "repartitioned":
        frame.loc[:3, "split"] = "development_a"
        frame.loc[4:7, "split"] = "development_b"
    dataset = register(frame, "parent")
    if parent == "unverified":
        write_preprocessing_chain(sidecar_path(registry.resolve_path(dataset.id)), [
            {"kind": "normalize", "columns": ["x"], "params": {"x": {"method": "minmax", "min": 0., "max": 1000.}}},
        ])
    else:
        fit = ({"allow_full_fit": True} if parent == "full" else
               {"split_col": "split", "train_values": ["development_a", "development_b"], "holdout_values": ["oot"]})
        result = runner.invoke(ToolRef("feature", "normalize"), {
            "dataset_id": dataset.id, "columns": ["x"], "method": "minmax", **fit,
        }, task_id="task-feature")
        assert result.ok, result.error
        dataset = registry.get(result.output["result_dataset_id"])
    raw = request_for(dataset, TRANSFORMS[4]).model_dump(exclude_none=True)
    if parent == "repartitioned":
        raw["fit"].update(train_values=["development_a"], holdout_values=["development_b", "oot"])
    with pytest.raises(FeatureError):
        prepare_preprocessing(settings, "task-feature", PreprocessingRequest.model_validate(raw))
