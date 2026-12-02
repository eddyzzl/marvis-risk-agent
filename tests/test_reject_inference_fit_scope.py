import numpy as np
import pandas as pd
import pytest

from marvis.data.errors import ScoreDirectionConflictError
from marvis.db import PluginRepository, TaskRepository
from marvis.domain import TaskCreate
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.reject_inference import SAMPLE_WEIGHT_COL, reject_inference
from marvis.plugins.manifest import ToolRef
from tests.test_modeling_pack import _runtime


def _source(holdout_bad):
    # Train is 25% bad. Holdouts have the same score grid but different labels.
    partitions = ["development"] * 40 + ["validation"] * 20 + ["out_of_time"] * 20
    return pd.DataFrame({
        "row": range(88),
        "split": partitions + ["development"] * 4 + ["validation"] * 2 + ["out_of_time"] * 2,
        "score": list(range(40)) + list(range(0, 40, 2)) * 2 + [4, 12, 32, 39, 31, 38, 37, 36],
        "approved": [1] * 80 + [0] * 8,
        "bad": [0] * 30 + [1] * 10 + [holdout_bad] * 40 + [None] * 8,
    })


@pytest.mark.parametrize("method,override", [
    ("parceling", None), ("fuzzy_augmentation", None), ("fuzzy_augmentation", .6),
])
def test_toolrunner_fit_does_not_depend_on_holdout_labels(tmp_path, method, override):
    runner, _, registry, backend, settings, task = _runtime(tmp_path)
    results = []
    for holdout_bad in (0, 1):
        source = _source(holdout_bad)
        path = tmp_path / f"input-{holdout_bad}.parquet"
        source.to_parquet(path, index=False)
        dataset = registry.register_existing(path, task_id=task.id, role="modeling_sample")
        result = runner.invoke(ToolRef("modeling", "reject_inference"), {
            "dataset_id": dataset.id, "target_col": "bad", "decision_col": "approved",
            "score_col": "score", "method": method,
            **({"reject_bad_rate": override} if override is not None else {}),
        }, task_id=task.id)
        assert result.ok, result.error
        output = result.output
        derived = backend.read_frame(registry.resolve_path(output["result_dataset_id"]))
        audits = PluginRepository(settings.db_path).list_audit(kind="modeling.reject_inference.created")
        audit = next(row["detail"] for row in audits if row["target_ref"] == output["result_dataset_id"])
        pd.testing.assert_series_equal(
            derived.groupby("row").split.first(), source.set_index("row").split,
        )
        assert derived.loc[~derived.is_inferred, output["target_col"]].tolist() == source.bad.iloc[:80].tolist()
        results.append((output["diagnostics"], derived.loc[derived.is_inferred].reset_index(drop=True), audit))
    rates = [d["accepted_bad_rate"] for d, _, _ in results]
    assert rates == [.25, .25]
    for diagnostics, inferred, audit in results:
        assert audit["parameter_fit"] == diagnostics["parameter_fit"] == {
            "schema_version": "reject-inference.training-partition.v1", "split_col": "split",
            "train_value": "development", "observed_approved_rows": 40,
        }
        assert diagnostics["reject_bad_rate_assumption"] == (.375 if override is None else override)
        assert diagnostics["direction_diagnostics"]["n"] == 40
        if method == "parceling":
            # The four rejected train rows get round(.375 * 4) = 2 bad labels.
            assert inferred.loc[inferred.split.eq("development"), "__reject_inference_target__"].tolist() == [0, 0, 1, 1]
        else:
            # In the training grid scores 32 and 39 only share bins with bad observed labels.
            weights = inferred.loc[inferred["__reject_inference_target__"].eq(1)].set_index("row")
            assert weights.loc[[82, 83], "__reject_inference_weight__"].tolist() == [1., 1.]
            assert np.isclose(inferred.groupby("row")["__reject_inference_weight__"].sum(), 1.).all()
    pd.testing.assert_frame_equal(results[0][1], results[1][1])


@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
def test_holdout_rejected_scores_and_population_cannot_change_training_output(method):
    frame = _source(0)
    holdout_reject = frame.approved.eq(0) & frame.split.ne("development")
    enlarged = pd.concat([frame, frame.loc[holdout_reject]], ignore_index=True)
    # Change the rank and count of high-risk holdout rejects, and shrink the score
    # range of the observed holdouts. Neither is a training population input.
    enlarged.loc[enlarged.approved.eq(0) & enlarged.split.ne("development"), "score"] = 1_000
    enlarged.loc[enlarged.approved.eq(1) & enlarged.split.ne("development"), "score"] = -1_000
    outputs = []
    for source in (frame, enlarged):
        result = reject_inference(source, split_col="split", target_col="bad", decision_col="approved",
                                  method=method, score_col="score", reject_weight=.8)
        train = result.frame.loc[result.frame.split.eq("development") & result.frame.is_inferred]
        assert np.isclose(train.groupby("row")[SAMPLE_WEIGHT_COL].sum(), .8).all()
        outputs.append(train.reset_index(drop=True))
    pd.testing.assert_frame_equal(*outputs)


def test_direction_conflict_uses_only_development_even_if_holdout_overwhelms_it():
    frame = _source(0)
    frame.loc[frame.split.eq("development") & frame.approved.eq(1), "bad"] = [1] * 10 + [0] * 30
    holdout = frame.loc[frame.split.eq("validation") & frame.approved.eq(1)].copy()
    holdout["bad"] = holdout.score.ge(20).astype(int)
    source = pd.concat([frame, *[holdout] * 12], ignore_index=True)
    params = {"target_col": "bad", "decision_col": "approved", "score_col": "score"}
    assert reject_inference(source, **params).diagnostics["direction_diagnostics"]["status"] == "consistent"
    with pytest.raises(ScoreDirectionConflictError) as exc:
        reject_inference(source, split_col="split", **params)
    assert exc.value.n_labeled == 40
    confirmed = reject_inference(source, split_col="split", **params, confirm_direction_conflict=True)
    assert confirmed.diagnostics["direction_diagnostics"]["status"] == "conflict"


@pytest.mark.parametrize("partition,override", [
    ("oot", None), ("oot", .4), ("undeclared", None), (None, None),
])
def test_no_declared_training_support_cannot_fall_back_to_holdout(partition, override):
    source = pd.DataFrame({"split": [partition, partition, "train"], "bad": [0, 1, None], "approved": [1, 1, 0]})
    with pytest.raises(ModelingError, match="训练分区缺少|未知|空值"):
        reject_inference(source, target_col="bad", decision_col="approved", split_col="split", reject_bad_rate=override)


def test_registered_custom_partition_column_is_required_by_compatibility_tool(tmp_path):
    runner, _, registry, _, settings, _ = _runtime(tmp_path)
    task = TaskRepository(settings.db_path).create_task(TaskCreate(
        model_name="fit-scope", model_version="test", validator="qa", source_dir=str(tmp_path),
        split_col="cohort",
    ))
    for has_column in (True, False):
        source = _source(1).rename(columns={"split": "cohort"})
        if not has_column:
            source = source.drop(columns="cohort")
        path = tmp_path / f"cohort-{has_column}.parquet"
        source.to_parquet(path, index=False)
        dataset = registry.register_existing(path, task_id=task.id, role="modeling_sample")
        original = registry.list_for_task(task.id)
        result = runner.invoke(ToolRef("modeling", "reject_inference"), {
            "dataset_id": dataset.id, "target_col": "bad", "decision_col": "approved",
        }, task_id=task.id)
        if has_column:
            assert result.ok, result.error
            assert result.output["diagnostics"]["parameter_fit"]["split_col"] == "cohort"
            assert result.output["diagnostics"]["reject_bad_rate_assumption"] == .375
        else:
            assert not result.ok
            assert "切分列不存在" in str(result.error)
            assert registry.list_for_task(task.id) == original


def test_training_only_and_unpartitioned_inputs_keep_full_population_when_appropriate():
    source = _source(1).loc[lambda x: x.split.eq("development")]
    params = {"target_col": "bad", "decision_col": "approved", "score_col": "score",
              "method": "fuzzy_augmentation", "reject_weight": .7}
    partitioned = reject_inference(source, split_col="split", **params)
    legacy = reject_inference(source.drop(columns="split"), **params)
    pd.testing.assert_frame_equal(partitioned.frame.drop(columns="split"), legacy.frame)
    assert partitioned.diagnostics["parameter_fit"]["observed_approved_rows"] == 40
    assert "parameter_fit" not in legacy.diagnostics
    assert legacy.diagnostics["accepted_bad_rate"] == .25


def test_explicit_fuzzy_rate_survives_zero_bad_training_support():
    source = _source(1)
    source.loc[source.approved.eq(1) & source.split.eq("development"), "bad"] = 0
    result = reject_inference(source, split_col="split", method="fuzzy_augmentation",
                              target_col="bad", decision_col="approved", score_col="score",
                              reject_bad_rate=.6, reject_weight=.8)
    inferred = result.frame.loc[result.frame.is_inferred]
    bad = inferred.loc[inferred["__reject_inference_target__"].eq(1)]
    assert result.diagnostics["fuzzy_rate_fallback"] == "external_rate_without_observed_training_bads"
    assert len(bad) == 8
    assert bad[SAMPLE_WEIGHT_COL].tolist() == pytest.approx([.48] * 8)
