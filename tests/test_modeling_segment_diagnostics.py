"""Boundary regressions through an actual trained single-model scorer."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

from marvis.packs.modeling.calibrate_tools import tool_segment_value_evaluation
from marvis.packs.modeling.train_tools import tool_train_model
from tests.test_modeling_pack import _runtime


def _evaluate(tmp_path, *, labels, groups, floor=2):
    _, _, registry, _, settings, task = _runtime(tmp_path)
    train = pd.DataFrame({
        "x1": np.linspace(-2, 2, 80), "x2": np.sin(np.arange(80)),
        "y": [0] * 35 + [1, 0] * 5 + [1] * 35,
        "split": "train", "group": "train",
    })
    sample = pd.DataFrame({
        "x1": np.linspace(-1, 1, len(labels)), "x2": 0.,
        "y": labels, "split": "test", "group": groups,
    })
    frame = pd.concat([train, sample], ignore_index=True)
    source = tmp_path / "segments.parquet"
    frame.to_parquet(source, index=False)
    dataset = registry.register_existing(source, task_id=task.id, role="modeling_sample")
    ctx = SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir,
                          task_id=task.id, seed=17)
    trained = tool_train_model({
        "dataset_id": dataset.id, "recipe": "lr", "features": ["x1", "x2"],
        "target_col": "y", "split_col": "split",
        "split_values": {"train": "train", "test": "test"}, "params": {}, "seed": 17,
    }, ctx)
    before = {path.name: path.read_bytes() for path in
              (settings.tasks_dir / task.id / "modeling_artifacts").iterdir() if path.is_file()}
    output = tool_segment_value_evaluation({
        "artifact_id": trained["artifact_id"], "dataset_id": dataset.id,
        "segment_col": "group", "split": "test", "min_group_rows": floor,
    }, ctx)
    after = {path.name: path.read_bytes() for path in
             (settings.tasks_dir / task.id / "modeling_artifacts").iterdir() if path.is_file()}
    assert after == before
    pd.testing.assert_frame_equal(pd.read_parquet(source), frame)
    return output


def test_two_single_class_segments_are_unavailable_without_none_comparison(tmp_path):
    output = _evaluate(tmp_path, labels=[0, 0, 0, 1, 1, 1], groups=["A"] * 3 + ["B"] * 3)
    assert output["pooled"]["auc"] == pytest.approx(1.)
    assert output["pooled"]["comparable_segment_count"] == 0
    assert output["pooled"]["segment_ks_spread_status"] == "insufficient_comparable_segments"
    for segment in output["segments"]:
        assert segment["ks"] is None and segment["auc"] is None
        assert segment["unavailable_reasons"] == ["single_class"]


def test_mixed_available_and_single_class_groups_only_compare_valid_groups(tmp_path):
    labels = [0, 1, 0, 1, 0, 0]
    output = _evaluate(tmp_path, labels=labels, groups=["A"] * 4 + ["B"] * 2)
    rows = {row["segment"]: row for row in output["segments"]}
    assert rows["A"]["auc"] == pytest.approx(roc_auc_score(labels[:4], np.arange(4)))
    assert rows["B"]["ks"] is None
    assert output["pooled"]["comparable_segment_count"] == 1
    assert output["pooled"]["segment_ks_spread_status"] != "available"


def test_merged_group_still_below_floor_suppresses_metrics(tmp_path):
    output = _evaluate(tmp_path, labels=[0, 1, 0, 1], groups=["A", "B", "C", "D"], floor=5)
    assert len(output["segments"]) == 1
    merged = output["segments"][0]
    assert merged["segment"] == "__default__"
    assert merged["sample_count"] == 4
    assert merged["ks"] is None and merged["auc"] is None
    assert merged["unavailable_reasons"] == ["insufficient_samples"]
    assert output["pooled"]["ks"] is None


def test_missing_segment_and_two_real_groups_keep_distinct_valid_metrics(tmp_path):
    labels = [0, 1, 1, 0, 0, 1]
    output = _evaluate(tmp_path, labels=labels, groups=[None, None, "A", "A", "B", "B"])
    rows = {row["segment"]: row for row in output["segments"]}
    assert set(rows) == {"(missing)", "A", "B"}
    assert rows["(missing)"]["auc"] == pytest.approx(1.)
    assert rows["A"]["auc"] == pytest.approx(0.)
    assert rows["B"]["auc"] == pytest.approx(1.)
    assert output["pooled"]["comparable_segment_count"] == 3
    assert output["pooled"]["segment_ks_spread_status"] == "available"


def test_single_class_pooled_sample_is_explicitly_unavailable(tmp_path):
    output = _evaluate(tmp_path, labels=[1, 1, 1, 1], groups=["A"] * 4)
    assert output["pooled"]["metric_status"] == "unavailable"
    assert output["pooled"]["unavailable_reasons"] == ["single_class"]
    assert output["pooled"]["auc"] is None
