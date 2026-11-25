"""Exact-MOB hand calculations and authenticated, read-only source closure."""

import copy
import sqlite3
from types import SimpleNamespace

import pandas as pd
import pytest

from marvis.data.workspace import DataWorkspaceDraft
from marvis.data.errors import DataLayerError
from marvis.db_schema import connect
from marvis.domain import TaskCreate
from marvis.packs.labeling.suggestion_contracts import BadDefinitionRequest
from marvis.packs.labeling.suggestion_measurement import measure_bad_definition
from marvis.packs.labeling.suggestion_review import prepare_bad_definition, tool_reviewed_bad_definition
from marvis.plugins.manifest import ToolRef
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.plans import PlanRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.repositories.tasks import TaskRepository
from tests.test_modeling_pack import _runtime
from tests.test_orch_db import _finish_bound_step, _plan


def request_for(**overrides):
    return BadDefinitionRequest.model_validate({
        "source_plan_id": "plan-1", "source_step_id": "step-1", "source_output_ref": "metrics:step-1:v1",
        "workspace_revision": 0, "mob_col": "mob", "at_mob": 2, "roll_back_threshold": 0.4,
        "min_transitions": 2, "mob_source": "合成数据账龄，从放款月起算",
        "state_semantics": "first_good_remaining_delinquent_best_to_worst",
        "use_acknowledgement": "candidate_only_adoption_requires_confirmation", **overrides,
    })


ASSUMPTIONS = {"id_col": "id", "time_col": "mob", "status_col": "state", "states": ["好", "M1", "M2", "M3"],
               "balance_col": None}


def sample():
    # M1 at 2 -> 3: A cures (weight 3), B stays (weight 1). M2: C,D stay.
    # E has only MOB1/3 and must not be counted. F lacks an endpoint; G a status.
    return pd.DataFrame([
        ("A", 1, "M1", 1), ("A", 2, "M1", 3), ("A", 3, "好", 1),
        ("B", 2, "M1", 1), ("B", 3, "M1", 1),
        ("C", 2, "M2", 5), ("C", 3, "M2", 5),
        ("D", 2, "M2", 0), ("D", 3, "M2", 0),
        ("E", 1, "M1", 1), ("E", 3, "M1", 1),
        ("F", 2, "M1", 1), ("G", 2, "M2", 1), ("G", 3, None, 1),
    ], columns=["id", "mob", "state", "balance"])


@pytest.mark.parametrize("balance,rate,denom", [(None, 0.5, 2), ("balance", 0.75, 4)])
def test_exact_window_independent_hand_calculation(balance, rate, denom):
    result = measure_bad_definition(sample(), {**ASSUMPTIONS, "balance_col": balance}, request_for())
    assert result["matrix"][1] == [rate, 1 - rate, 0, 0]
    assert result["state_assessment"][1]["transition_count"] == 2
    assert result["state_assessment"][1]["weighted_denominator"] == denom
    assert result["suggestion"]["state"] == "M2"
    assert result["suggestion"]["transition_count"] == 2
    assert result["state_assessment"][3]["eligibility"] == "no_denominator"
    assert result["counts"]["paired_subjects"] == 4
    assert result["counts"]["missing_endpoint_subjects"] == 2
    assert result["counts"]["missing_status_subjects"] == 1
    assert result["counts"]["outside_window_rows"] == 2


@pytest.mark.parametrize("case", ["small", "zero", "equal", "empty", "missing_mob"])
def test_ineligible_rows_never_become_candidates(case):
    frame, assumptions, request = sample(), {**ASSUMPTIONS}, request_for()
    if case == "small":
        request = request_for(min_transitions=3)
    elif case == "zero":
        frame["balance"] = 0
        assumptions["balance_col"] = "balance"
    elif case == "equal":
        request = request_for(roll_back_threshold=0.)
    elif case == "empty":
        request = request_for(at_mob=9)
    else:
        frame["mob"] = float("nan")
    result = measure_bad_definition(frame, assumptions, request)
    assert result["suggestion"] is None
    if case == "small":
        assert result["state_assessment"][2]["eligibility"] == "insufficient_transitions"


@pytest.mark.parametrize("case", ["text_mob", "negative", "fraction", "infinite", "calendar", "duplicate", "unknown", "balance"])
def test_invalid_mob_and_state_rejected(case):
    frame, assumptions = sample(), {**ASSUMPTIONS}
    if case == "text_mob":
        frame["mob"] = frame["mob"].astype(str)
    elif case in {"negative", "fraction", "infinite", "calendar"}:
        frame["mob"] = frame["mob"].astype(float)
        frame.loc[0, "mob"] = {"negative": -1, "fraction": 1.5, "infinite": float("inf"), "calendar": 202602}[case]
    elif case == "duplicate":
        frame = pd.concat([frame, frame.iloc[:1]])
    elif case == "unknown":
        frame.loc[0, "state"] = "unknown"
    else:
        frame.loc[1, "balance"] = -1
        assumptions["balance_col"] = "balance"
    with pytest.raises(ValueError):
        measure_bad_definition(frame, assumptions, request_for())


@pytest.fixture
def source(tmp_path):
    runner, _, registry, _, settings, task = _runtime(tmp_path)
    (tmp_path / "source").mkdir()
    task = TaskRepository(settings.db_path).create_task(TaskCreate(
        model_name="坏定义候选合成样本", model_version="test", validator="qa", task_type="data_join", run_mode="manual",
        source_dir=str(tmp_path / "source"),
    ))
    path = tmp_path / "source" / "roll.parquet"
    sample().to_parquet(path, index=False)
    dataset = registry.register_existing(path, task_id=task.id, role="sample")
    inputs = {"dataset_id": dataset.id, **ASSUMPTIONS, "observation_semantics": "adjacent_observation"}
    inputs.pop("balance_col")
    # A genuine ToolRunner result, then the same immutable run/output binding as
    # the executor. The separate HTTP tests exercise the ordinary plan lifecycle.
    output = runner.invoke(ToolRef("strategy", "roll_rate_matrix"), inputs, task_id=task.id)
    assert output.ok, output.error
    plan = _plan()
    plan.task_id, plan.template_id = task.id, "strategy_roll_rate_analysis"
    plan.steps = plan.steps[:1]
    plan.steps[0].tool_ref = ToolRef("strategy", "roll_rate_matrix")
    plan.steps[0].inputs, plan.steps[0].post_checks = inputs, []
    repo = PlanRepository(settings.db_path)
    repo.create_plan(plan)
    output_ref = _finish_bound_step(repo, "step-1", inputs=inputs, output=output.output)
    request = request_for(source_output_ref=output_ref)
    return runner, registry, settings, task, dataset, repo, request, output.output


def test_bound_tool_preserves_data_workspace_and_business_context(source):
    runner, registry, settings, task, dataset, _, request, output = source
    original = registry.resolve_path(dataset.id).read_bytes()
    proposal = prepare_bad_definition(settings, task.id, request)
    result = runner.invoke(ToolRef("labeling", "suggest_bad_definition"), proposal["slots"], task_id=task.id)
    assert result.ok, result.error
    review = result.output["suggestion_context"]
    assert result.output["suggestion"]["state"] == "M2"
    assert review["measurement"]["matrix"][1] != output["matrix"][1]
    assert review["adoption"] == "not_applied" and review["declaration_status"] == "unverified"
    assert "不证明" in result.output["message"]
    assert registry.resolve_path(dataset.id).read_bytes() == original
    assert DataWorkspaceRepository(settings.db_path).get_or_default(task.id).revision == 0
    assert len(registry.list_for_task(task.id)) == 1


@pytest.mark.parametrize("damage", ["source", "artifact", "workspace", "output", "run", "step", "request", "matrix", "task"])
def test_review_drift_and_arbitrary_matrix_fail_closed(source, damage):
    runner, registry, settings, task, dataset, repo, request, output = source
    slots = copy.deepcopy(prepare_bad_definition(settings, task.id, request)["slots"])
    if damage == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif damage == "artifact":
        from pathlib import Path
        record = TaskArtifactRepository(settings.db_path).get_for_task(task.id, output["artifacts"][0]["artifact_id"])
        Path(record["path"]).write_text("changed")
    elif damage == "workspace":
        DataWorkspaceRepository(settings.db_path).save(task.id, DataWorkspaceDraft(page="history"), expected_revision=0)
    elif damage in {"output", "run", "step"}:
        with connect(settings.db_path) as conn:
            if damage == "output":
                conn.execute("UPDATE plan_steps SET output_ref = 'metrics:step-1:v2' WHERE id = 'step-1'")
            elif damage == "run":
                with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                    conn.execute("UPDATE plan_step_runs SET status = 'failed' WHERE step_id = 'step-1'")
                return
            else:
                conn.execute("UPDATE plan_steps SET status = 'pending' WHERE id = 'step-1'")
    elif damage == "request":
        slots["suggestion_review"]["request"]["min_transitions"] = 100
    elif damage == "matrix":
        slots["matrix"] = [[1, 0], [0, 1]]
    else:
        slots["suggestion_review"]["task_id"] = "another-task"
    result = runner.invoke(ToolRef("labeling", "suggest_bad_definition"), slots, task_id=task.id)
    assert not result.ok


def test_mid_computation_source_change_is_detected(source, monkeypatch):
    _, registry, settings, task, dataset, _, request, _ = source
    proposal = prepare_bad_definition(settings, task.id, request)
    import marvis.packs.labeling.suggestion_review as module
    original = module.measure_bad_definition

    def change(*args):
        result = original(*args)
        registry.resolve_path(dataset.id).write_bytes(b"changed during measurement")
        return result

    monkeypatch.setattr(module, "measure_bad_definition", change)
    with pytest.raises((ValueError, OSError, DataLayerError)):
        tool_reviewed_bad_definition(proposal["slots"], SimpleNamespace(task_id=task.id, workspace=settings.workspace,
                                                                     datasets_root=settings.datasets_dir))


def test_another_actual_task_cannot_reference_source_plan(source):
    _, _, settings, task, _, _, request, _ = source
    other = TaskRepository(settings.db_path).create_task(TaskCreate(
        model_name="另一个任务", model_version="test", validator="qa", task_type="data_join", source_dir=task.source_dir,
    ))
    with pytest.raises(ValueError, match="不属于当前任务"):
        prepare_bad_definition(settings, other.id, request)


def test_balance_overflow_cannot_select_nan_rollback():
    frame = sample()
    frame["balance"] = 1e308
    with pytest.raises(ValueError, match="超出可表示范围"):
        measure_bad_definition(frame, {**ASSUMPTIONS, "balance_col": "balance"}, request_for())
