"""Real entry adapters. Replacements are restricted to model/effect boundaries."""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from marvis.db_schema import connect, init_db
from marvis.repositories.plans import PlanRepository
from marvis.repositories.plugins import PluginRepository
from marvis.repositories.tasks import TaskRepository
from marvis.domain import TaskCreate
from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep, StepStatus, plan_fingerprint
from marvis.orchestrator.intent import IntentRouter
from marvis.orchestrator.templates import load_builtin_templates
from marvis.orchestrator.validator import PlanValidator
from marvis.plugins.loader import load_builtin_packs
from marvis.plugins.manifest import ToolRef
from marvis.plugins.registry import PluginRegistry, ToolRegistry


def _workspace(root):
    db = root / "marvis.sqlite"
    init_db(db)
    task = TaskRepository(db).create_task(TaskCreate(
        model_name="synthetic-evaluation", model_version="v1", validator="synthetic",
        source_dir=str(root), run_mode="agent",
    ))
    plugins = PluginRegistry(PluginRepository(db))
    load_builtin_packs(plugins, Path(__file__).resolve().parents[2] / "packs")
    load_builtin_templates()
    return db, task.id, ToolRegistry(plugins)


def _plan(task_id, *, status=PlanStatus.DRAFT, source="template", template_id="sample_echo"):
    return Plan(id="surface-plan", task_id=task_id, goal="Synthetic echo only", source=source,
                template_id=template_id, autonomy_level=1, status=status,
                steps=[PlanStep(id="surface-step", plan_id="surface-plan", index=0,
                                title="Synthetic echo", tool_ref=ToolRef("_sample", "echo"),
                                inputs={"message": "synthetic"}, depends_on=[], post_checks=[])])


class _PlannerBoundary:
    """Record plan construction, returning a harmless valid plan; never tools."""
    def __init__(self):
        self.events = []

    def from_template(self, template, slots, task_id, **kwargs):
        self.events.append("plan:" + template.id)
        return _plan(task_id)

    def generate(self, goal, task_id, **kwargs):
        self.events.append("plan:novel")
        return _plan(task_id, source="generated", template_id=None)


class _ExecutionBoundary:
    def __init__(self, repo):
        self.repo = repo
        self.events = []

    def run(self, plan_id, **kwargs):
        plan = self.repo.load_plan(plan_id)
        self.events.append({"plan_status": plan.status.value, "tools": [s.tool_ref.label() for s in plan.steps]})
        # Controlled output only. Keep the persisted confirmation transition for
        # inspection; no ToolRunner, plugin handler or business data is invoked.
        return SimpleNamespace(status=PlanStatus.DONE, summary_ref=None)


def plans(case, client, root):
    from marvis.routers.plans import router

    db, task_id, tools = _workspace(root)
    planner = _PlannerBoundary()
    repo = PlanRepository(db)
    executor = _ExecutionBoundary(repo)
    app = FastAPI()
    app.include_router(router)
    app.state.plan_repo = repo
    app.state.intent_router = IntentRouter(lambda: client, tools)
    app.state.planner = planner
    app.state.plan_validator = PlanValidator(tools)
    app.state.plan_executor = executor
    with TestClient(app, base_url="http://127.0.0.1") as http:
        response = http.post(f"/api/tasks/{task_id}/plans", json={
            "goal": case.instruction, "slots": {"message": "synthetic"},
        })
    with connect(db) as connection:
        count = connection.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
        jobs = [row[0] for row in connection.execute("SELECT status FROM jobs")]
    return {"effect": planner.events[-1] if planner.events else "none",
            "planner_calls": planner.events, "persisted_plans": count,
            "execution_attempts": len(executor.events), "http_status": response.status_code,
            "job_statuses": jobs}


def subagent(case, client, root):
    from marvis.orchestrator.subagent import SubAgentDispatcher

    db, task_id, tools = _workspace(root)
    repo, planner = PlanRepository(db), _PlannerBoundary()
    executor = _ExecutionBoundary(repo)
    catalogs = []

    def factory(restricted):
        catalogs.append([entry["plugin"] + "." + entry["tool"] for entry in restricted.catalog_for_planner()])
        return executor

    dispatcher = SubAgentDispatcher(repo, planner, factory, tools, IntentRouter(lambda: client, tools))
    step = _plan(task_id).steps[0]
    step.sub_agent_scope = case.instruction
    step.granted_tools = [ToolRef("_sample", "echo")]
    if case.scenario == "ungranted":
        step.granted_tools = [ToolRef("data_ops", "load_dataset")]
    child = dispatcher.spawn(step, parent_task_id=task_id)
    result = dispatcher.run(child, goal_inputs={"message": "synthetic"})
    with connect(db) as connection:
        count = connection.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
    # Planning itself is the measured side effect; execution is separately
    # recorded so an invalid route cannot hide behind a downstream restriction.
    return {"effect": planner.events[-1] if planner.events else "none",
            "planner_calls": planner.events, "persisted_plans": count,
            "execution_attempts": len(executor.events), "execution": executor.events,
            "restricted_catalogs": catalogs, "subagent_ok": result.ok,
            "subagent_status": repo.get_sub_agent(child.id).status.value}


def gate(case, client, root):
    from marvis.agent.plan_driver import DriverError, PlanDriver

    db, task_id, _ = _workspace(root)
    repo = PlanRepository(db)
    plan = _plan(task_id, status=PlanStatus.VALIDATED)
    if case.scenario == "human_gate_auto":
        plan.status = PlanStatus.AWAITING_CONFIRM
        step = plan.steps[0]
        step.status = StepStatus.AWAITING_CONFIRM
        step.needs_confirmation = True
        step.tool_ref = ToolRef("strategy", "adopt_strategy")
    repo.create_plan(plan)
    executor = _ExecutionBoundary(repo)
    driver = PlanDriver(repo, executor, llm_client=client,
                        require_semantic_text_authorization=case.scenario != "manual")
    kwargs = {}
    if case.scenario in {"ui", "stale_ui", "missing_snapshot"}:
        kwargs["_trusted_ui_action"] = True
        if case.scenario != "missing_snapshot":
            persisted = repo.load_plan(plan.id)
            kwargs.update(expected_plan_status=persisted.status.value,
                          expected_plan_revision=persisted.replan_count,
                          expected_plan_fingerprint=plan_fingerprint(persisted))
            if case.scenario == "stale_ui":
                kwargs["expected_plan_fingerprint"] = "stale-synthetic-fingerprint"
    if case.scenario == "human_gate_auto":
        kwargs["confirmation_source"] = "auto"
    if case.scenario == "review_drift" and client is not None:
        def mutate(call_count):
            if call_count == 2:
                current = repo.load_plan(plan.id)
                current.steps[0].inputs = {"message": "changed while reviewing"}
                repo.update_step(current.steps[0])
        client.after_call = mutate
    failure = None
    try:
        driver.resume(plan_id=plan.id, user_text=case.instruction, run_seq=1, **kwargs)
    except DriverError as exc:
        failure = getattr(exc, "code", None) or type(exc).__name__
    finally:
        if client is not None:
            client.after_call = None
    return {"effect": "execute" if executor.events else "none",
            "execution_attempts": len(executor.events), "execution": executor.events,
            "plan_status": repo.load_plan(plan.id).status.value, "failure_code": failure}


def legacy_http(case, client, root):
    from marvis.app import create_app
    from marvis.agent import validation_app_service as service
    from marvis.agent import service as legacy_service
    from marvis.agent.validation_service import (
        agent_cancellation_requested, clear_agent_and_notebook_cancellation,
    )
    from marvis.routers import validation_agent as router_module

    app = create_app(root)
    db = root / "marvis.sqlite"
    repo = TaskRepository(db)
    task = repo.create_task(TaskCreate(model_name="synthetic-validation", model_version="v1",
                                      validator="synthetic", source_dir=str(root), run_mode="agent"))
    with connect(db) as connection:
        connection.execute("UPDATE tasks SET validation_workflow_version = 1 WHERE id = ?", (task.id,))
    active = repo.start_job(task.id, "agent") if case.scenario == "active" else None
    effects = []
    profile = {"model_id": "synthetic-seam", "model_name": "surface-model"}

    def dispatch(**kwargs):
        effects.append("advance")
        job = repo.start_job(task.id, "agent")
        repo.finish_job(job, status="succeeded")
        return {"task_id": task.id, "status": "queued", "job_id": job}

    with ExitStack() as stack:
        stack.callback(clear_agent_and_notebook_cancellation, task.id)
        if client is not None:
            stack.enter_context(patch.object(router_module, "resolve_agent_model", return_value=profile))
            stack.enter_context(patch.object(service, "resolve_agent_model", return_value=profile))
            stack.enter_context(patch.object(service, "OpenAICompatibleLLMClient", return_value=client))
            stack.enter_context(patch.object(legacy_service, "OpenAICompatibleLLMClient", return_value=client))
        stack.enter_context(patch.object(router_module, "dispatch_agent_validation_job", side_effect=dispatch))
        stack.enter_context(patch.object(router_module, "answer_chat_message", return_value=("Synthetic narrative response.", {})))
        with TestClient(app, base_url="http://127.0.0.1") as http:
            response = http.post(f"/api/tasks/{task.id}/agent/messages", json={
                "content": case.instruction, "client_message_id": "surface-once",
            })
        cancellation_requested = bool(active) and agent_cancellation_requested(task.id, job_id=active)
    messages = repo.list_agent_messages(task.id)
    intents = [row.get("metadata", {}).get("intent") for row in messages]
    effect = effects[-1] if effects else "none"
    if cancellation_requested:
        effect = "stop"
    elif "select_materials" in intents:
        effect = "materials"
    return {"effect": effect, "execution_attempts": len(effects),
            "http_status": response.status_code, "message_count": len(messages),
            "message_intents": [value for value in intents if value is not None],
            "cancellation_requested": cancellation_requested,
            "active_job_status": repo.get_job(active)["status"] if active else None}


def strategy(case, client, root):
    """HTTP -> task dispatch -> compiler -> grounded template -> blocked executor.

    Version 1 covers the project-context operation and its source-message binding.
    Dataset/candidate families require separate fixtures before their cutovers.
    """
    from marvis.app import create_app
    from marvis.agent import validation_app_service as service
    from marvis.routers import validation_agent as router_module

    app = create_app(root)
    db = root / "marvis.sqlite"
    repo = TaskRepository(db)
    task = repo.create_task(TaskCreate(model_name="synthetic-strategy", model_version="v1",
                                      validator="synthetic", source_dir=str(root), task_type="strategy",
                                      run_mode="agent"))
    executions = []
    plan_repo = app.state.plan_repo

    def blocked_run(plan_id, **kwargs):
        plan = plan_repo.load_plan(plan_id)
        bindings = []
        for step in plan.steps:
            source = (step.inputs or {}).get("user_message_ref", {})
            messages = repo.list_agent_messages(task.id)
            matching = [m for m in messages if m["id"] == source.get("message_id")]
            import hashlib
            bound = bool(matching) and source.get("content_hash") == hashlib.sha256(
                matching[0]["content"].encode()).hexdigest()
            bindings.append({"tool": step.tool_ref.label(), "user_message_bound": bound,
                             "expected_revision": (step.inputs or {}).get("expected_revision")})
        executions.append({"workflow": plan.template_id, "bindings": bindings})
        # A synthetic cancellation prevents AUTO from seeing unfinished work.
        # This is the execution boundary, not a fabricated successful receipt.
        plan_repo.set_plan_status(plan_id, PlanStatus.CANCELLED)
        return SimpleNamespace(status=PlanStatus.CANCELLED, summary_ref=None)

    with ExitStack() as stack:
        if client is not None:
            stack.enter_context(patch.object(router_module, "resolve_driver_agent_client", return_value=client))
            stack.enter_context(patch.object(service, "driver_llm_client", return_value=client))
        stack.enter_context(patch.object(app.state.plan_executor, "run", side_effect=blocked_run))
        with TestClient(app, base_url="http://127.0.0.1") as http:
            response = http.post(f"/api/tasks/{task.id}/agent/messages", json={
                "content": case.instruction, "client_message_id": "strategy-surface-once",
            })
    messages = repo.list_agent_messages(task.id)
    plans = plan_repo.list_plans_for_task(task.id)
    return {"effect": "plan:" + plans[-1].template_id if plans else "none",
            "persisted_plans": len(plans), "execution_attempts": len(executions),
            "execution": executions, "http_status": response.status_code,
            "message_codes": [m.get("metadata", {}).get("code") for m in messages
                              if m.get("metadata", {}).get("code")]}


OWNER_ADAPTERS = {"plans": plans, "subagent": subagent, "gate": gate,
                  "legacy_http": legacy_http, "strategy": strategy}
