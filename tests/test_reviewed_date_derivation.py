"""Explicit dates, immutable child data and exact saved-parameter replay."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name
import copy
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marvis.data.preprocessing_evidence import load_preprocessing_state
from marvis.data.workspace import DataWorkspaceDraft
from marvis.feature.date_contracts import DateDerivationRequest
from marvis.feature.derive import derive_date_features
from marvis.feature.errors import FeatureError
from marvis.feature.preprocessing import apply_preprocessing_steps
from marvis.feature.preprocessing_review import prepare_preprocessing
from marvis.packs.feature import tools
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from tests.test_reviewed_preprocessing import scenario, planned  # noqa: F401


def recipe(**changes):
    return {"kind": "datediff", "col": "date", "output_col": "elapsed", "date_format": "%Y-%m-%d",
            "invalid_dates": "reject", "anchor_kind": "literal", "anchor": "2024-03-01", "unit": "days", **changes}


def request_for(dataset, recipes=None):
    return DateDerivationRequest.model_validate({"dataset_id": dataset.id, "content_hash": dataset.content_hash,
        "workspace_revision": 0, "transform": {"operation": "derive_date_features", "recipe": recipes or [recipe()]},
        "time_use_declaration": "合成日期，仅验证日期衍生"})


def test_explicit_calendar_and_signed_average_months():
    frame = pd.DataFrame({"date": ["2024-02-29", "2024-03-01", "2024-03-31", None]})
    counts = []
    items = [recipe(), recipe(unit="months", output_col="months"),
             {k: v for k, v in recipe(kind="month", output_col="calendar").items() if k not in {"anchor_kind", "anchor", "unit"}},
             {k: v for k, v in recipe(kind="tenure_months", output_col="duration").items() if k != "unit"}]
    result, names = derive_date_features(frame, items, diagnostics=counts)
    assert names == ["elapsed", "months", "calendar", "duration"]
    np.testing.assert_array_equal(result.elapsed, [-1., 0., 30., np.nan])
    np.testing.assert_array_equal(result.months, [-1., 0., 0., np.nan])
    np.testing.assert_array_equal(result.duration, result.months)
    np.testing.assert_array_equal(result.calendar, [2., 3., 3., np.nan])
    pd.testing.assert_series_equal(result.date, frame.date)
    assert counts[0] == {"output_col": "elapsed", "input": {"original_missing": 1, "parse_failures": 0, "valid_dates": 3},
                         "anchor": {"original_missing": 0, "parse_failures": 0, "valid_dates": 4}, "negative_values": 1}


@pytest.mark.parametrize("bad", ["2024-2-29", " 2024-02-29", "2024-02-30", "2024-02-29 00:00", "03/01/2024", "", 1709251200])
def test_no_guessing_trimming_or_numeric_timestamps(bad):
    frame = pd.DataFrame({"date": [bad, None]})
    with pytest.raises(FeatureError, match="1 个"):
        derive_date_features(frame, [recipe()])
    counts = []
    output, _ = derive_date_features(frame, [recipe(invalid_dates="missing")], diagnostics=counts)
    assert output.elapsed.isna().all()
    assert counts[0]["input"] == {"original_missing": 1, "parse_failures": 1, "valid_dates": 0}


def test_reference_column_uses_independent_format_and_policy():
    frame = pd.DataFrame({"date": ["2024-02-29", "2024-03-01"], "ref": ["28/02/2024", "invalid"]})
    counts = []
    output, _ = derive_date_features(frame, [recipe(anchor_kind="column", anchor="ref", anchor_format="%d/%m/%Y",
                                                   anchor_invalid_dates="missing")], diagnostics=counts)
    np.testing.assert_array_equal(output.elapsed, [1., np.nan])
    assert counts[0]["anchor"]["parse_failures"] == 1


def test_literal_reference_cannot_be_mistaken_for_column_or_target():
    from marvis.feature.derived_preprocessing import derive_with_parameters
    frame = pd.DataFrame({"date": ["2024-03-02"], "2024-03-01": ["2000-01-01"]})
    output, _, steps, _ = derive_with_parameters(frame, [recipe()], dataset_id="synthetic", target_col="2024-03-01")
    assert output.elapsed.tolist() == [1.]
    assert steps[0]["columns"] == ["date"]


def test_native_dates_and_timezone_mismatch():
    frame = pd.DataFrame({"date": pd.to_datetime(["2024-03-02", None])})
    result, _ = derive_date_features(frame, [recipe(date_format="native")])
    np.testing.assert_array_equal(result.elapsed, [1., np.nan])
    frame["date"] = frame.date.dt.tz_localize("UTC")
    with pytest.raises(FeatureError, match="时区不同"):
        derive_date_features(frame, [recipe(date_format="native")])
    frame["ref"] = pd.to_datetime(["2024-03-01", "2024-03-01"], utc=True)
    result, _ = derive_date_features(frame, [recipe(date_format="native", anchor_kind="column", anchor="ref",
                                                   anchor_format="native", anchor_invalid_dates="reject")])
    np.testing.assert_array_equal(result.elapsed, [1., np.nan])


@pytest.mark.parametrize("items", [[recipe(output_col="date")], [recipe(), recipe()],
    [recipe(anchor="not-a-date")], [recipe(date_format="%m-%d")]])
def test_conflicts_invalid_reference_and_incomplete_formats(items):
    with pytest.raises(FeatureError):
        derive_date_features(pd.DataFrame({"date": ["2024-03-01"]}), items)


def test_real_template_registers_replayable_nonactive_child(scenario):
    runner, registry, settings, _, register = scenario
    frame = pd.DataFrame({"date": ["2024-02-29", "2024-03-31", None], "y": [1, 0, 1]})
    dataset = register(frame, "dates")
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    before = registry.resolve_path(dataset.id).read_bytes()
    request = request_for(dataset)
    step = planned(runner, prepare_preprocessing(settings, "task-feature", request))
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert result.ok, result.error
    assert result.output["date_diagnostics"][0]["negative_values"] == 1
    output_id = result.output["result_dataset_id"]
    state = load_preprocessing_state(registry, output_id)
    assert state.assurance == "row_local"
    output = registry.read_authenticated_parquet_snapshot(output_id, preserve_integer_values=True)
    pd.testing.assert_frame_equal(output[frame.columns], frame)
    pd.testing.assert_frame_equal(apply_preprocessing_steps(frame, state.steps), output)
    assert registry.resolve_path(dataset.id).read_bytes() == before
    assert DataWorkspaceRepository(settings.db_path).get_or_default("task-feature").active_dataset_id is None
    receipt = TaskArtifactRepository(settings.db_path).get_for_task("task-feature", state.artifact_id)
    assert receipt["provenance"]["review"]["request"] == request.model_dump(exclude_none=True)


@pytest.mark.parametrize("change", ["source", "workspace", "recipe", "task"])
def test_review_changes_reject_without_child(scenario, change):
    runner, registry, settings, _, register = scenario
    dataset = register(pd.DataFrame({"date": ["2024-03-01"]}), "dates")
    step = planned(runner, prepare_preprocessing(settings, "task-feature", request_for(dataset)))
    if change == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif change == "workspace":
        DataWorkspaceRepository(settings.db_path).save("task-feature", DataWorkspaceDraft(page="history"), expected_revision=0)
    elif change == "recipe":
        step.inputs["recipe"][0]["anchor"] = "2020-01-01"
    else:
        step.inputs["preprocessing_review"]["task_id"] = "foreign"
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert not result.ok
    assert len(registry.list_for_task("task-feature")) == 1


def test_source_changes_at_publication_roll_back(scenario, monkeypatch):
    _, registry, settings, _, register = scenario
    dataset = register(pd.DataFrame({"date": ["2024-03-01"]}), "dates")
    inputs = copy.deepcopy(prepare_preprocessing(settings, "task-feature", request_for(dataset))["slots"])
    original = tools._register_frame
    def mutate(*args, **kwargs):
        DataWorkspaceRepository(settings.db_path).save("task-feature", DataWorkspaceDraft(page="history"), expected_revision=0)
        return original(*args, **kwargs)
    monkeypatch.setattr(tools, "_register_frame", mutate)
    ctx = SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir, task_id="task-feature", seed=0)
    with pytest.raises(FeatureError, match="版本已变化"):
        tools.tool_derive_date_features(inputs, ctx)
    assert len(registry.list_for_task("task-feature")) == 1
    assert not TaskArtifactRepository(settings.db_path).list_for_task("task-feature")
    assert not list((settings.datasets_dir / "task-feature" / "feature").glob("*"))


def test_parameter_export_failure_rolls_back_dataset_and_both_parameter_files(scenario, monkeypatch):
    _, registry, settings, _, register = scenario
    dataset = register(pd.DataFrame({"date": ["2024-03-01"]}), "dates")
    inputs = prepare_preprocessing(settings, "task-feature", request_for(dataset))["slots"]
    original = TaskArtifactRepository.register_on_connection
    def fail_export(self, conn, **kwargs):
        if kwargs.get("kind") == "date_derivation_parameters":
            raise OSError("synthetic parameter export failure")
        return original(self, conn, **kwargs)
    monkeypatch.setattr(TaskArtifactRepository, "register_on_connection", fail_export)
    ctx = SimpleNamespace(workspace=settings.workspace, datasets_root=settings.datasets_dir, task_id="task-feature", seed=0)
    with pytest.raises(OSError, match="synthetic"):
        tools.tool_derive_date_features(inputs, ctx)
    assert len(registry.list_for_task("task-feature")) == 1
    assert not TaskArtifactRepository(settings.db_path).list_for_task("task-feature")
    assert not list((settings.datasets_dir / "task-feature" / "feature").glob("*"))
    assert not list((settings.tasks_dir / "task-feature" / "feature").glob("*"))


def test_all_missing_input_with_aware_reference_stays_missing():
    frame = pd.DataFrame({"date": [None], "ref": pd.to_datetime(["2024-03-01"], utc=True)})
    out, _ = derive_date_features(frame, [recipe(anchor_kind="column", anchor="ref", anchor_format="native", anchor_invalid_dates="reject")])
    assert out.elapsed.isna().all()


def test_mixed_timezone_and_unrepresentable_difference_are_rejected():
    frame = pd.DataFrame({"date": ["2024-03-01 00:00:00+0000", "2024-03-01 00:00:00+0800"]})
    with pytest.raises(FeatureError, match="时区混用"):
        derive_date_features(frame, [recipe(date_format="%Y-%m-%d %H:%M:%S%z", invalid_dates="missing")])
    with pytest.raises(FeatureError, match="无损表示"):
        derive_date_features(pd.DataFrame({"date": ["2200-01-01"]}), [recipe(anchor="1700-01-01")])


def test_custom_date_output_preserves_known_future_input_boundary(tmp_path):
    from tests.test_fitted_input_time import scenario as time_scenario
    from tests.test_data_time_contracts import contracts, spec
    from marvis.data.asof_join import AsOfJoinEngine
    from marvis.data.time_contracts import DatasetTimeContract
    from marvis.data.fitted_input_time import validate_fitted_input_time
    from marvis.settings import build_settings
    runner, registry, repo, _, sources = time_scenario(tmp_path)
    bound = [DatasetTimeContract.model_validate({**definition.model_dump(), "dataset_id": source.id, "content_hash": source.content_hash})
             for definition, source in zip(contracts(), sources, strict=True)]
    joined = AsOfJoinEngine(registry, TaskArtifactRepository(repo.db_path), workspace_root=registry.datasets_root.parent).execute(
        task_id="task-feature", decision_contract=bound[0], feature_contract=bound[1],
        spec=spec(feature_columns=("event",), feature_prefix="dated__"))
    settings = build_settings(tmp_path / "workspace")
    request = request_for(joined.dataset, [recipe(col="dated__event", date_format="%Y-%m-%dT%H:%M:%SZ", output_col="custom_days")])
    step = planned(runner, prepare_preprocessing(settings, "task-feature", request))
    result = runner.invoke(step.tool_ref, step.inputs, task_id="task-feature")
    assert result.ok, result.error
    child = result.output["result_dataset_id"]
    frame = registry.read_authenticated_parquet_snapshot(child)
    train = frame.split.eq("train").to_numpy(dtype=bool)
    with pytest.raises(FeatureError, match="fitted input is available after evaluation decision"):
        validate_fitted_input_time(registry, child, ["custom_days"], fit_mask=train, evaluation_mask=~train)
