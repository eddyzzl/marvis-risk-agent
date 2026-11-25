"""Reviewed hypotheses, holdout isolation and parameter lineage through duplication."""

import copy
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marvis.data.preprocessing_evidence import load_preprocessing_state, training_preprocessing_state_for_membership
from marvis.data.workspace import DataWorkspaceDraft
from marvis.feature.errors import FeatureError
from marvis.orchestrator.planner import Planner
from marvis.orchestrator.templates import get_template, load_builtin_templates
from marvis.orchestrator.validator import PlanValidator
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.prepare_tools import tool_reject_inference
from marvis.packs.modeling.reject_inference import INFERRED_TARGET_COL, SAMPLE_WEIGHT_COL, SOURCE_COL
from marvis.packs.modeling.reject_inference_contracts import RejectInferenceRequest
from marvis.packs.modeling.reject_inference_review import SOURCE_ROW_COL, prepare_reject_inference
from marvis.plugins.manifest import ToolRef
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_modeling_pack import _runtime


@pytest.fixture
def scenario(tmp_path):
    runner, _, registry, backend, settings, task = _runtime(tmp_path)
    frame = pd.DataFrame({"x": np.arange(40) / 40, "y": [0., 1.] * 14 + [np.nan] * 12,
                          "reject_flag": ["A"] * 28 + ["R"] * 12,
                          "split": ["train"] * 20 + ["test"] * 4 + ["oot"] * 4 + ["train"] * 10 + ["oot"] * 2,
                          "score": [.1, .9] * 14 + list(np.linspace(0, 1, 12))})
    def register(data, name):
        path = tmp_path / (name + ".parquet")
        data.to_parquet(path, index=False)
        return registry.register_existing(path, task_id=task.id, role="sample")
    return runner, registry, backend, settings, task, frame, register


def request_for(dataset, method="parceling", *, score=False):
    return RejectInferenceRequest.model_validate({
        "dataset_id": dataset.id, "content_hash": dataset.content_hash, "workspace_revision": 0,
        "target_col": "y", "label_encoding": "1=bad,0=good", "label_origin": "observed",
        "label_source": "Synthetic observed outcome", "decision_col": "reject_flag",
        "accepted_values": ["A"], "rejected_values": ["R"], "decision_source": "Synthetic decision log",
        "fit": {"scope": "training", "split_col": "split", "train_values": ["train"], "holdout_values": ["test", "oot"]},
        "method": method, "reject_bad_rate": .4, "reject_weight": .5,
        **({"score_mode": "column", "score_col": "score", "score_direction": "higher_is_riskier"} if score else
           {"score_mode": "none", "unscored_policy": "source_order_parceling" if method == "parceling" else "uniform_fuzzy"}),
        "holdout_rejected_policy": "exclude_unobserved", "acknowledgement": "inferred_training_only_not_observed",
    })


def planned(runner, task, proposal):
    load_builtin_templates()
    validator = PlanValidator(runner._tools)
    plan = Planner(runner._tools, None, validator).from_template(get_template(proposal["template_id"]), proposal["slots"], task.id)
    assert not validator.validate(plan)
    assert len(plan.steps) == 1 and plan.steps[0].needs_confirmation
    return plan.steps[0]


@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
@pytest.mark.parametrize("score", [False, True])
def test_reviewed_tool_uses_only_training_labels_and_preserves_originals(scenario, method, score):
    runner, registry, backend, settings, task, frame, register = scenario
    outputs = []
    for variation in range(2):
        data = frame.copy()
        if variation:
            data.loc[20:27, "y"] = 1 - data.loc[20:27, "y"]
            data.loc[20:27, "score"] = -1e6
        source = register(data, str(variation))
        before = registry.resolve_path(source.id).read_bytes()
        step = planned(runner, task, prepare_reject_inference(settings, task.id, request_for(source, method, score=score)))
        result = runner.invoke(step.tool_ref, step.inputs, task_id=task.id)
        assert result.ok, result.error
        output = backend.read_frame(registry.resolve_path(result.output["result_dataset_id"]))
        assert registry.resolve_path(source.id).read_bytes() == before
        inferred = output["is_inferred"]
        assert output.loc[inferred, "split"].eq("train").all()
        assert output.loc[inferred, "y"].isna().all()
        assert output.loc[~inferred, SOURCE_COL].eq("accepted_observed").all()
        holdout = output.loc[~output["split"].eq("train")]
        assert len(holdout) == 8 and not holdout["is_inferred"].any()
        assert holdout[INFERRED_TARGET_COL].tolist() == data.loc[20:27, "y"].tolist()
        assert output.loc[inferred, SAMPLE_WEIGHT_COL].sum() == pytest.approx(5)
        assert result.output["diagnostics"]["excluded_unobserved_holdout_rows"] == 2
        assert result.output["reject_inference_context"]["label_declaration_status"] == "unverified"
        state = load_preprocessing_state(registry, result.output["result_dataset_id"])
        assert state.artifact_id and state.assurance == "training_only"
        train = output["split"].eq("train").to_numpy(copy=True)
        training_preprocessing_state_for_membership(registry, result.output["result_dataset_id"], train_mask=train)
        train[0] = False
        with pytest.raises(FeatureError, match="current evaluation"):
            training_preprocessing_state_for_membership(registry, result.output["result_dataset_id"], train_mask=train)
        assert DataWorkspaceRepository(settings.db_path).get_or_default(task.id).active_dataset_id is None
        outputs.append(output.loc[inferred, [SOURCE_ROW_COL, INFERRED_TARGET_COL, SAMPLE_WEIGHT_COL]].reset_index(drop=True))
    pd.testing.assert_frame_equal(*outputs)


@pytest.mark.parametrize("mutation", ["workspace", "source", "parameters", "task"])
def test_review_change_registers_nothing(scenario, mutation):
    runner, registry, _, settings, task, frame, register = scenario
    dataset = register(frame, "source")
    proposal = prepare_reject_inference(settings, task.id, request_for(dataset))
    step = planned(runner, task, proposal)
    if mutation == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif mutation == "workspace":
        DataWorkspaceRepository(settings.db_path).save(task.id, DataWorkspaceDraft(page="history"), expected_revision=0)
    elif mutation == "parameters":
        step.inputs["reject_bad_rate"] = .7
    else:
        step.inputs["reject_inference_review"]["task_id"] = "other"
    result = runner.invoke(step.tool_ref, step.inputs, task_id=task.id)
    assert not result.ok
    assert len(registry.list_for_task(task.id)) == 1


@pytest.mark.parametrize("damage", ["unknown_decision", "unknown_split", "missing_observed", "known_rejected_label", "inferred", "collision", "bad_score"])
def test_source_roles_are_explicit_and_not_silently_dropped(scenario, damage):
    _, _, _, settings, task, frame, register = scenario
    if damage == "unknown_decision":
        frame.loc[0, "reject_flag"] = "?"
    if damage == "unknown_split":
        frame.loc[0, "split"] = "?"
    if damage == "missing_observed":
        frame.loc[0, "y"] = np.nan
    if damage == "known_rejected_label":
        frame.loc[28, "y"] = 1
    if damage == "inferred":
        frame["is_inferred"] = True
    if damage == "collision":
        frame[SOURCE_ROW_COL] = 1
    if damage == "bad_score":
        frame.loc[28, "score"] = np.nan
    dataset = register(frame, "source")
    with pytest.raises((ValueError, ModelingError)):
        prepare_reject_inference(settings, task.id, request_for(dataset, score=True))


@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
def test_transformed_source_keeps_replay_and_membership_after_reordering_and_duplication(scenario, method):
    runner, registry, backend, settings, task, frame, register = scenario
    source = register(frame, "source")
    normalized = runner.invoke(ToolRef("feature", "normalize"), {"dataset_id": source.id, "columns": ["x"],
        "method": "zscore", "split_col": "split", "train_values": ["train"], "holdout_values": ["test", "oot"]}, task_id=task.id)
    assert normalized.ok, normalized.error
    dataset = registry.get(normalized.output["result_dataset_id"])
    source_state = load_preprocessing_state(registry, dataset.id)
    proposal = prepare_reject_inference(settings, task.id, request_for(dataset, method))
    step = planned(runner, task, proposal)
    result = runner.invoke(step.tool_ref, step.inputs, task_id=task.id)
    assert result.ok, result.error
    output_id = result.output["result_dataset_id"]
    output = backend.read_frame(registry.resolve_path(output_id))
    train = output["split"].eq("train").to_numpy(copy=True)
    state = training_preprocessing_state_for_membership(registry, output_id, train_mask=train)
    assert state.steps == source_state.steps and state.assurance == "training_only"
    prepared = runner.invoke(ToolRef("modeling", "prepare_modeling_frame"), {
        "dataset_id": output_id, "target_col": INFERRED_TARGET_COL, "feature_cols": ["x"],
        "split_col": "split", "passthrough_cols": [SAMPLE_WEIGHT_COL]}, task_id=task.id)
    assert prepared.ok, prepared.error
    trained = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": prepared.output["result_dataset_id"], "target_col": INFERRED_TARGET_COL,
        "recipe": "lr", "features": ["x"], "split_col": "split",
        "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {"sample_weight_col": SAMPLE_WEIGHT_COL}, "seed": 7}, task_id=task.id)
    assert trained.ok, trained.error
    from marvis.repositories.modeling import ModelingRepository
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained.output["artifact_id"])
    assert artifact.params["preprocessing_steps"] == source_state.steps
    # One evaluation copy suffices to reject a split; another training copy
    # must not hide that a fitted source member entered evaluation.
    train[np.flatnonzero(output["is_inferred"])[0]] = False
    with pytest.raises(FeatureError, match="current evaluation"):
        training_preprocessing_state_for_membership(registry, output_id, train_mask=train)


def test_mutation_inside_registration_rolls_back_dataset_and_parameters(scenario, monkeypatch):
    _, registry, _, settings, task, frame, register = scenario
    dataset = register(frame, "source")
    proposal = prepare_reject_inference(settings, task.id, request_for(dataset))
    from marvis.data.registry import DatasetRegistry
    original = DatasetRegistry.register_existing_with_audit_on_connection
    def mutate(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        registry.resolve_path(dataset.id).write_bytes(b"mutated during commit")
        return result
    monkeypatch.setattr(DatasetRegistry, "register_existing_with_audit_on_connection", mutate)
    with pytest.raises((FeatureError, ValueError)):
        tool_reject_inference(copy.deepcopy(proposal["slots"]), SimpleNamespace(workspace=settings.workspace,
            datasets_root=settings.datasets_dir, task_id=task.id, seed=7))
    assert len(registry.list_for_task(task.id)) == 1
    assert not list((settings.datasets_dir / task.id / "modeling").glob("reject_inference*"))


@pytest.mark.parametrize("future", [False, True])
@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
def test_row_mapping_preserves_known_time_evidence_and_future_conflicts(tmp_path, future, method):
    from marvis.data.fitted_input_time import validate_fitted_input_time
    from marvis.settings import build_settings
    from tests.test_fitted_input_time import scenario as timed_scenario
    runner, registry, _, joined, _ = timed_scenario(tmp_path, future=future, decision_extra={
        "reject_flag": ["A"] * 20 + ["R"] * 4 + ["A"] * 16,
        "y": [0., 1.] * 10 + [np.nan] * 4 + [0., 1.] * 8})
    dataset = registry.get(joined.dataset.id)
    settings = build_settings(tmp_path / "workspace")
    proposal = prepare_reject_inference(settings, "task-feature", request_for(dataset, method))
    result = runner.invoke(ToolRef("modeling", "reject_inference"), proposal["slots"], task_id="task-feature")
    assert result.ok, result.error
    output_id = result.output["result_dataset_id"]
    frame = registry.read_authenticated_parquet_snapshot(output_id)
    train = frame["split"].eq("train").to_numpy()
    def check():
        return validate_fitted_input_time(registry, output_id, ["asof__amount"], fit_mask=train,
                                          evaluation_mask=~train, requires_labels=True)
    if future:
        with pytest.raises(FeatureError, match="available after evaluation"):
            check()
    else:
        result = check()
        assert result["feature_input_assurance"] == "verified"
        assert result["label_input_assurance"] == "unknown" and result["assurance"] == "unknown"
        assert result["row_count"] == len(frame) and result["fit_rows"] == int(train.sum())
