from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.db import PlanRepository, TaskRepository, connect, init_db
from marvis.domain import TaskCreate
from marvis.orchestrator.contracts import (
    AgentStatus,
    Plan,
    PlanStatus,
    PlanStep,
    StepStatus,
    SubAgent,
)
from marvis.routers.plans import router
from marvis.plugins.manifest import GovernancePolicy, ToolRef
from marvis.state_machine import ConflictError
from marvis.repositories.tasks import _task_record_from_create


_STRATEGY_SAMPLE_DESIGN_REF = {
    "artifact_id": "a" * 64,
    "artifact_content_hash": "b" * 64,
    "sample_design_id": "strategy-sample-design-" + "c" * 24,
    "sample_design_content_hash": "d" * 64,
    "partition": "development",
}


def _confirmation_snapshot(client: TestClient, plan_id: str, step_id: str | None = None) -> dict:
    plan = client.get(f"/api/plans/{plan_id}").json()["plan"]
    if step_id is None:
        return dict(plan["confirmation_snapshot"])
    step = next(item for item in plan["steps"] if item["id"] == step_id)
    return dict(step["confirmation_snapshot"])


class FakeIntentRouter:
    def __init__(self, kind="template"):
        self.kind = kind

    def route(self, _goal, task_context):
        return SimpleNamespace(
            kind=self.kind,
            template_id="sample_echo" if self.kind == "template" else None,
            slots={"message": task_context.get("message", "hi")},
        )


class FakePlanner:
    def __init__(self):
        self.generated = []
        self.from_template_calls = []

    def from_template(self, template, slots, task_id, *, autonomy=None):
        self.from_template_calls.append((template.id, slots, task_id, autonomy))
        return _plan(task_id=task_id, autonomy=autonomy or 1)

    def generate(
        self,
        goal,
        task_id,
        *,
        memory_context,
        task_context,
        tier=None,
        novel_mode="plan_ahead",
    ):
        self.generated.append((goal, task_id, memory_context, task_context, tier, novel_mode))
        return _plan(task_id=task_id, source="generated", template_id=None)


class HandcraftedStrategyPlanner(FakePlanner):
    def generate(
        self,
        goal,
        task_id,
        *,
        memory_context,
        task_context,
        tier=None,
        novel_mode="plan_ahead",
    ):
        self.generated.append((goal, task_id, memory_context, task_context, tier, novel_mode))
        return Plan(
            id="novel-strategy-plan",
            task_id=task_id,
            goal=goal,
            source="generated",
            template_id=None,
            steps=[
                PlanStep(
                    id="novel-adopt-step",
                    plan_id="novel-strategy-plan",
                    index=0,
                    title="Adopt strategy without a governed template",
                    tool_ref=ToolRef("strategy", "adopt_strategy"),
                    inputs={
                        "strategy_id": "strategy-1",
                        "backtest_id": "backtest-1",
                        "adoption_reason": "generated default",
                    },
                    depends_on=[],
                    post_checks=[],
                )
            ],
            autonomy_level=1,
        )


class HandcraftedStrategyGrantPlanner(FakePlanner):
    def __init__(self, *, source="generated", template_id=None):
        super().__init__()
        self.source = source
        self.template_id = template_id

    def generate(
        self,
        goal,
        task_id,
        *,
        memory_context,
        task_context,
        tier=None,
        novel_mode="plan_ahead",
    ):
        self.generated.append((goal, task_id, memory_context, task_context, tier, novel_mode))
        return Plan(
            id="novel-strategy-grant-plan",
            task_id=task_id,
            goal=goal,
            source=self.source,
            template_id=self.template_id,
            steps=[
                PlanStep(
                    id="novel-strategy-grant-step",
                    plan_id="novel-strategy-grant-plan",
                    index=0,
                    title="Delegate strategy adoption",
                    tool_ref=ToolRef("_sample", "echo"),
                    inputs={"message": "delegate"},
                    depends_on=[],
                    post_checks=[],
                    sub_agent_scope="Adopt the generated strategy",
                    granted_tools=[ToolRef("strategy", "adopt_strategy")],
                )
            ],
            autonomy_level=1,
        )


class FakeValidator:
    def __init__(self, problems=None):
        self.problems = problems or []

    def validate(self, _plan):
        return list(self.problems)


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def run(self, plan_id):
        self.calls.append(plan_id)
        return SimpleNamespace(status=PlanStatus.DONE)


class FakeHookDispatcher:
    def __init__(self):
        self.calls = []

    def dispatch(self, event, payload, *, task_id):
        self.calls.append((event, payload, task_id))
        return []


def _client(tmp_path, *, validator=None, intent=None, planner=None):
    db_path = tmp_path / "app.sqlite"
    init_db(db_path)
    # Assign the fixture id before INSERT so task-pulse FK rows retain identity.
    with patch("marvis.repositories.tasks._task_record_from_create",
               side_effect=lambda payload: replace(_task_record_from_create(payload), id="task-1")):
        TaskRepository(db_path).create_task(
            TaskCreate(
                model_name="test",
                model_version="v1",
                validator="qa",
                source_dir=str(tmp_path),
            )
        )
    app = FastAPI()
    app.include_router(router)
    app.state.plan_repo = PlanRepository(db_path)
    app.state.intent_router = intent or FakeIntentRouter()
    app.state.planner = planner or FakePlanner()
    app.state.plan_validator = validator or FakeValidator()
    app.state.plan_executor = FakeExecutor()
    return TestClient(app)


def _plan(
    *,
    plan_id="plan-1",
    task_id="task-1",
    status=PlanStatus.DRAFT,
    autonomy=1,
    source="template",
    template_id="sample_echo",
):
    return Plan(
        id=plan_id,
        task_id=task_id,
        goal="finish",
        source=source,
        template_id=template_id,
        steps=[
            PlanStep(
                id="step-1",
                plan_id=plan_id,
                index=0,
                title="Echo",
                tool_ref=ToolRef("_sample", "echo"),
                inputs={"message": "hi"},
                depends_on=[],
                post_checks=[],
            )
        ],
        autonomy_level=autonomy,
        status=status,
    )


def test_create_plan_endpoint_routes_template_and_persists_validated_plan(tmp_path):
    from marvis.orchestrator.templates import load_builtin_templates

    load_builtin_templates()
    client = _client(tmp_path)

    response = client.post(
        "/api/tasks/task-1/plans",
        json={"goal": "echo", "autonomy_level": 2, "slots": {"message": "hello"}},
    )

    assert response.status_code == 201
    payload = response.json()["plan"]
    assert payload["status"] == "validated"
    assert payload["autonomy_level"] == 2
    assert client.app.state.plan_repo.load_plan("plan-1").status == PlanStatus.VALIDATED


def test_create_plan_endpoint_returns_validator_problems(tmp_path):
    from marvis.orchestrator.templates import load_builtin_templates

    load_builtin_templates()
    client = _client(tmp_path, validator=FakeValidator(["missing tool"]))

    response = client.post("/api/tasks/task-1/plans", json={"goal": "echo"})

    assert response.status_code == 422
    assert response.json()["detail"] == {"problems": ["missing tool"]}


def test_create_plan_endpoint_uses_generated_path_for_novel_goal(tmp_path):
    client = _client(tmp_path, intent=FakeIntentRouter(kind="novel"))

    response = client.post("/api/tasks/task-1/plans", json={"goal": "custom analysis"})

    assert response.status_code == 201
    assert response.json()["plan"]["source"] == "generated"
    assert client.app.state.planner.generated


def test_create_plan_endpoint_passes_capability_tier_and_novel_mode(tmp_path):
    client = _client(tmp_path, intent=FakeIntentRouter(kind="novel"))

    response = client.post(
        "/api/tasks/task-1/plans",
        json={
            "goal": "custom analysis",
            "tier": "autonomous",
            "novel_mode": "explore",
        },
    )

    assert response.status_code == 201
    call = client.app.state.planner.generated[0]
    assert call[4].name == "autonomous"
    assert call[5] == "explore"


def test_create_plan_endpoint_rejects_handcrafted_novel_strategy_plan_without_persisting(
    tmp_path,
):
    client = _client(
        tmp_path,
        intent=FakeIntentRouter(kind="novel"),
        planner=HandcraftedStrategyPlanner(),
    )

    response = client.post(
        "/api/tasks/task-1/plans",
        json={"goal": "invent and adopt a new strategy workflow"},
    )

    assert response.status_code == 422, response.text
    assert response.json()["detail"] == {
        "code": "strategy_plan_entry_not_allowed",
        "message": "generic plan creation only accepts governed built-in strategy templates",
        "plan_source": "generated",
        "template_id": None,
        "strategy_tools": ["adopt_strategy"],
        "allowed_template_ids": [
            "rule_strategy",
            "strategy_analysis",
            "strategy_development",
            "strategy_limit_pricing_analysis",
            "strategy_monitoring",
            "strategy_profit_analysis",
            "strategy_roll_rate_analysis",
        ],
    }
    assert client.app.state.plan_repo.list_plans_for_task("task-1") == []
    assert _job_statuses(client.app.state.plan_repo.db_path) == ["failed"]


def test_create_plan_endpoint_rejects_novel_plan_with_strategy_tool_grant(tmp_path):
    client = _client(
        tmp_path,
        intent=FakeIntentRouter(kind="novel"),
        planner=HandcraftedStrategyGrantPlanner(),
    )

    response = client.post(
        "/api/tasks/task-1/plans",
        json={"goal": "delegate strategy adoption to a sub-agent"},
    )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "strategy_plan_entry_not_allowed"
    assert detail["plan_source"] == "generated"
    assert detail["template_id"] is None
    assert detail["strategy_tools"] == ["adopt_strategy"]
    assert client.app.state.plan_repo.list_plans_for_task("task-1") == []
    assert _job_statuses(client.app.state.plan_repo.db_path) == ["failed"]


def test_trusted_strategy_template_cannot_hide_adoption_in_tool_grant(tmp_path):
    client = _client(
        tmp_path,
        intent=FakeIntentRouter(kind="novel"),
        planner=HandcraftedStrategyGrantPlanner(
            source="template",
            template_id="strategy_analysis",
        ),
    )

    response = client.post(
        "/api/tasks/task-1/plans",
        json={"goal": "forge a trusted strategy template label"},
    )

    assert response.status_code == 422, response.text
    assert response.json()["detail"] == {
        "code": "strategy_adoption_confirmation_required",
        "message": "strategy adoption must remain behind an explicit confirmation gate",
        "template_id": "strategy_analysis",
        "step_ids": ["novel-strategy-grant-step"],
    }
    assert client.app.state.plan_repo.list_plans_for_task("task-1") == []
    assert _job_statuses(client.app.state.plan_repo.db_path) == ["failed"]


def test_capability_tiers_endpoint_lists_defaults(tmp_path):
    client = _client(tmp_path)

    response = client.get("/api/capability-tiers")

    assert response.status_code == 200
    payload = response.json()
    assert payload["default"] == "balanced"
    assert {tier["name"] for tier in payload["tiers"]} == {
        "conservative",
        "balanced",
        "autonomous",
    }


def test_step_output_endpoint_returns_stored_structured_output(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    repo.create_plan(_plan(status=PlanStatus.VALIDATED))
    plan = repo.load_plan("plan-1")
    step = plan.steps[0]
    step.status = StepStatus.RUNNING
    repo.update_step(step)
    run_id = repo.start_step_run(
        plan_id=plan.id,
        step_id=step.id,
        tool_ref=step.tool_ref.label(),
        inputs=step.inputs,
    )
    step.status = StepStatus.CHECKING
    repo.update_step(step)
    step.output_ref = repo.store_step_output(
        step.id,
        {"auc": 0.74, "notes": ["ok"]},
        evidence={"step_run_id": run_id},
    )
    repo.finish_step_run(
        run_id,
        status="succeeded",
        output_ref=step.output_ref,
    )
    step.status = StepStatus.DONE
    repo.update_step(step)
    # An unbound later cache row must not become a user-visible result.
    repo.store_step_output("step-1", {"auc": 0.81, "notes": ["new"]})

    response = client.get("/api/step-outputs/step-1")
    versioned = client.get("/api/step-outputs/step-1:v1")
    unbound = client.get("/api/step-outputs/step-1:v2")
    missing = client.get("/api/step-outputs/missing-step")

    assert response.status_code == 200
    assert response.json() == {"auc": 0.74, "notes": ["ok"]}
    assert versioned.status_code == 200
    assert versioned.json() == {"auc": 0.74, "notes": ["ok"]}
    assert unbound.status_code == 404
    assert missing.status_code == 404


def test_get_plan_payload_includes_sub_agents_for_v2_panel(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    repo.create_plan(_plan(status=PlanStatus.RUNNING))
    repo.upsert_sub_agent(
        SubAgent(
            id="sub-1",
            parent_task_id="task-1",
            parent_step_id="step-1",
            scope="Review join",
            granted_tools=[ToolRef("_sample", "echo")],
            context_budget=8192,
            status=AgentStatus.RETURNED,
            result_ref="artifact:summary",
        )
    )

    response = client.get("/api/plans/plan-1")

    assert response.status_code == 200
    assert response.json()["plan"]["sub_agents"] == [
        {
            "id": "sub-1",
            "parent_task_id": "task-1",
            "parent_step_id": "step-1",
            "scope": "Review join",
            "granted_tools": [{"plugin": "_sample", "tool": "echo", "version": ""}],
            "context_budget": 8192,
            "status": "returned",
            "result_ref": "artifact:summary",
        }
    ]


def test_plan_confirm_run_step_confirm_and_cancel_endpoints(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.VALIDATED, task_id=task_id))

    confirmed = client.post(
        "/api/plans/plan-1/confirm",
        json=_confirmation_snapshot(client, "plan-1"),
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["plan"]["status"] == "confirmed"

    run = client.post("/api/plans/plan-1/run")
    assert run.status_code == 202
    assert run.json()["job_id"]
    assert client.app.state.plan_executor.calls == ["plan-1"]
    assert _job_statuses(repo.db_path) == ["succeeded"]

    step = repo.load_plan("plan-1").steps[0]
    step.status = StepStatus.AWAITING_CONFIRM
    repo.update_step(step)
    step_confirm = client.post(
        "/api/plans/plan-1/steps/step-1/confirm",
        json=_confirmation_snapshot(client, "plan-1", "step-1"),
    )
    assert step_confirm.status_code == 202
    assert step_confirm.json()["job_id"]
    assert client.app.state.plan_executor.calls == ["plan-1", "plan-1"]
    assert repo.is_step_confirmed("step-1") is True
    assert _job_statuses(repo.db_path) == ["succeeded", "succeeded"]

    cancel_client = _client(tmp_path / "cancel")
    cancel_repo = cancel_client.app.state.plan_repo
    cancel_task_id = _create_task(cancel_repo.db_path)
    cancel_repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=cancel_task_id))
    cancelled = cancel_client.post("/api/plans/plan-1/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["plan"]["status"] == "cancelled"


def test_public_plan_confirm_requires_exact_same_revision_snapshot(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.VALIDATED, task_id=task_id))
    snapshot = _confirmation_snapshot(client, "plan-1")
    with connect(repo.db_path) as conn:
        conn.execute(
            "UPDATE plan_steps SET title = 'changed in another tab' WHERE id = 'step-1'"
        )

    missing = client.post("/api/plans/plan-1/confirm")
    stale = client.post("/api/plans/plan-1/confirm", json=snapshot)

    assert missing.status_code == 422
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "confirmation_snapshot_stale"
    assert repo.load_plan("plan-1").status == PlanStatus.VALIDATED


def test_generic_confirm_cannot_bypass_agent_semantic_route(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.VALIDATED, task_id=task_id))
    snapshot = _confirmation_snapshot(client, "plan-1")
    with connect(repo.db_path) as conn:
        conn.execute("UPDATE tasks SET run_mode = 'agent' WHERE id = ?", (task_id,))

    response = client.post("/api/plans/plan-1/confirm", json=snapshot)

    assert response.status_code == 409
    assert "agent message endpoint" in response.json()["detail"]
    assert repo.load_plan("plan-1").status == PlanStatus.VALIDATED


def test_plan_cancel_keeps_active_job_leased_until_callback_exits(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.RUNNING, task_id=task_id))
    task_repo = TaskRepository(repo.db_path)
    job_id = task_repo.start_job(task_id, "plan")
    task_repo.mark_job_running(job_id)
    assert task_repo.task_has_active_job(task_id) is True

    cancelled = client.post("/api/plans/plan-1/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["plan"]["status"] == "cancelled"
    assert task_repo.task_has_active_job(task_id) is True
    assert _job_statuses(repo.db_path) == ["running"]
    task_repo.finish_job(job_id, status="cancelled")


def test_plan_cancel_does_not_terminate_unidentified_other_plan_job(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(plan_id="plan-a", status=PlanStatus.RUNNING, task_id=task_id))
    other_plan = _plan(plan_id="plan-b", status=PlanStatus.RUNNING, task_id=task_id)
    other_plan.steps[0].id = "step-b"
    repo.create_plan(other_plan)
    task_repo = TaskRepository(repo.db_path)
    other_job_id = task_repo.start_job(task_id, "plan")
    task_repo.mark_job_running(other_job_id)

    cancelled = client.post("/api/plans/plan-a/cancel")

    assert cancelled.status_code == 200
    assert repo.load_plan("plan-a").status == PlanStatus.CANCELLED
    assert repo.load_plan("plan-b").status == PlanStatus.RUNNING
    assert task_repo.get_job(other_job_id)["status"] == "running"
    task_repo.finish_job(other_job_id, status="cancelled")


def test_cancelled_queued_plan_job_callback_cannot_revive_or_execute(tmp_path):
    from marvis.routers.plans import _run_plan_job

    client = _client(tmp_path)
    plan_repo = client.app.state.plan_repo
    task_id = _create_task(plan_repo.db_path)
    plan_repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=task_id))
    task_repo = TaskRepository(plan_repo.db_path)
    job_id = task_repo.start_job(task_id, "plan")

    cancelled = client.post("/api/plans/plan-1/cancel")
    assert cancelled.status_code == 200
    assert task_repo.get_job(job_id)["status"] == "queued"

    class CancelledExecutor:
        def __init__(self):
            self.calls = []

        def run(self, plan_id):
            self.calls.append(plan_id)
            return SimpleNamespace(status=PlanStatus.CANCELLED)

    executor = CancelledExecutor()
    _run_plan_job(job_id, plan_repo.db_path, executor, "plan-1")

    assert executor.calls == ["plan-1"]
    assert task_repo.get_job(job_id)["status"] == "cancelled"
    assert task_repo.mark_job_running(job_id) is False


def test_plan_cancel_without_active_job_still_succeeds(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=task_id))

    cancelled = client.post("/api/plans/plan-1/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["plan"]["status"] == "cancelled"
    assert _job_statuses(repo.db_path) == []


def test_plan_cancel_returns_conflict_when_status_cas_loses_race(
    tmp_path,
    monkeypatch,
):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.RUNNING, task_id=task_id))

    def lose_race(_plan_id, _status):
        raise ConflictError("plan changed while updating status")

    monkeypatch.setattr(repo, "set_plan_status", lose_race)

    response = client.post("/api/plans/plan-1/cancel")

    assert response.status_code == 409
    assert response.json()["detail"] == "plan changed while updating status"


def test_plan_run_records_cancelled_job_when_executor_returns_cancelled(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=task_id))

    class CancelledExecutor:
        def __init__(self):
            self.calls = []

        def run(self, plan_id):
            self.calls.append(plan_id)
            return SimpleNamespace(status=PlanStatus.CANCELLED)

    client.app.state.plan_executor = CancelledExecutor()

    response = client.post("/api/plans/plan-1/run")

    assert response.status_code == 202
    assert client.app.state.plan_executor.calls == ["plan-1"]
    assert _job_statuses(repo.db_path) == ["cancelled"]


def test_plan_job_records_cancelled_when_status_cas_loses_to_cancel(tmp_path):
    from marvis.routers.plans import _run_plan_job

    client = _client(tmp_path)
    plan_repo = client.app.state.plan_repo
    task_id = _create_task(plan_repo.db_path)
    plan_repo.create_plan(_plan(status=PlanStatus.RUNNING, task_id=task_id))
    task_repo = TaskRepository(plan_repo.db_path)
    job_id = task_repo.start_job(task_id, "plan")

    class CancelRaceExecutor:
        def run(self, plan_id):
            plan_repo.set_plan_status(plan_id, PlanStatus.CANCELLED)
            raise ConflictError("plan changed while finalizing")

    _run_plan_job(job_id, plan_repo.db_path, CancelRaceExecutor(), "plan-1")

    assert plan_repo.load_plan("plan-1").status == PlanStatus.CANCELLED
    assert task_repo.get_job(job_id)["status"] == "cancelled"


def test_plan_step_confirm_endpoint_rejects_non_awaiting_step(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=task_id))

    response = client.post(
        "/api/plans/plan-1/steps/step-1/confirm",
        json=_confirmation_snapshot(client, "plan-1", "step-1"),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "confirmation_snapshot_stale"
    assert "not awaiting confirmation" in response.json()["detail"]["message"]
    assert client.app.state.plan_executor.calls == []
    assert repo.is_step_confirmed("step-1") is False
    assert _job_statuses(repo.db_path) == ["failed"]


def test_plan_step_confirm_without_service_fails_closed_for_governed_policy(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.RUNNING, task_id=task_id)
    plan.steps[0].status = StepStatus.AWAITING_CONFIRM
    plan.steps[0].needs_confirmation = True
    plan.steps[0].policy = GovernancePolicy(human_decision_gate="required")
    repo.create_plan(plan)

    response = client.post(
        "/api/plans/plan-1/steps/step-1/confirm",
        json=_confirmation_snapshot(client, "plan-1", "step-1"),
    )

    assert response.status_code == 409
    assert "governed human-decision" in response.json()["detail"]
    assert client.app.state.plan_executor.calls == []
    assert repo.is_step_confirmed("step-1") is False
    assert _job_statuses(repo.db_path) == ["failed"]


def test_plan_retry_failed_step_endpoint_reopens_plan_and_runs(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.FAILED, task_id=task_id)
    plan.steps[0].status = StepStatus.FAILED
    plan.steps[0].error = "interrupted during running before output was persisted"
    repo.create_plan(plan)

    response = client.post("/api/plans/plan-1/steps/step-1/retry")

    assert response.status_code == 202
    assert response.json()["reset_step_ids"] == ["step-1"]
    assert response.json()["job_id"]
    assert client.app.state.plan_executor.calls == ["plan-1"]
    assert repo.load_plan("plan-1").steps[0].status == StepStatus.PENDING
    assert repo.load_plan("plan-1").status == PlanStatus.RUNNING
    assert _job_statuses(repo.db_path) == ["succeeded"]


def test_plan_payload_includes_failure_envelope_for_failed_steps(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.FAILED, task_id=task_id)
    plan.steps[0].status = StepStatus.FAILED
    plan.steps[0].error = "bad threshold"
    plan.steps.append(
        PlanStep(
            id="step-2",
            plan_id="plan-1",
            index=1,
            title="Train",
            tool_ref=ToolRef("_sample", "train"),
            inputs={"message": "$ref:step-1.output.echoed"},
            depends_on=["step-1"],
            post_checks=[],
        )
    )
    repo.create_plan(plan)

    response = client.get("/api/plans/plan-1")

    assert response.status_code == 200
    step = response.json()["plan"]["steps"][0]
    envelope = step["failure_envelope"]
    assert envelope["schema_version"] == "failure.v1"
    assert envelope["failed_step_id"] == "step-1"
    assert envelope["editable_input_schema"]["properties"]["message"] == {
        "default": "hi",
        "type": "string",
    }
    assert envelope["downstream_reset_steps"] == ["step-1", "step-2"]


def test_plan_retry_failed_step_endpoint_accepts_replacement_inputs(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.FAILED, task_id=task_id)
    plan.steps[0].status = StepStatus.FAILED
    repo.create_plan(plan)

    response = client.post(
        "/api/plans/plan-1/steps/step-1/retry",
        json={"inputs": {"message": "retry after threshold edit"}},
    )

    assert response.status_code == 202
    loaded = repo.load_plan("plan-1")
    assert loaded.steps[0].inputs == {"message": "retry after threshold edit"}
    assert loaded.status == PlanStatus.RUNNING


def test_plan_retry_failed_step_endpoint_rejects_non_object_inputs(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.FAILED, task_id=task_id)
    plan.steps[0].status = StepStatus.FAILED
    repo.create_plan(plan)

    response = client.post(
        "/api/plans/plan-1/steps/step-1/retry",
        json={"inputs": ["not", "an", "object"]},
    )

    assert response.status_code == 422


def test_plan_confirm_dispatches_plan_confirmed_hook(tmp_path):
    client = _client(tmp_path)
    dispatcher = FakeHookDispatcher()
    client.app.state.hook_dispatcher = dispatcher
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.VALIDATED, task_id=task_id))

    response = client.post(
        "/api/plans/plan-1/confirm",
        json=_confirmation_snapshot(client, "plan-1"),
    )

    assert response.status_code == 200
    assert dispatcher.calls == [
        (
            "plan.confirmed",
            {"task_id": task_id, "plan_id": "plan-1"},
            task_id,
        )
    ]


def test_plan_run_rejects_active_task_job(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    repo.create_plan(_plan(status=PlanStatus.CONFIRMED, task_id=task_id))
    TaskRepository(repo.db_path).start_job(task_id, "plan")

    response = client.post("/api/plans/plan-1/run")

    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "active_driver_job", "message": "task already has an active job"}
    assert client.app.state.plan_executor.calls == []


def test_create_app_wires_plan_runtime_and_router(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)

    response = client.get("/api/plans/missing")

    assert response.status_code == 404
    assert hasattr(app.state, "plan_repo")
    assert hasattr(app.state, "plan_executor")
    assert hasattr(app.state, "intent_router")


def test_create_app_can_create_standard_modeling_template_plan_from_goal(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    from tests.test_orch_intent import FakeLLM, workflow_reply
    llm = FakeLLM(workflow_reply("请帮我建模，训练一个A卡模型", "standard_modeling"))
    monkeypatch.setattr(app.state.intent_router, "_llm_factory", lambda: llm)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "请帮我建模，训练一个A卡模型",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "feature_cols": ["income", "age"],
                "split_col": "split",
                "split_values": {"train": "train", "test": "test", "oot": "oot"},
                "recipe": "lr",
                "seed": 7,
            },
        },
    )

    assert len(llm.calls) == 2
    assert response.status_code == 201, response.json()
    plan = response.json()["plan"]
    assert plan["template_id"] == "standard_modeling"
    assert plan["status"] == "validated"
    tools = [step["tool_ref"]["tool"] for step in plan["steps"]]
    assert "generate_model_report" in tools
    assert plan["steps"][-1]["tool_ref"] == {"plugin": "modeling", "tool": "post_training_action", "version": ""}
    assert plan["steps"][-1]["needs_confirmation"] is True

    confirmed = client.post(
        f"/api/plans/{plan['id']}/confirm",
        json=plan["confirmation_snapshot"],
    )
    assert confirmed.status_code == 200, confirmed.text


def test_create_app_can_create_model_validation_plan_from_task_goal(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={"goal": "请验证模型"},
    )

    assert response.status_code == 201, response.json()
    plan = response.json()["plan"]
    assert plan["template_id"] == "model_validation"
    assert plan["status"] == "validated"
    assert plan["steps"][0]["tool_ref"] == {"plugin": "v1_compat", "tool": "scan_materials", "version": ""}
    assert plan["steps"][0]["inputs"] == {"task_id": task_id}
    assert plan["steps"][-1]["needs_confirmation"] is True


def test_create_app_can_create_feature_derivation_plan_from_goal(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    from tests.test_orch_intent import FakeLLM, workflow_reply
    llm = FakeLLM(workflow_reply("做特征衍生和特征交叉", "feature_derivation"))
    monkeypatch.setattr(app.state.intent_router, "_llm_factory", lambda: llm)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "做特征衍生和特征交叉",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "feature_cols": ["income", "age"],
                "derivation_recipe": [{"kind": "ratio", "num": "income", "den": "age"}],
            },
        },
    )

    assert len(llm.calls) == 2
    assert response.status_code == 201, response.json()
    plan = response.json()["plan"]
    assert plan["template_id"] == "feature_derivation"
    assert [step["tool_ref"]["tool"] for step in plan["steps"]] == [
        "compute_feature_metrics",
        "cross_features",
        "compute_feature_metrics",
        "screen_features",  # FEAT-3: derivation ends in a leakage-aware screening step
    ]
    assert [step["title"] for step in plan["steps"] if step["decision_point"]] == ["衍生特征"]


def test_create_app_can_create_strategy_analysis_plan_from_goal(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    from tests.test_orch_intent import FakeLLM, workflow_reply
    llm = FakeLLM(workflow_reply("做快速策略回测并看风险收益权衡", "strategy_analysis"))
    monkeypatch.setattr(app.state.intent_router, "_llm_factory", lambda: llm)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "做快速策略回测并看风险收益权衡",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                "score_col": "score",
                "strategy_type": "approval",
                "rules": [{"condition": "score < 600", "decision": "reject"}],
                "default_decision": "approve",
            },
        },
    )

    assert len(llm.calls) == 2
    assert response.status_code == 201, response.json()
    plan = response.json()["plan"]
    assert plan["template_id"] == "strategy_analysis"
    assert [step["tool_ref"]["tool"] for step in plan["steps"]] == [
        "build_strategy",
        "backtest_strategy",
        "tradeoff_view",
    ]
    assert not any(step["needs_confirmation"] for step in plan["steps"])
    assert [step["title"] for step in plan["steps"] if step["decision_point"]] == ["回测策略"]


def test_generic_plan_endpoint_cannot_inject_strategy_dsl_delivery_bindings(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "导出策略代码",
            "slots": {
                "strategy_ref": {
                    "strategy_id": "strategy-forged",
                    "expected_strategy_type": "approval",
                    "expected_version": 999,
                    "expected_spec_hash": "a" * 64,
                },
                "dataset_ref": {
                    "dataset_id": "dataset-forged",
                    "expected_content_hash": "b" * 64,
                },
                "workspace_ref": {
                    "revision": 0,
                    "analysis_generation": 0,
                    "semantic_mapping_hash": "c" * 64,
                    "active_dataset_id": None,
                    "active_dataset_content_hash": None,
                },
                "maximum_equivalence_rows": 4096,
            },
        },
    )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "strategy_plan_entry_not_allowed"
    assert detail["plan_source"] == "template"
    assert detail["template_id"] == "strategy_dsl_delivery"
    assert detail["strategy_tools"] == ["export_strategy_delivery"]
    assert app.state.plan_repo.list_plans_for_task(task_id) == []


def test_create_app_can_create_strategy_development_plan_with_business_contract(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "开始策略开发",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                "score_col": "score",
                "strategy_type": "approval",
                "objective": "max_approval",
                "max_bad_rate": 0.05,
            },
        },
    )

    assert response.status_code == 201, response.json()
    plan = response.json()["plan"]
    assert plan["template_id"] == "strategy_development"
    assert plan["status"] == "validated"


def test_create_plan_holds_task_job_lock_against_strategy_input_continuation(tmp_path):
    app = create_app(tmp_path)
    task_repo = TaskRepository(app.state.settings.db_path)
    task = task_repo.create_task(
        TaskCreate(
            task_type="strategy",
            model_name="额度准入策略",
            model_version="",
            validator="qa",
            source_dir=str(tmp_path),
            run_mode="manual",
        )
    )
    route_entered = Event()
    release_route = Event()
    original_route = app.state.intent_router.route

    def blocking_route(goal, task_context):
        route_entered.set()
        if not release_route.wait(timeout=5):
            raise TimeoutError("test did not release plan routing")
        return original_route(goal, task_context)

    app.state.intent_router.route = blocking_route
    plan_client = TestClient(app)
    continuation_client = TestClient(app)

    def create_strategy_plan():
        return plan_client.post(
            f"/api/tasks/{task.id}/plans",
            json={
                "goal": "开始策略开发",
                "slots": {
                    "dataset_id": "dataset-1",
                    "target_col": "bad_flag",
                    "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                    "score_col": "score",
                    "strategy_type": "approval",
                    "objective": "max_approval",
                    "max_bad_rate": 0.05,
                },
            },
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(create_strategy_plan)
        assert route_entered.wait(timeout=5), "plan request never entered intent routing"
        running_job = task_repo.get_latest_job(task.id, kind="plan")
        assert running_job is not None
        assert running_job["status"] == "running"
        try:
            continuation = continuation_client.post(
                f"/api/tasks/{task.id}/agent/messages",
                json={
                    "content": "补充策略业务口径",
                    "strategy_input": {
                        "entry_mode": "strategy_development",
                        "objective": "max_approval",
                        "max_bad_rate": 0.20,
                    },
                },
            )
        finally:
            release_route.set()
        plan_response = future.result(timeout=10)

    assert continuation.status_code == 409, continuation.text
    assert task_repo.get_task(task.id).strategy_input is None
    assert plan_response.status_code == 201, plan_response.text
    assert task_repo.get_latest_job(task.id, kind="plan")["status"] == "succeeded"


def test_strategy_development_generic_plan_rejects_missing_business_contract(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "开始策略开发",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                "score_col": "score",
                "strategy_type": "approval",
            },
        },
    )

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "strategy_business_inputs_required"
    assert response.json()["detail"]["template_id"] == "strategy_development"
    assert response.json()["detail"]["missing_fields"] == [
        "objective",
        "max_bad_rate_or_min_approval_rate",
    ]
    assert app.state.plan_repo.list_plans_for_task(task_id) == []


def test_strategy_development_generic_profit_plan_rejects_incomplete_inputs(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "开始策略开发",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                "score_col": "score",
                "strategy_type": "approval",
                "objective": "max_profit",
                "max_bad_rate": 0.05,
            },
        },
    )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "strategy_business_inputs_required"
    assert detail["template_id"] == "strategy_development"
    assert detail["missing_fields"] == [
        "ead_col",
        "pd_col",
        "profit_params.annual_rate",
        "profit_params.funding_rate",
        "profit_params.lgd",
        "profit_params.operating_cost_per_loan",
        "profit_params.term_months",
    ]
    assert app.state.plan_repo.list_plans_for_task(task_id) == []


def test_strategy_development_generic_plan_rejects_out_of_range_contract(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    task_id = _create_task(app.state.plan_repo.db_path)

    response = client.post(
        f"/api/tasks/{task_id}/plans",
        json={
            "goal": "开始策略开发",
            "slots": {
                "dataset_id": "dataset-1",
                "target_col": "bad_flag",
                "sample_design_ref": _STRATEGY_SAMPLE_DESIGN_REF,
                "score_col": "score",
                "strategy_type": "approval",
                "objective": "max_profit",
                "max_bad_rate": 1.2,
                "min_approval_rate": -0.1,
                "ead_col": "ead",
                "pd_col": "pd",
                "profit_params": {
                    "annual_rate": 1.1,
                    "funding_rate": -0.01,
                    "lgd": 1.5,
                    "operating_cost_per_loan": -1,
                    "term_months": 0,
                },
            },
        },
    )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "strategy_business_inputs_invalid"
    assert detail["missing_fields"] == []
    assert detail["invalid_fields"] == [
        "max_bad_rate",
        "min_approval_rate",
        "profit_params.annual_rate",
        "profit_params.funding_rate",
        "profit_params.lgd",
        "profit_params.operating_cost_per_loan",
        "profit_params.term_months",
    ]
    assert app.state.plan_repo.list_plans_for_task(task_id) == []


def _job_statuses(db_path):
    with connect(db_path) as conn:
        rows = conn.execute("SELECT status FROM jobs ORDER BY created_at, id").fetchall()
    return [row["status"] for row in rows]


def _create_task(db_path) -> str:
    task = TaskRepository(db_path).create_task(
        TaskCreate(
            model_name="A卡",
            model_version="v1",
            validator="qa",
            source_dir=str(db_path.parent),
        )
    )
    return task.id


def test_plan_retry_endpoint_rejects_unreconciled_completion_without_running_tool(tmp_path):
    client = _client(tmp_path)
    repo = client.app.state.plan_repo
    task_id = _create_task(repo.db_path)
    plan = _plan(status=PlanStatus.FAILED, task_id=task_id)
    plan.steps[0].status = StepStatus.FAILED
    plan.steps[0].error = 'required hook completion failed; explicit reconciliation required'
    plan.steps[0].output_ref = 'metrics:step-1:v1'
    repo.create_plan(plan)

    response = client.post('/api/plans/plan-1/steps/step-1/retry', json={'inputs': {'changed': True}})

    assert response.status_code == 409
    assert '尚未核对' in response.json()['detail']
    assert client.app.state.plan_executor.calls == []
    unchanged = repo.load_plan('plan-1').steps[0]
    assert unchanged.output_ref == 'metrics:step-1:v1'
    assert unchanged.status == StepStatus.FAILED
    assert _job_statuses(repo.db_path) == ['failed']
