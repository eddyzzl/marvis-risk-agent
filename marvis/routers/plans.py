from __future__ import annotations

from dataclasses import asdict
import logging
import sqlite3
import traceback
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from marvis.governance.errors import AuthorizationError
from marvis.governance.http_reads import require_native_read
from marvis.db_schema import connect
from marvis.error_codes import exception_detail
from marvis.errors import conflict, forbidden, not_found, unprocessable
from pydantic import BaseModel, ConfigDict, Field

from marvis.agent.strategy_setup import strategy_development_slot_clarification
from marvis.api_schemas import (
    HumanPlanStepDecisionRequest,
    PlanConfirmationRequest,
    StepConfirmationRequest,
)
from marvis.repositories.plans import PlanRepository
from marvis.repositories.tasks import TaskRepository
from marvis.orchestrator.capability import TIERS, resolve_tier, tier_from_settings
from marvis.agent.gates import build_failure_envelope
from marvis.orchestrator.contracts import (
    PlanStatus,
    StepStatus,
    plan_fingerprint,
    plan_step_confirmation_fingerprint,
    plan_to_dict,
)
from marvis.orchestrator.errors import (
    IllegalPlanTransition,
    PlanNotFoundError,
    requires_effect_reconciliation,
)
from marvis.orchestrator.planner import PlanningError
from marvis.orchestrator.templates import get_template
from marvis.job_heartbeat import heartbeat_job
from marvis.state_machine import ConflictError


router = APIRouter(prefix="/api", tags=["plans"])
logger = logging.getLogger(__name__)


@router.get("/plans/{plan_id}/business-acceptance/{format}")
def export_business_acceptance(request: Request, plan_id: str, format: Literal["xlsx", "docx"], expected_summary_ref: str | None = None):
    from fastapi.responses import Response
    from marvis.orchestrator.business_acceptance import stored_business_review
    from marvis.output.business_acceptance import render_business_acceptance

    plan = _load_plan(request, plan_id)
    require_native_read(request, plan_id=plan_id)
    review = stored_business_review(request.app.state.plan_repo, plan.id)
    if not review:
        raise not_found("business acceptance is not available for this plan")
    if expected_summary_ref is not None and review["summary_ref"] != expected_summary_ref:
        raise conflict("business acceptance summary changed; refresh before exporting")
    suffix = {"xlsx": "spreadsheetml.sheet", "docx": "wordprocessingml.document"}[format]
    return Response(
        render_business_acceptance(review, format),
        media_type=f"application/vnd.openxmlformats-officedocument.{suffix}",
        headers={"Content-Disposition": f'attachment; filename="business-acceptance.{format}"'},
    )


PLAN_JOB_KIND = "plan"
ACTIVE_JOB_DETAIL = "task already has an active job"
_TRUSTED_GENERIC_STRATEGY_TEMPLATE_IDS = frozenset(
    {
        "strategy_analysis",
        "strategy_development",
        "strategy_profit_analysis",
        "strategy_roll_rate_analysis",
        "strategy_limit_pricing_analysis",
        "rule_strategy",
        "strategy_monitoring",
    }
)


class CreatePlanRequest(BaseModel):
    goal: str
    autonomy_level: int | None = None
    novel_mode: Literal["plan_ahead", "explore"] = "plan_ahead"
    tier: str | None = None
    slots: dict = Field(default_factory=dict)
    task_context: dict = Field(default_factory=dict)
    memory_context: dict = Field(default_factory=dict)
    business_objective: dict | None = None


class RetryStepRequest(BaseModel):
    inputs: dict | None = None


class ReconcileExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str = Field(min_length=1, max_length=128)


class RunPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_plan_fingerprint: str = Field(min_length=1, max_length=128)


@router.post("/tasks/{task_id}/plans", status_code=201)
def create_plan(request: Request, task_id: str, body: CreatePlanRequest) -> dict:
    intent_router = request.app.state.intent_router
    planner = request.app.state.planner
    validator = request.app.state.plan_validator
    repo = request.app.state.plan_repo
    db_path = _db_path(request)
    task_repo = TaskRepository(db_path)
    try:
        task_repo.get_task(task_id)
    except KeyError as exc:
        raise not_found("task not found") from exc

    # Plan creation participates in the same task-level lease as driver turns and
    # plan execution.  The lease starts before intent routing and is held through
    # validation + persistence, so a strategy-input continuation cannot observe
    # "no plan" and mutate the contract while this request is constructing one.
    job_id = _start_plan_job(request, task_id)
    if not task_repo.mark_job_running(job_id):
        raise conflict({"code": "active_driver_job", "message": ACTIVE_JOB_DETAIL})

    try:
        from marvis.business_acceptance import BusinessObjective, OBJECTIVE_VERSION, bind_business_criteria, task_legacy_business_criteria

        explicit_objective = (
            None if body.business_objective is None
            else BusinessObjective.from_dict(body.business_objective)
        )
        task = task_repo.get_task(task_id)
        task_objective = task.business_objective
        if explicit_objective is not None and task_objective is not None and explicit_objective != task_objective:
            raise ValueError("plan objective conflicts with the persisted task contract")
        task_context = _task_context(task_id, body)
        tier = _requested_tier(request, body.tier)
        intent = intent_router.route(body.goal, task_context)
        if intent.kind == "template":
            plan = planner.from_template(
                get_template(intent.template_id),
                intent.slots,
                task_id,
                autonomy=body.autonomy_level,
            )
            plan.tier = tier.name
        elif intent.kind == "novel":
            plan = planner.generate(
                body.goal,
                task_id,
                memory_context=dict(body.memory_context),
                task_context=task_context,
                tier=tier,
                novel_mode=body.novel_mode,
            )
        else:
            raise unprocessable({"code": "workflow_intent_unclear", "message": "请明确需要创建的工作流计划。"})
        bound_objective = task_objective or explicit_objective
        if bound_objective is not None:
            existing = [item for item in plan.success_criteria if item.get("schema_version") == OBJECTIVE_VERSION]
            if existing and existing != [bound_objective.to_dict()]:
                raise ValueError("plan objective conflicts with the persisted task contract")
            plan.success_criteria = bind_business_criteria(bound_objective, [*plan.success_criteria, *task_legacy_business_criteria(task)])
        entry_error = _strategy_plan_entry_error(plan)
        if entry_error is not None:
            raise unprocessable(entry_error)

        problems = validator.validate(plan)
        if problems:
            raise HTTPException(status_code=422, detail={"problems": problems})

        require_native_read(request, proposed_plan=plan)
        plan.status = PlanStatus.VALIDATED
        repo.create_plan(plan)
        # Serialize the persisted snapshot, not the pre-insert object.  The
        # repository supplies created/updated timestamps when the planner did
        # not, and those fields participate in the confirmation fingerprint.
        # Returning the transient object would therefore hand the client a
        # confirmation token that can never match the database row.
        plan = repo.load_plan(plan.id)
        payload = _plan_payload(request, plan)
    except HTTPException as exc:
        _fail_plan_job(db_path, job_id, exc)
        raise
    except (KeyError, PlanningError, ValueError) as exc:
        _fail_plan_job(db_path, job_id, exc)
        raise unprocessable(exception_detail(exc)) from exc
    except sqlite3.IntegrityError as exc:
        _fail_plan_job(db_path, job_id, exc)
        raise conflict("plan already exists") from exc
    except Exception as exc:
        _fail_plan_job(db_path, job_id, exc)
        raise
    task_repo.finish_job(job_id, status="succeeded")
    return payload


@router.get("/capability-tiers")
def list_capability_tiers() -> dict:
    return {
        "tiers": [asdict(tier) for tier in TIERS.values()],
        "default": "balanced",
    }


@router.get("/step-outputs/{step_id}")
def get_step_output(request: Request, step_id: str) -> dict:
    resolved_step_id, version = _parse_step_output_id(step_id)
    with connect(request.app.state.plan_repo.db_path) as conn:
        row = conn.execute("SELECT plan_id FROM plan_steps WHERE id=?", (resolved_step_id,)).fetchone()
    if row is None:
        raise not_found("step output not found")
    require_native_read(request, plan_id=row["plan_id"])
    try:
        repository = request.app.state.plan_repo
        if version is None:
            return repository.load_bound_step_output(resolved_step_id)
        output_ref = f"metrics:{resolved_step_id}:v{version}"
        return repository.load_step_presentation_binding(
            resolved_step_id,
            output_ref,
        )["output"]
    except (KeyError, TypeError, ValueError) as exc:
        raise not_found("step output not found") from exc


def _parse_step_output_id(raw: str) -> tuple[str, int | None]:
    text = str(raw or "")
    step_id, sep, version_text = text.rpartition(":v")
    if not sep:
        return text, None
    if not step_id or not version_text.isdigit():
        return text, None
    return step_id, int(version_text)


_PLAN_LIST_MAX_LIMIT = 500


@router.get("/tasks/{task_id}/plans")
def list_task_plans(
    request: Request,
    task_id: str,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    """Plans belonging to a task (oldest first). Lets the right rail resume an
    existing task's plan; empty list (not 404) when the task has no plans yet.
    LT-13: limit/offset are optional -- omitting them preserves the prior
    full-history behavior for existing callers."""
    repo = request.app.state.plan_repo
    bounded_limit = None if limit is None else max(1, min(int(limit), _PLAN_LIST_MAX_LIMIT))
    bounded_offset = max(0, int(offset))
    plans = repo.list_plans_for_task(task_id, limit=bounded_limit, offset=bounded_offset)
    payload = {"plans": [_plan_payload(request, plan)["plan"] for plan in plans]}
    if bounded_limit is not None or bounded_offset:
        total = repo.count_plans_for_task(task_id)
        payload["total"] = total
        payload["limit"] = bounded_limit
        payload["offset"] = bounded_offset
        payload["has_more"] = bounded_offset + len(plans) < total
    return payload


@router.get("/plans/{plan_id}")
def get_plan(request: Request, plan_id: str) -> dict:
    return _load_plan_payload(request, plan_id)


@router.post("/plans/{plan_id}/confirm")
def confirm_plan(
    request: Request,
    plan_id: str,
    body: PlanConfirmationRequest,
) -> dict:
    plan = _load_plan(request, plan_id)
    _reject_agent_generic_confirmation(request, plan)
    try:
        request.app.state.plan_repo.confirm_plan(
            plan_id,
            expected_plan_status=body.expected_plan_status,
            expected_plan_revision=body.expected_plan_revision,
            expected_plan_fingerprint=body.expected_plan_fingerprint,
        )
    except PlanNotFoundError as exc:
        raise not_found(exception_detail(exc)) from exc
    except (IllegalPlanTransition, ConflictError) as exc:
        raise conflict(exception_detail(exc)) from exc
    plan = _load_plan(request, plan_id)
    _dispatch_platform_hook(
        getattr(request.app.state, "hook_dispatcher", None),
        "plan.confirmed",
        {"task_id": plan.task_id, "plan_id": plan.id},
        task_id=plan.task_id,
    )
    return _plan_payload(request, plan)


@router.post("/plans/{plan_id}/run", status_code=202)
def run_plan(
    request: Request, plan_id: str, background_tasks: BackgroundTasks,
    body: RunPlanRequest | None = None,
) -> dict:
    plan = _load_plan(request, plan_id)
    if plan.status not in {PlanStatus.CONFIRMED, PlanStatus.AWAITING_CONFIRM, PlanStatus.RUNNING}:
        raise conflict(f"plan is not runnable: {plan.status.value}")
    fingerprint = body.expected_plan_fingerprint if body is not None else None
    if fingerprint is not None and plan_fingerprint(plan) != fingerprint:
        raise conflict("计划快照已变化，请刷新后继续。")
    job_id = _start_plan_job(request, plan.task_id)
    background_tasks.add_task(
        _run_plan_job,
        job_id,
        _db_path(request),
        request.app.state.plan_executor,
        plan_id,
        fingerprint,
    )
    return {"ok": True, "plan_id": plan_id, "job_id": job_id, "status": plan.status.value}


@router.post("/plans/{plan_id}/steps/{step_id}/confirm", status_code=202)
def confirm_step(
    request: Request,
    plan_id: str,
    step_id: str,
    body: StepConfirmationRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    plan = _load_plan(request, plan_id)
    _reject_agent_generic_confirmation(request, plan)
    step = next((item for item in plan.steps if item.id == step_id), None)
    if step is None:
        raise not_found("step not found")
    governance_service = getattr(request.app.state, "governance_service", None)
    if governance_service is not None:
        try:
            requires_human_decision = governance_service.requires_human_decision(step)
        except AuthorizationError as exc:
            raise conflict(exception_detail(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise unprocessable(exception_detail(exc)) from exc
        if requires_human_decision:
            raise conflict(
                "this step requires the dedicated human decision endpoint"
            )
    job_id = _start_plan_job(request, plan.task_id)
    try:
        request.app.state.plan_repo.confirm_step(
            step_id,
            expected_plan_status=body.expected_plan_status,
            expected_plan_revision=body.expected_plan_revision,
            expected_plan_fingerprint=body.expected_plan_fingerprint,
            expected_step_fingerprint=body.expected_step_fingerprint,
        )
    except KeyError as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise not_found(exception_detail(exc)) from exc
    except ConflictError as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise conflict(exception_detail(exc)) from exc
    background_tasks.add_task(
        _run_plan_job,
        job_id,
        _db_path(request),
        request.app.state.plan_executor,
        plan_id,
    )
    return {"ok": True, "plan_id": plan_id, "step_id": step_id, "job_id": job_id}


@router.post(
    "/plans/{plan_id}/steps/{step_id}/decisions",
    status_code=202,
)
def decide_step(
    request: Request,
    plan_id: str,
    step_id: str,
    body: HumanPlanStepDecisionRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    """Record an immutable, server-attributed human decision for one gate."""

    plan = _load_plan(request, plan_id)
    if not any(step.id == step_id for step in plan.steps):
        raise not_found("step not found")
    principal = getattr(request.state, "local_principal", None)
    if principal is None:
        raise forbidden("a server-issued local session principal is required")
    service = request.app.state.governance_service
    if body.decision == "reject":
        try:
            grant = service.reject_step(
                plan_id=plan_id,
                step_id=step_id,
                principal=principal,
                reason=body.reason,
                expected_plan_revision=body.expected_plan_revision,
                expected_plan_status=body.expected_plan_status,
                expected_plan_fingerprint=body.expected_plan_fingerprint,
                expected_step_fingerprint=body.expected_step_fingerprint,
            )
        except AuthorizationError as exc:
            raise conflict(exception_detail(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise unprocessable(exception_detail(exc)) from exc
        return {
            "ok": True,
            "decision": "reject",
            "decision_id": grant.decision.id,
            "approval_id": None,
            "principal_id": principal.id,
            "task_id": plan.task_id,
            "plan_id": plan_id,
            "step_id": step_id,
            "job_id": None,
        }

    job_id = _start_plan_job(request, plan.task_id)
    try:
        grant = service.authorize_step(
            plan_id=plan_id,
            step_id=step_id,
            principal=principal,
            reason=body.reason,
            expected_plan_revision=body.expected_plan_revision,
            expected_plan_status=body.expected_plan_status,
            expected_plan_fingerprint=body.expected_plan_fingerprint,
            expected_step_fingerprint=body.expected_step_fingerprint,
        )
    except AuthorizationError as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise conflict(exception_detail(exc)) from exc
    except (TypeError, ValueError) as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise unprocessable(exception_detail(exc)) from exc
    background_tasks.add_task(
        _run_plan_job,
        job_id,
        _db_path(request),
        request.app.state.plan_executor,
        plan_id,
    )
    return {
        "ok": True,
        "decision": "approve",
        "decision_id": grant.decision.id,
        "approval_id": None if grant.approval is None else grant.approval.id,
        "principal_id": principal.id,
        "task_id": plan.task_id,
        "plan_id": plan_id,
        "step_id": step_id,
        "job_id": job_id,
    }


@router.post("/plans/{plan_id}/steps/{step_id}/retry", status_code=202)
def retry_step(
    request: Request,
    plan_id: str,
    step_id: str,
    background_tasks: BackgroundTasks,
    body: RetryStepRequest | None = None,
) -> dict:
    plan = _load_plan(request, plan_id)
    job_id = _start_plan_job(request, plan.task_id)
    try:
        reset_step_ids = request.app.state.plan_repo.retry_failed_step(
            plan_id,
            step_id,
            inputs=None if body is None else body.inputs,
        )
    except KeyError as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise not_found("step not found") from exc
    except ConflictError as exc:
        _fail_plan_job(_db_path(request), job_id, exc)
        raise conflict(exception_detail(exc)) from exc
    background_tasks.add_task(
        _run_plan_job,
        job_id,
        _db_path(request),
        request.app.state.plan_executor,
        plan_id,
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "step_id": step_id,
        "reset_step_ids": reset_step_ids,
        "job_id": job_id,
    }


@router.post("/plans/{plan_id}/reconcile")
def reconcile_execution(request: Request, plan_id: str, body: ReconcileExecutionRequest) -> dict:
    _load_plan(request, plan_id)
    try:
        result = request.app.state.plan_executor.reconcile_execution(
            plan_id,
            body.target_id,
            actor_id=getattr(getattr(request.state, "local_principal", None), "id", None),
        )
    except PermissionError as exc:
        raise forbidden(str(exc)) from exc
    except (ConflictError, ValueError, KeyError) as exc:
        raise conflict(exception_detail(exc)) from exc
    payload = _load_plan_payload(request, plan_id)
    payload["reconciliation_result"] = result
    return payload


@router.post("/plans/{plan_id}/resume-completion")
def resume_completion(request: Request, plan_id: str, body: ReconcileExecutionRequest) -> dict:
    _load_plan(request, plan_id)
    try:
        result = request.app.state.plan_executor.resume_completion(
            plan_id,
            body.target_id,
            actor_id=getattr(getattr(request.state, "local_principal", None), "id", None),
        )
    except PermissionError as exc:
        raise forbidden(str(exc)) from exc
    except (ConflictError, ValueError, KeyError) as exc:
        raise conflict(exception_detail(exc)) from exc
    payload = _load_plan_payload(request, plan_id)
    payload["reconciliation_result"] = result
    return payload


@router.post("/plans/{plan_id}/cancel")
def cancel_plan(request: Request, plan_id: str) -> dict:
    repo = request.app.state.plan_repo
    _load_plan(request, plan_id)
    try:
        repo.set_plan_status(plan_id, PlanStatus.CANCELLED)
    except PlanNotFoundError as exc:
        raise not_found(exception_detail(exc)) from exc
    except (IllegalPlanTransition, ConflictError) as exc:
        raise conflict(exception_detail(exc)) from exc
    # Cancellation is cooperative: the executor checkpoints the plan status
    # and finishes the exact job row that owns its execution lease. Jobs do not
    # currently carry a plan id, so ending the latest task-level plan job here
    # could cancel another plan and would release the task lock while the old
    # callback was still running.
    return _load_plan_payload(request, plan_id)


def _load_plan_payload(request: Request, plan_id: str) -> dict:
    return _plan_payload(request, _load_plan(request, plan_id))


def _load_plan(request: Request, plan_id: str):
    try:
        plan = request.app.state.plan_repo.load_plan(plan_id)
        if any(step.tool_ref.plugin == "strategy" and step.tool_ref.tool == "post_loan_collection_scorecard"
               for step in plan.steps):
            require_native_read(request, plan_id=plan_id)
        return plan
    except PlanNotFoundError as exc:
        raise not_found(exception_detail(exc)) from exc


def _plan_payload(request: Request, plan) -> dict:
    require_native_read(request, plan_id=plan.id)
    payload = plan_to_dict(plan)
    from marvis.orchestrator.business_acceptance import stored_business_review

    payload.update(stored_business_review(request.app.state.plan_repo, plan.id))
    snapshot = {
        "expected_plan_status": plan.status.value,
        "expected_plan_revision": int(plan.replan_count),
        "expected_plan_fingerprint": plan_fingerprint(plan),
    }
    payload["confirmation_snapshot"] = snapshot
    step_payloads = payload.get("steps") or []
    for step_payload, step in zip(step_payloads, plan.steps, strict=True):
        step_payload["confirmation_snapshot"] = {
            **snapshot,
            "expected_step_fingerprint": plan_step_confirmation_fingerprint(
                step,
                confirmed=request.app.state.plan_repo.is_step_confirmed(step.id),
            ),
        }
    _attach_failure_envelopes(payload, request.app.state.plan_repo)
    reconciler = getattr(getattr(request.app.state, "plan_executor", None), "reconciler", None)
    if reconciler is not None:
        payload["reconciliation"] = reconciler.describe(plan)
    _attach_running_step_started_at(request, payload, plan.id)
    _attach_step_run_durations(request, payload, plan.id)
    payload["sub_agents"] = [
        _sub_agent_payload(sub)
        for sub in request.app.state.plan_repo.list_sub_agents_for_plan(plan.id)
    ]
    return {"plan": payload}


def _reject_agent_generic_confirmation(request: Request, plan) -> None:
    """Agent plans must pass through the semantic/typed turn boundary.

    The generic endpoints remain available to manual/API clients, but cannot be
    used as a shortcut around the Agent's independent intent review.
    """

    try:
        task = TaskRepository(_db_path(request)).get_task(plan.task_id)
    except KeyError as exc:
        raise not_found("task not found") from exc
    if str(task.run_mode or "").strip().lower() == "agent":
        raise conflict(
            "agent plans must be confirmed through the task agent message endpoint"
        )


def _attach_step_run_durations(request: Request, payload: dict, plan_id: str) -> None:
    """Expose each finished step's latest attempt duration.

    The conversation's activity list (2026-10-14 redesign, D11) shows how long
    each step took; the value is the platform-recorded ``duration_ms``.
    """
    timings = request.app.state.plan_repo.latest_step_run_timings(plan_id)
    for step in payload.get("steps") or []:
        run = timings.get(str(step.get("id") or ""))
        if not run or run.get("status") == "running":
            continue
        duration = run.get("duration_ms")
        if isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0:
            step["last_run_duration_ms"] = duration


def _attach_running_step_started_at(request: Request, payload: dict, plan_id: str) -> None:
    """Attach run timing and latest progress to currently running steps."""
    steps = payload.get("steps") or []
    running_step_ids = {
        str(step.get("id") or "") for step in steps if step.get("status") == StepStatus.RUNNING.value
    }
    if not running_step_ids:
        return
    running_runs = request.app.state.plan_repo.list_running_step_runs(plan_id)
    run_by_step: dict[str, dict] = {}
    for run in running_runs:
        step_id = str(run.get("step_id") or "")
        if step_id not in running_step_ids:
            continue
        # ORDER BY started_at ASC in list_running_step_runs; keep the earliest
        # attempt's start time per step.
        run_by_step.setdefault(step_id, run)
    for step in steps:
        step_id = str(step.get("id") or "")
        run = run_by_step.get(step_id)
        if run is None:
            continue
        started_at = str(run.get("started_at") or "")
        if started_at:
            step["started_at"] = started_at
        progress = run.get("progress")
        if isinstance(progress, dict) and progress:
            step["progress"] = progress
            step["progress_updated_at"] = run.get("progress_updated_at")


def _attach_failure_envelopes(payload: dict, repo=None) -> None:
    steps = payload.get("steps") or []
    workflow_pending = any(
        event.get("type") == "hook_completion_failed"
        for event in payload.get("loop_events") or []
        if isinstance(event, dict)
    )
    if repo is not None:
        workflow_pending = repo.workflow_completion_pending(str(payload.get("id") or ""))
    if workflow_pending:
        payload["failure_envelope"] = build_failure_envelope(
            plan_id=str(payload.get("id") or ""), step_id=None, run_seq=0,
            message="工作流完成动作尚未核对；已有结果和执行凭据已保留，当前流程暂停，不能直接重跑。",
            error_kind="completion_reconciliation", retryable=False,
        ).to_dict()
        payload["failure_envelope"]["suggested_actions"] = ["halt"]
    blocked = {
        str(step.get("id") or "") for step in steps
        if requires_effect_reconciliation(step.get("error"))
    }
    if repo is not None:
        blocked.update(repo.unreconciled_step_ids([step.get("id") for step in steps]))
    for step in steps:
        if step.get("status") != StepStatus.FAILED.value:
            continue
        reset_steps = _downstream_step_ids(steps, str(step.get("id") or ""))
        reconciliation_required = bool(blocked.intersection(reset_steps))
        native_error_kind = None
        native_failure = getattr(repo, "latest_failed_step_run_error_kind", None)
        if not reconciliation_required and callable(native_failure):
            native_error_kind = native_failure(str(step.get("id") or ""))
        execution_halt = {"search_paused": "paused", "search_cancelled": "cancelled"}.get(native_error_kind)
        if execution_halt:
            step["execution_halt"] = execution_halt
        detail = f"「{step.get('title') or step.get('id') or '步骤'}」失败:{step.get('error') or '执行中断。'}"
        step["failure_envelope"] = build_failure_envelope(
            plan_id=str(payload.get("id") or ""),
            step_id=str(step.get("id") or "") or None,
            run_seq=0,
            message=detail,
            step_inputs=step.get("inputs") if not reconciliation_required and isinstance(step.get("inputs"), dict) else None,
            downstream_reset_steps=tuple(reset_steps) if not reconciliation_required else (),
            error_kind="completion_reconciliation" if reconciliation_required else native_error_kind if execution_halt else "execution",
            retryable=not reconciliation_required and not execution_halt,
        ).to_dict()
        if reconciliation_required or execution_halt:
            step["failure_envelope"]["suggested_actions"] = ["halt"]


def _downstream_step_ids(steps: list[dict], root_id: str) -> list[str]:
    if not root_id:
        return []
    reset_ids = {root_id}
    changed = True
    while changed:
        changed = False
        for step in steps:
            step_id = str(step.get("id") or "")
            if not step_id or step_id in reset_ids:
                continue
            depends_on = {str(item) for item in step.get("depends_on") or []}
            if depends_on.intersection(reset_ids):
                reset_ids.add(step_id)
                changed = True
    return [
        str(step.get("id"))
        for step in sorted(steps, key=lambda item: (int(item.get("index") or 0), str(item.get("id") or "")))
        if str(step.get("id") or "") in reset_ids
    ]


def _sub_agent_payload(sub) -> dict:
    return {
        "id": sub.id,
        "parent_task_id": sub.parent_task_id,
        "parent_step_id": sub.parent_step_id,
        "scope": sub.scope,
        "granted_tools": [
            {"plugin": ref.plugin, "tool": ref.tool, "version": ref.version}
            for ref in sub.granted_tools
        ],
        "context_budget": sub.context_budget,
        "status": sub.status.value,
        "result_ref": sub.result_ref,
    }


def _strategy_plan_entry_error(plan) -> dict | None:
    """Fail closed at the generic create-plan boundary for strategy tools.

    This is an entry guard, not the Phase 0B Runner/replan authorization state
    machine.  It prevents generic/novel/user templates from becoming an alternate
    route around today's governed built-ins while that broader invariant is built.
    """

    strategy_steps = [step for step in plan.steps if step.tool_ref.plugin == "strategy"]
    strategy_grants = [
        (step, ref)
        for step in plan.steps
        for ref in step.granted_tools
        if ref.plugin == "strategy"
    ]
    if not strategy_steps and not strategy_grants:
        return None

    strategy_tools = sorted(
        {step.tool_ref.tool for step in strategy_steps}
        | {ref.tool for _step, ref in strategy_grants}
    )
    trusted_template = (
        plan.source == "template"
        and plan.template_id in _TRUSTED_GENERIC_STRATEGY_TEMPLATE_IDS
    )
    if not trusted_template:
        return {
            "code": "strategy_plan_entry_not_allowed",
            "message": (
                "generic plan creation only accepts governed built-in strategy templates"
            ),
            "plan_source": plan.source,
            "template_id": plan.template_id,
            "strategy_tools": strategy_tools,
            "allowed_template_ids": sorted(_TRUSTED_GENERIC_STRATEGY_TEMPLATE_IDS),
        }

    granted_adoption_step_ids = {
        step.id for step, ref in strategy_grants if ref.tool == "adopt_strategy"
    }
    ungated_adoption_steps = [
        step.id
        for step in plan.steps
        if (
            step.tool_ref.plugin == "strategy"
            and step.tool_ref.tool == "adopt_strategy"
            and not step.needs_confirmation
        )
        or step.id in granted_adoption_step_ids
    ]
    if ungated_adoption_steps:
        return {
            "code": "strategy_adoption_confirmation_required",
            "message": "strategy adoption must remain behind an explicit confirmation gate",
            "template_id": plan.template_id,
            "step_ids": ungated_adoption_steps,
        }

    if plan.template_id == "strategy_development":
        contract_step = next(
            (
                step
                for step in strategy_steps
                if step.tool_ref.tool in {"tradeoff_view", "design_cutoff_bands"}
            ),
            None,
        )
        clarification = strategy_development_slot_clarification(
            {} if contract_step is None else contract_step.inputs
        )
        if clarification is not None:
            return clarification
    return None


def _task_context(task_id: str, body: CreatePlanRequest) -> dict:
    context = {"task_id": task_id}
    context.update(dict(body.task_context))
    context.update(dict(body.slots))
    return context


def _requested_tier(request: Request, tier_name: str | None):
    if tier_name:
        return resolve_tier(tier_name)
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        return resolve_tier(None)
    return tier_from_settings(settings)


def _start_plan_job(request: Request, task_id: str) -> str:
    try:
        return TaskRepository(_db_path(request)).start_job(task_id, PLAN_JOB_KIND)
    except ConflictError as exc:
        raise conflict(exception_detail(exc, message=ACTIVE_JOB_DETAIL)) from exc


def _run_plan_job(
    job_id: str, db_path: Path, executor, plan_id: str,
    expected_plan_fingerprint: str | None = None,
) -> None:
    repo = TaskRepository(db_path)
    if not repo.mark_job_running(job_id):
        return
    try:
        with heartbeat_job(repo, job_id):
            if expected_plan_fingerprint is not None and plan_fingerprint(
                PlanRepository(db_path).load_plan(plan_id)
            ) != expected_plan_fingerprint:
                raise ConflictError("计划快照已变化，请刷新后继续。")
            result = executor.run(plan_id)
    except (ConflictError, IllegalPlanTransition) as exc:
        try:
            cancelled = (
                PlanRepository(db_path).load_plan(plan_id).status
                == PlanStatus.CANCELLED
            )
        except Exception:
            cancelled = False
        if cancelled:
            repo.finish_job(job_id, status="cancelled")
            return
        repo.finish_job(
            job_id,
            status="failed",
            error_name=exc.__class__.__name__,
            error_value=str(exc),
            traceback=traceback.format_exc(),
        )
        raise
    except Exception as exc:
        repo.finish_job(
            job_id,
            status="failed",
            error_name=exc.__class__.__name__,
            error_value=str(exc),
            traceback=traceback.format_exc(),
        )
        raise
    if result.status == PlanStatus.FAILED:
        status = "failed"
    elif result.status == PlanStatus.CANCELLED:
        status = "cancelled"
    else:
        status = "succeeded"
    repo.finish_job(job_id, status=status)


def _dispatch_platform_hook(
    hook_dispatcher,
    event: str,
    payload: dict,
    *,
    task_id: str,
) -> None:
    if hook_dispatcher is None:
        return
    try:
        hook_dispatcher.dispatch(event, payload, task_id=task_id)
    except Exception as exc:
        logger.warning("platform hook dispatch failed for %s/%s: %s", event, task_id, exc)


def _fail_plan_job(db_path: Path, job_id: str, exc: Exception) -> None:
    TaskRepository(db_path).finish_job(
        job_id,
        status="failed",
        error_name=exc.__class__.__name__,
        error_value=str(exc),
        traceback="",
    )


def _db_path(request: Request) -> Path:
    settings = getattr(request.app.state, "settings", None)
    if settings is not None:
        return settings.db_path
    return request.app.state.plan_repo.db_path
