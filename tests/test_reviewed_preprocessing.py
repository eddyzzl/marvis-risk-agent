"""Real templates and subprocess transforms, with immutable fit/replay checks."""

import copy
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marvis.data.preprocessing_evidence import load_preprocessing_state
from marvis.data.workspace import DataWorkspaceDraft
from marvis.feature.preprocessing import apply_preprocessing_steps
from marvis.feature.errors import FeatureError
from marvis.feature.preprocessing_contracts import PreprocessingRequest
from marvis.feature.preprocessing_review import prepare_preprocessing
from marvis.orchestrator.planner import Planner
from marvis.orchestrator.templates import get_template, load_builtin_templates
from marvis.orchestrator.validator import PlanValidator
from marvis.packs.feature import tools
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.settings import build_settings
from tests.test_feature_pack import _runtime


TRANSFORMS = [
    {"operation": "woe_encode", "method": "equal_frequency", "max_bins": 3},
    {"operation": "woe_encode_categorical", "min_count": 1, "smoothing": 0.5},
    {"operation": "onehot_encode", "max_categories": 5},
    {"operation": "normalize", "method": "minmax", "feature_range": [0., 1.]},
    {"operation": "impute_missing", "strategy": "median", "add_indicators": True},
    {"operation": "cap_outliers", "method": "quantile", "lower_q": 0.1, "upper_q": 0.9},
]


@pytest.fixture
def scenario(tmp_path):
    runner, registry, _, _ = _runtime(tmp_path)
    settings = build_settings(tmp_path / "workspace")
    frame = pd.DataFrame({"x": [1., 2., np.nan, 4., 5., 6., 7., 8., 1000., np.nan],
                          "cat": ["a", "b", "a", "b", "a", "b", "a", "b", "unseen", None],
                          "y": [0, 1] * 5, "split": ["train"] * 8 + ["oot"] * 2})
    def register(data, name):
        path = tmp_path / (name + ".parquet")
        data.to_parquet(path, index=False)
        return registry.register_existing(path, task_id="task-feature", role="sample")
    return runner, registry, settings, frame, register


def request_for(dataset, transform):
    columns = ["cat"] if transform["operation"] in {"onehot_encode", "woe_encode_categorical"} else ["x"]
    value = {"dataset_id": dataset.id, "content_hash": dataset.content_hash, "workspace_revision": 0,
             "columns": columns, "fit": {"scope": "training", "split_col": "split", "train_values": ["train"],
                                          "holdout_values": ["oot"]}, "transform": transform}
    if transform["operation"].startswith("woe"):
        value["labels"] = {"target_col": "y", "encoding": "1=bad,0=good", "origin": "observed",
                           "source_declaration": "Synthetic observed labels", "missing_policy": "reject"}
    return PreprocessingRequest.model_validate(value)


def planned(runner, proposal):
    load_builtin_templates()
    validator = PlanValidator(runner._tools)
    plan = Planner(runner._tools, None, validator).from_template(
        get_template(proposal["template_id"]), proposal["slots"], "task-feature")
    assert not validator.validate(plan)
    assert len(plan.steps) == 1 and plan.steps[0].needs_confirmation
    return plan.steps[0]


@pytest.mark.parametrize("transform", TRANSFORMS, ids=lambda t: t["operation"])
def test_templates_fit_train_replay_and_holdout_invariance(scenario, transform):
    runner, registry, settings, frame, register = scenario
    chains = []
    for variant in range(2):
        data = frame.copy()
        if variant:
            data.loc[8:, "x"] = [-9e9, 9e9]
            data.loc[8:, "cat"] = ["new_a", "new_b"]
            data.loc[8:, "y"] = [1, 0]
        dataset = register(data, str(variant))
        source_path = registry.resolve_path(dataset.id)
        before = source_path.read_bytes()
        request = request_for(dataset, copy.deepcopy(transform))
        proposal = prepare_preprocessing(settings, "task-feature", request)
        step = planned(runner, proposal)
        result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
        assert result.ok, result.error
        assert source_path.read_bytes() == before
        assert result.output["fit_rows"] == 8 and result.output["fit_split"] == "train"
        output_id = result.output["result_dataset_id"]
        state = load_preprocessing_state(registry, output_id)
        assert state.assurance == "training_only"
        chains.append(state.steps)
        pd.testing.assert_frame_equal(apply_preprocessing_steps(data, state.steps),
                                      registry.read_authenticated_parquet_snapshot(output_id), check_dtype=False)
        context = result.output["preprocessing_context"]
        assert context["historical_availability"] == "not_established"
        receipt = TaskArtifactRepository(settings.db_path).get_for_task("task-feature", state.artifact_id)
        assert receipt["provenance"]["review"]["request"] == request.model_dump(exclude_none=True)
        assert DataWorkspaceRepository(settings.db_path).get_or_default("task-feature").active_dataset_id is None
    # Parameters, categories, WOE boundaries and indicator layout cannot learn
    # from replaced evaluation values or labels.
    assert chains[0] == chains[1]


@pytest.mark.parametrize("mutation", ["parameter", "source", "workspace", "foreign_task"])
def test_review_change_before_execution_registers_nothing(scenario, mutation):
    runner, registry, settings, frame, register = scenario
    dataset = register(frame, "source")
    proposal = prepare_preprocessing(settings, "task-feature", request_for(dataset, TRANSFORMS[3]))
    step = planned(runner, proposal)
    if mutation == "parameter":
        step.inputs["feature_range"] = [1., 2.]
    elif mutation == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif mutation == "workspace":
        saved = DataWorkspaceRepository(settings.db_path).save("task-feature", DataWorkspaceDraft(page="history"), expected_revision=0)
        assert saved.revision == 1
    else:
        step.inputs["preprocessing_review"]["task_id"] = "another-task"
    before = len(registry.list_for_task("task-feature"))
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert not result.ok
    assert len(registry.list_for_task("task-feature")) == before
    assert not list((settings.datasets_dir / "task-feature" / "feature").glob("*.parquet"))


def test_review_changed_during_compute_rolls_back_files_and_receipt(scenario, monkeypatch):
    _runner, registry, settings, frame, register = scenario
    dataset = register(frame, "source")
    inputs = prepare_preprocessing(settings, "task-feature", request_for(dataset, TRANSFORMS[3]))["slots"]
    original = tools._register_frame
    def mutate(*args, **kwargs):
        saved = DataWorkspaceRepository(settings.db_path).save("task-feature", DataWorkspaceDraft(page="history"), expected_revision=0)
        assert saved.revision == 1
        return original(*args, **kwargs)
    monkeypatch.setattr(tools, "_register_frame", mutate)
    ctx = SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir, task_id="task-feature", seed=0)
    with pytest.raises(FeatureError, match="版本已变化"):
        tools.tool_normalize(inputs, ctx)
    assert len(registry.list_for_task("task-feature")) == 1
    assert not TaskArtifactRepository(settings.db_path).list_for_task("task-feature")
    assert not list((settings.datasets_dir / "task-feature" / "feature").glob("*"))


@pytest.mark.parametrize("mutation", ["missing_split", "evaluation_fit", "implicit_full", "inferred_labels", "missing_labels", "output_collision", "undeclared_holdout"])
def test_invalid_fit_cannot_prepare_plan(scenario, mutation):
    _runner, _registry, settings, frame, register = scenario
    if mutation == "inferred_labels":
        frame["is_inferred"] = True
    elif mutation == "missing_labels":
        frame.loc[0, "y"] = np.nan
    elif mutation == "output_collision":
        frame["x_woe"] = 7.
    dataset = register(frame, "source")
    raw = request_for(dataset, TRANSFORMS[0]).model_dump(exclude_none=True)
    if mutation == "missing_split":
        raw["fit"].pop("split_col")
    elif mutation == "evaluation_fit":
        raw["fit"]["train_values"] = ["oot"]
        raw["fit"]["holdout_values"] = ["train"]
    elif mutation == "implicit_full":
        raw["fit"] = {"scope": "exploratory_full"}
    elif mutation == "undeclared_holdout":
        raw["fit"]["holdout_values"] = []
    with pytest.raises((ValueError, FeatureError)):
        prepare_preprocessing(settings, "task-feature", PreprocessingRequest.model_validate(raw))


def test_explicit_exploration_cannot_claim_training_only(scenario):
    runner, registry, settings, frame, register = scenario
    dataset = register(frame, "full")
    raw = request_for(dataset, TRANSFORMS[3]).model_dump(exclude_none=True)
    raw["fit"] = {"scope": "exploratory_full", "full_fit_acknowledgement": "exploratory_only_not_independent_evaluation"}
    request = PreprocessingRequest.model_validate(raw)
    step = planned(runner, prepare_preprocessing(settings, "task-feature", request))
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert result.ok, result.error
    assert result.output["fit_rows"] == 10 and result.output["fit_split"] == "full"
    assert load_preprocessing_state(registry, result.output["result_dataset_id"]).assurance == "exploration"


def test_sequential_requests_bind_previous_result_and_accumulate_replay(scenario):
    runner, registry, settings, frame, register = scenario
    dataset = register(frame, "original")
    for transform in (TRANSFORMS[3], TRANSFORMS[4]):
        step = planned(runner, prepare_preprocessing(settings, "task-feature", request_for(dataset, transform)))
        result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
        assert result.ok, result.error
        dataset = registry.get(result.output["result_dataset_id"])
    state = load_preprocessing_state(registry, dataset.id)
    assert [step["kind"] for step in state.steps] == ["normalize", "missing_indicator", "impute"]
    pd.testing.assert_frame_equal(apply_preprocessing_steps(frame, state.steps),
                                  registry.read_authenticated_parquet_snapshot(dataset.id), check_dtype=False)


def test_missing_labels_excluded_only_from_label_statistics(scenario):
    runner, _registry, settings, frame, register = scenario
    frame.loc[0, ["x", "y"]] = [999., np.nan]
    dataset = register(frame, "missing_labels")
    raw = request_for(dataset, TRANSFORMS[0]).model_dump(exclude_none=True)
    raw["labels"]["missing_policy"] = "exclude_from_label_statistics"
    request = PreprocessingRequest.model_validate(raw)
    proposal = prepare_preprocessing(settings, "task-feature", request)
    binding = proposal["slots"]["preprocessing_review"]
    assert binding["label_statistics_rows"] == 7 and binding["fit"]["fit_rows"] == 8
    assert "unsupervised_edges_use_all_fit_features" in binding["missing_label_semantics"]
    step = planned(runner, proposal)
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert result.ok, result.error
    assert result.output["nan_labels_dropped"] == 1
