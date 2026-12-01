from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

from marvis.feature.metrics import feature_auc, feature_ks
from marvis.db import ModelingRepository
from marvis.packs.modeling import tools
from marvis.packs.modeling.prepare import _make_split
from marvis.packs.modeling.reject_inference import SOURCE_COL
from marvis.packs.modeling.scoring import _ModelArtifactScorer
from tests.test_modeling_pack import _runtime


@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
@pytest.mark.parametrize("existing_split", [True, False])
def test_reject_inference_through_training_and_report_keeps_observed_holdouts(
    tmp_path, method, existing_split,
):
    _, _, registry, backend, settings, task = _runtime(tmp_path)
    count = 180
    approved = pd.DataFrame({
        "x1": np.sin(np.arange(count)),
        "x2": np.cos(np.arange(count) / 3),
        "y": [i % 3 == 0 for i in range(count)],
        "approved": 1,
        "split": ["train"] * 100 + ["test"] * 40 + ["oot"] * 40,
    })
    rejected = approved.iloc[:60].copy()
    rejected["approved"] = 0
    rejected["y"] = np.nan
    rejected["split"] = ["train", "test", "oot"] * 20
    source = pd.concat([approved, rejected], ignore_index=True)
    source_path = tmp_path / "reject_source.parquet"
    source.to_parquet(source_path, index=False)
    dataset = registry.register_existing(source_path, task_id=task.id, role="modeling_sample")
    ctx = SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir,
                          task_id=task.id, seed=17)
    inferred = tools.tool_reject_inference({"dataset_id": dataset.id, "target_col": "y",
        "decision_col": "approved", "method": method, "reject_bad_rate": .4}, ctx)
    split_config = None if existing_split else {"random_oot": True, "oot_size": .2, "test_size": .3}
    input_dataset = inferred["result_dataset_id"]
    if existing_split:
        # The legacy inference output can include synthetic rows in uploaded holdouts.
        # Keep it for the direct evaluation check, and prepare an explicit training-only
        # augmentation of that same observed population.
        raw = backend.read_frame(registry.resolve_path(input_dataset))
        with pytest.raises(ValueError, match="推断.*训练分区"):
            tools.tool_prepare_modeling_frame({"dataset_id": input_dataset, "target_col": inferred["target_col"],
                "feature_cols": ["x1", "x2"], "split_col": "split"}, ctx)
        selected_path = tmp_path / "training_only_augmentation.parquet"
        raw.loc[~raw["is_inferred"] | raw["split"].eq("train")].to_parquet(selected_path, index=False)
        input_dataset = registry.register_existing(selected_path, task_id=task.id, role="modeling_sample").id
    prepared = tools.tool_prepare_modeling_frame({"dataset_id": input_dataset,
        "target_col": inferred["target_col"], "feature_cols": ["x1", "x2"],
        "split_col": "split" if existing_split else None, "split_config": split_config,
        "passthrough_cols": [inferred["sample_weight_col"]], "seed": 17}, ctx)
    prepared_id = prepared["result_dataset_id"]
    prepared_path = registry.resolve_path(prepared_id)
    frame = backend.read_frame(prepared_path)
    expected = approved if existing_split else _make_split(approved, split_config, seed=17)
    for split in ("test", "oot"):
        assert int(frame["split"].eq(split).sum()) == int(expected["split"].eq(split).sum())
    assert SOURCE_COL in frame
    assert frame.loc[frame["is_inferred"], "split"].eq("train").all()
    trained = tools.tool_train_model({"dataset_id": prepared_id, "recipe": "lr",
        "features": ["x1", "x2"], "target_col": inferred["target_col"], "split_col": "split",
        "split_values": {"train": "train", "test": "test", "oot": "oot"},
        "params": {"sample_weight_col": inferred["sample_weight_col"]}, "seed": 17}, ctx)
    artifact = ModelingRepository(settings.db_path).get_model_artifact(trained["artifact_id"])
    scorer = _ModelArtifactScorer(artifact, base_dir=settings.tasks_dir / task.id / "modeling_artifacts")
    experiment = ModelingRepository(settings.db_path).get_experiment(trained["experiment_id"])
    for split in ("train", "test", "oot"):
        holdout = frame.loc[frame["split"].eq(split) & ~frame["is_inferred"]]
        assert not holdout["is_inferred"].any()
        scores = scorer.score(holdout)
        labels = holdout[inferred["target_col"]].to_numpy(dtype=float)
        assert getattr(experiment.metrics, f"{split}_auc") == pytest.approx(feature_auc(scores, labels))
        assert getattr(experiment.metrics, f"{split}_ks") == pytest.approx(feature_ks(scores, labels))
    if existing_split and method == "fuzzy_augmentation":
        # The champion refit carves its own internal holdout from real labels only.
        selected = tools.tool_select_experiment({
            "experiment_ids": [trained["experiment_id"]], "selected_experiment_id": trained["experiment_id"],
            "target_type": "binary",
        }, ctx)
        assert selected["refit"]["applied"], selected["refit"]
    if existing_split:
        # Direct evaluation tools can receive the unprepared inference output;
        # they must exclude its original test/OOT inferred rows independently.
        segmented = tools.tool_segment_value_evaluation({"artifact_id": artifact.id,
            "dataset_id": inferred["result_dataset_id"], "segment_col": "approved",
            "split": "test"}, ctx)
        assert segmented["pooled"]["sample_count"] == 40
        calibrated = tools.tool_calibrate_model({"artifact_id": artifact.id,
            "dataset_id": inferred["result_dataset_id"], "method": "sigmoid",
            "min_samples": 10}, ctx)
        assert calibrated["sample_count"] == 40
    report = tools.tool_generate_model_report({"dataset_id": prepared_id,
        "experiment_id": trained["experiment_id"]}, ctx)
    for split in ("test", "oot"):
        rows = [row for row in report["score_bands"] if row["split"] == split]
        assert sum(row["sample_count"] for row in rows) == int(expected["split"].eq(split).sum())
    workbook = load_workbook(report["report_path"], read_only=True)
    text = " ".join(str(value) for sheet in workbook for row in sheet.values for value in row if value is not None)
    assert "评估仅用真实标签样本" in text


@pytest.mark.parametrize("legacy", [False, True])
def test_direct_recipe_and_tuning_split_preserve_inference_provenance(tmp_path, legacy):
    from marvis.data.inferred_labels import inferred_label_mask
    from marvis.packs.modeling.contracts import TrainConfig
    from marvis.packs.modeling.recipes.common import (
        carve_early_stop_fold, compute_model_metrics, split_modeling_frame, training_frame_columns,
    )
    from marvis.packs.modeling.training_dataset import TrainingDataset
    from marvis.packs.modeling.tune import _split
    from tests.test_modeling_prepare import _register_frame

    rows = 100
    frame = pd.DataFrame({"x": np.arange(rows) / rows, "y": [0, 1] * 50,
        "split": ["development"] * 60 + ["validation"] * 20 + ["out_of_time"] * 20,
        SOURCE_COL: ["accepted_observed"] * rows, "is_inferred": False})
    frame.loc[[1, 2, 3, 4], SOURCE_COL] = "rejected_inferred"
    if legacy:
        frame = frame.drop(columns="is_inferred")
    # A false newer flag cannot override the persisted legacy inference source.
    backend, registry, dataset = _register_frame(tmp_path, frame)
    path = registry.resolve_path(dataset.id)
    config = TrainConfig(dataset_id=dataset.id, recipe_id="lr", features=("x",), target_col="y",
        split_col="split", split_values={"train": "development", "test": "validation", "oot": "out_of_time"},
        params={}, seed=7, early_stopping_rounds=None)
    cached = TrainingDataset.load_compact(backend, path, features=config.features,
        target_col=config.target_col, split_col=config.split_col)
    adapter = cached.backend_adapter(backend)
    projected = adapter.read_frame(path, columns=training_frame_columns(adapter, path, config))
    train, test, oot = split_modeling_frame(projected, config)
    tune_train, tune_test, tune_oot = _split(projected, config.split_col, config.split_values)
    assert (len(train), len(test), len(oot)) == (60, 20, 20)
    assert (len(tune_train), len(tune_test), len(tune_oot)) == (60, 20, 20)
    fit, valid = carve_early_stop_fold(train, seed=7)
    assert inferred_label_mask(fit).sum() == 4
    assert not inferred_label_mask(valid).any()
    calls = []

    def score(sample):
        assert not inferred_label_mask(sample).any()
        calls.append(len(sample))
        return sample["x"].to_numpy()

    compute_model_metrics(score, train, test, oot, config)
    assert calls == [56, 20, 20]
    conflicting = projected.copy()
    conflicting.loc[conflicting.index[1], "split"] = config.split_values["oot"]
    with pytest.raises(ValueError, match="推断.*训练分区"):
        split_modeling_frame(conflicting, config)
    with pytest.raises(ValueError, match="推断.*训练分区"):
        _split(conflicting, config.split_col, config.split_values)
    pd.testing.assert_frame_equal(backend.read_frame(path), frame)


@pytest.mark.parametrize("partition", ["development", "validation", "oot"])
def test_governed_evidence_cannot_claim_inferred_labels_are_observed(tmp_path, partition):
    from marvis.files import sha256_file
    from marvis.packs.modeling.errors import ModelingError
    from marvis.packs.modeling.evidence_tools import _training_frame_and_masks
    from tests.test_modeling_prepare import _register_frame

    frame = pd.DataFrame({"x": range(6), "y": [0, 1] * 3,
        "is_inferred": [i // 2 == ["development", "validation", "oot"].index(partition) for i in range(6)]})
    backend, registry, dataset = _register_frame(tmp_path, frame)
    path = registry.resolve_path(dataset.id)
    sample = SimpleNamespace(source_binding=SimpleNamespace(dataset_path=path,
        row_count=6, dataset_content_hash=sha256_file(path)),
        bundle={"sample_design": {"target_selector": {"column": "y"}}},
        membership={"masks": {f"risk/{name}": np.array([i // 2 == n for i in range(6)])
            for n, name in enumerate(["development", "validation", "oot"])}})
    with pytest.raises(ModelingError, match="observed labels"):
        _training_frame_and_masks(SimpleNamespace(backend=backend), sample=sample,
            request={"features": ["x"], "params": {}})


@pytest.mark.parametrize("synthetic_time", [32, 99, None])
def test_temporal_split_refuses_inference_at_or_after_oot_or_without_time(tmp_path, synthetic_time):
    from marvis.packs.modeling.prepare import prepare_modeling_frame
    from tests.test_modeling_prepare import _register_frame

    frame = pd.DataFrame({"month": [*range(40), synthetic_time], "y": [0, 1] * 20 + [0],
                          "x": range(41), "is_inferred": [False] * 40 + [True]})
    backend, registry, dataset = _register_frame(tmp_path, frame)
    previous = registry.list_for_task(dataset.task_id)
    with pytest.raises(ValueError, match="推断.*开发期"):
        prepare_modeling_frame(
            registry, backend, dataset.id, target_col="y", feature_cols=["x"], split_col=None,
            split_config={"oot_by_time": "month", "oot_size": .2, "test_size": .3},
        )
    assert registry.list_for_task(dataset.task_id) == previous


def test_generated_splits_keep_time_and_group_boundaries_for_observed_rows():
    from marvis.packs.modeling.errors import ModelingError

    observed = pd.DataFrame({"x": range(40), "person": range(40), "month": range(40),
                             "is_inferred": False})
    augmented = pd.concat([observed, pd.DataFrame({"x": [99, 100], "person": [99, 100],
        "month": [30, 31], "is_inferred": True})], ignore_index=True)
    config = {"oot_by_time": "month", "oot_size": .2, "test_size": .3, "group_cols": ["person"]}
    expected = _make_split(observed, config, seed=7)
    result = _make_split(augmented, config, seed=7)
    assert result.loc[:39, "split"].tolist() == expected["split"].tolist()
    assert result.loc[40:, "split"].tolist() == ["train", "train"]
    augmented.loc[40, "person"] = expected.loc[expected["split"].eq("oot"), "person"].iloc[0]
    with pytest.raises(ModelingError, match="跨分区"):
        _make_split(augmented, config, seed=7)


@pytest.mark.parametrize("config", [
    {"method": "existing"},
    {"rules": [{"when": [{"col": "month", "op": "ge", "val": 8}], "assign": "oot"}]},
])
def test_inference_cannot_override_declared_holdout(config):
    frame = pd.DataFrame({"month": range(10), "is_inferred": [False] * 9 + [True],
                          "split": ["train"] * 6 + ["test"] * 2 + ["oot"] * 2})
    with pytest.raises(ValueError, match="推断.*训练分区"):
        _make_split(frame, config, seed=3)


def test_inference_cannot_relabel_existing_synthetic_supervision_as_observed():
    from marvis.packs.modeling.errors import ModelingError
    from marvis.packs.modeling.reject_inference import reject_inference

    frame = pd.DataFrame({"y": [0, 1, None], "approved": [1, 1, 0],
                          "is_inferred": [False, True, False]})
    with pytest.raises(ModelingError, match="previously inferred"):
        reject_inference(frame, target_col="y", decision_col="approved")
