"""Calibrator-only holdouts, immutable reviewed inputs and atomic model updates."""

import copy
from types import SimpleNamespace

import joblib
import numpy as np
import pytest

from marvis.data.workspace import DataWorkspaceDraft
from marvis.packs.modeling.calibration_contracts import CalibrationRequest
from marvis.packs.modeling.calibration_review import prepare_calibration
from marvis.packs.modeling.producer_receipts import load_receipt
from marvis.packs.modeling.reviewed_calibration import tool_reviewed_calibration
from marvis.packs.modeling.scoring import _ModelArtifactScorer, _apply_calibrator, _calibration_metrics
from marvis.plugins.manifest import ToolRef
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.modeling import ModelingRepository
from tests.test_modeling_pack import _register_modeling_sample, _runtime


@pytest.fixture
def scenario(tmp_path):
    runner, _, registry, backend, settings, task = _runtime(tmp_path)
    source = _register_modeling_sample(registry, tmp_path, task.id)
    trained = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": source.id, "recipe": "lr", "features": ["x1", "x2"], "target_col": "y",
        "split_col": "split", "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {}, "seed": 23,
    }, task_id=task.id)
    assert trained.ok, trained.error
    return runner, registry, backend, settings, task, source, trained.output


def request_for(dataset, trained, **overrides):
    return CalibrationRequest.model_validate({
        "experiment_id": trained["experiment_id"], "dataset_id": dataset.id, "content_hash": dataset.content_hash,
        "workspace_revision": 0, "target_col": "y", "label_encoding": "1=bad,0=good", "label_origin": "observed",
        "label_source": "Synthetic observed outcomes", "missing_label_policy": "reject", "input_space": "model_features",
        "source_declaration": "Synthetic calibration sample", "split_col": "split", "fit_values": ["test"],
        "evaluation_mode": "separate", "evaluation_values": ["oot"], "method": "sigmoid", "min_samples": 15, "n_bins": 5,
        "score_semantics": "model_probability_1_bad",
        "independence_acknowledgement": "calibration_does_not_establish_model_independence",
        "mutation_acknowledgement": "update_existing_model_pmml_unchanged", **overrides,
    })


@pytest.mark.parametrize("method", ["sigmoid", "isotonic"])
@pytest.mark.parametrize("mode", ["separate", "fit_sample"])
def test_actual_calibration_metrics_and_curve_use_declared_evaluation_members(scenario, method, mode):
    runner, registry, _, settings, task, dataset, trained = scenario
    req = request_for(dataset, trained, method=method, evaluation_mode=mode, evaluation_values=["oot"] if mode == "separate" else [])
    repo = ModelingRepository(settings.db_path)
    original = repo.get_model_artifact(trained["artifact_id"])
    base = settings.tasks_dir / task.id / "modeling_artifacts"
    raw_bytes = (base / original.model_path).read_bytes()
    sample_bytes = registry.resolve_path(dataset.id).read_bytes()
    result = runner.invoke(ToolRef("modeling", "calibrate_model"), prepare_calibration(settings, task.id, req)["slots"], task_id=task.id)
    assert result.ok, result.error
    out = result.output
    expected_scope = "calibrator_disjoint_rows" if mode == "separate" else "fit_sample(in-sample)"
    assert out["evaluated_on"] == expected_scope
    assert out["pmml_includes_calibration"] is False
    assert out["calibration_context"]["base_model_independence"] == "not_established"
    current = repo.get_model_artifact(original.id)
    assert current.params["calibration"]["evaluated_on"] == expected_scope
    experiment = repo.get_experiment(trained["experiment_id"])
    load_receipt(settings.db_path, experiment, current, base)
    frame = registry.read_authenticated_parquet_snapshot(dataset.id)
    evaluation = frame[frame["split"].eq("oot" if mode == "separate" else "test")]
    raw = np.asarray(_ModelArtifactScorer(current, base_dir=base).score(evaluation, use_calibration=False))
    payload = joblib.load(out["calibration_path"])
    calibrated = _apply_calibrator(method, payload["calibrator"], raw)
    expected = _calibration_metrics(evaluation["y"].to_numpy(), calibrated, n_bins=5)
    assert out["brier_calibrated"] == pytest.approx(expected["brier"])
    assert out["ece_calibrated"] == pytest.approx(expected["ece"])
    assert sum(row["sample_count"] for row in out["reliability_curve"] if row["score_type"] == "calibrated") == len(evaluation)
    assert (base / original.model_path).read_bytes() == raw_bytes
    assert registry.resolve_path(dataset.id).read_bytes() == sample_bytes
    assert DataWorkspaceRepository(settings.db_path).get_or_default(task.id).active_dataset_id is None


@pytest.mark.parametrize("damage", ["workspace", "dataset", "model_file", "parameters", "metadata"])
def test_changed_review_cannot_publish_model_update(scenario, damage):
    runner, registry, _, settings, task, dataset, trained = scenario
    proposal = prepare_calibration(settings, task.id, request_for(dataset, trained))
    repo = ModelingRepository(settings.db_path)
    artifact = repo.get_model_artifact(trained["artifact_id"])
    base = settings.tasks_dir / task.id / "modeling_artifacts"
    meta = (base / f"{artifact.id}.model_meta.json").read_bytes()
    if damage == "workspace":
        DataWorkspaceRepository(settings.db_path).save(task.id, DataWorkspaceDraft(page="history"), expected_revision=0)
    elif damage == "dataset":
        registry.resolve_path(dataset.id).write_bytes(b"changed source")
    elif damage == "model_file":
        (base / artifact.model_path).write_bytes(b"changed model")
    elif damage == "parameters":
        proposal["slots"]["method"] = "isotonic"
    else:
        repo.set_model_artifact_params_with_audit(artifact.id, {**artifact.params, "changed": True}, audit={
            "kind": "test.changed", "target_ref": artifact.id, "outcome": "succeeded", "detail": {}})
    result = runner.invoke(ToolRef("modeling", "calibrate_model"), proposal["slots"], task_id=task.id)
    assert not result.ok
    assert not repo.get_model_artifact(artifact.id).params.get("calibration")
    assert not list(base.glob(f"{artifact.id}.calibration.*"))
    assert (base / f"{artifact.id}.model_meta.json").read_bytes() == meta


def test_source_change_during_registration_rolls_back_model_and_files(scenario, monkeypatch):
    _, registry, _, settings, task, dataset, trained = scenario
    proposal = prepare_calibration(settings, task.id, request_for(dataset, trained))
    from marvis.packs.modeling import reviewed_calibration
    original = reviewed_calibration.register_on_connection
    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        registry.resolve_path(dataset.id).write_bytes(b"changed during publication")
        return result
    monkeypatch.setattr(reviewed_calibration, "register_on_connection", mutate)
    base = settings.tasks_dir / task.id / "modeling_artifacts"
    before = {p.name: p.read_bytes() for p in base.iterdir() if p.is_file()}
    with pytest.raises(Exception):
        tool_reviewed_calibration(copy.deepcopy(proposal["slots"]), SimpleNamespace(workspace=settings.workspace, task_id=task.id))
    assert {p.name: p.read_bytes() for p in base.iterdir() if p.is_file()} == before
    assert not ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"]).params.get("calibration")


@pytest.mark.parametrize("damage", ["inferred", "missing", "bad_encoding", "empty_split", "single_class"])
def test_invalid_observed_members_fail_before_plan(scenario, tmp_path, damage):
    _, registry, _, settings, task, dataset, trained = scenario
    frame = registry.read_authenticated_parquet_snapshot(dataset.id)
    selected = frame["split"].eq("test")
    index = frame.index[selected][0]
    if damage == "inferred":
        frame["is_inferred"] = False
        frame.loc[index, "is_inferred"] = True
    elif damage == "missing":
        frame.loc[index, "y"] = np.nan
    elif damage == "bad_encoding":
        frame.loc[index, "y"] = 2
    elif damage == "single_class":
        frame.loc[selected, "y"] = 1
    else:
        frame = frame.loc[~selected]
    path = tmp_path / "changed.parquet"
    frame.to_parquet(path, index=False)
    changed = registry.register_existing(path, task_id=task.id, role="calibration_sample")
    with pytest.raises(ValueError):
        prepare_calibration(settings, task.id, request_for(changed, trained))


def test_eval_label_changes_do_not_change_fitted_calibrator(scenario, tmp_path):
    runner, registry, _, settings, task, dataset, trained = scenario
    frames = [registry.read_authenticated_parquet_snapshot(dataset.id)]
    altered = frames[0].copy()
    altered.loc[altered["split"].eq("oot"), "y"] = 1 - altered.loc[altered["split"].eq("oot"), "y"]
    frames.append(altered)
    coefficients = []
    for index, frame in enumerate(frames):
        path = tmp_path / f"calibration-{index}.parquet"
        frame.to_parquet(path, index=False)
        source = registry.register_existing(path, task_id=task.id, role="calibration_sample")
        result = runner.invoke(ToolRef("modeling", "calibrate_model"), prepare_calibration(settings, task.id, request_for(source, trained))["slots"], task_id=task.id)
        assert result.ok, result.error
        model = joblib.load(result.output["calibration_path"])["calibrator"]
        coefficients.append((model.coef_, model.intercept_))
    np.testing.assert_array_equal(coefficients[0][0], coefficients[1][0])
    np.testing.assert_array_equal(coefficients[0][1], coefficients[1][1])


def test_monitoring_after_calibration_keeps_training_score_basis(scenario):
    runner, registry, _, settings, task, dataset, trained = scenario
    inputs = {"experiment_id": trained["experiment_id"], "dataset_id": dataset.id, "target_col": "y"}
    before = runner.invoke(ToolRef("modeling", "monitor_run"), inputs, task_id=task.id)
    assert before.ok, before.error
    calibrated = runner.invoke(ToolRef("modeling", "calibrate_model"),
        prepare_calibration(settings, task.id, request_for(dataset, trained, method="isotonic"))["slots"], task_id=task.id)
    assert calibrated.ok, calibrated.error
    after = runner.invoke(ToolRef("modeling", "monitor_run"), inputs, task_id=task.id)
    assert after.ok, after.error
    assert after.output["checks"] == before.output["checks"]
    assert after.output["score_basis"] == "base_model_uncalibrated"
    assert after.output["calibration_applied"] is False
    unproven = runner.invoke(ToolRef("modeling", "monitor_run"), {
        "experiment_id": trained["experiment_id"], "scored_dataset_id": dataset.id, "score_col": "x1"}, task_id=task.id)
    assert not unproven.ok and "预评分列" in str(unproven.error)


def test_raw_parameter_replay_and_authenticated_model_space_match(tmp_path):
    runner, _, registry, _, settings, task = _runtime(tmp_path)
    raw = _register_modeling_sample(registry, tmp_path, task.id)
    transformed = runner.invoke(ToolRef("feature", "normalize"), {
        "dataset_id": raw.id, "columns": ["x1", "x2"], "method": "zscore", "split_col": "split"}, task_id=task.id)
    assert transformed.ok, transformed.error
    encoded = registry.get(transformed.output["result_dataset_id"])
    trained = runner.invoke(ToolRef("modeling", "train_model"), {
        "dataset_id": encoded.id, "recipe": "lr", "features": ["x1", "x2"], "target_col": "y", "split_col": "split",
        "split_values": {"train": "train", "test": "test", "oot": "oot"}, "params": {}, "seed": 29,
    }, task_id=task.id)
    assert trained.ok, trained.error
    results = []
    for dataset, mode in ((encoded, "model_features"), (raw, "raw_replay")):
        proposal = prepare_calibration(settings, task.id, request_for(dataset, trained.output, input_space=mode))
        result = runner.invoke(ToolRef("modeling", "calibrate_model"), proposal["slots"], task_id=task.id)
        assert result.ok, result.error
        results.append(result.output)
    for key in ("brier_raw", "brier_calibrated", "ece_raw", "ece_calibrated"):
        assert results[0][key] == pytest.approx(results[1][key])
    with pytest.raises(ValueError, match="重复应用"):
        prepare_calibration(settings, task.id, request_for(encoded, trained.output, input_space="raw_replay"))
    with pytest.raises(ValueError):
        prepare_calibration(settings, task.id, request_for(raw, trained.output, input_space="model_features"))
