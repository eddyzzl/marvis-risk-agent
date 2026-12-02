import logging
import re
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Request
from marvis.error_codes import exception_detail
from marvis.errors import conflict, unprocessable
from marvis.routers.agent_message_idempotency import run_message_submission
from marvis.governance.http_reads import native_task_read_scope

from marvis.agent.service import (
    agent_rerun_stage,
    answer_chat_message,
    is_agent_advance_intent,
    is_agent_material_reselection_intent,
    is_agent_report_revision_intent,
    is_stop_validation_intent,
    saved_report_narrative_context,
    summarize_stage,
)
from marvis.agent.plan_message_composer import PlanMessageComposer
from marvis.agent.quick_replies import quick_reply, with_quick_replies
from marvis.agent.plan_driver import confirmation_is_explicitly_withheld, is_confirm
from marvis.agent.workflow_error_diagnostics import (
    enrich_workflow_error_diagnostic,
    failure_envelope_for_diagnostic,
)
from marvis.agent.strategy_setup import strategy_development_clarification
from marvis.agent.turn_handlers import (
    DRIVER_AGENT_TASK_TYPES,
    is_labeling_deterministic_turn,
    is_portfolio_deterministic_turn,
)
from marvis.agent.validation_app_service import (
    WIRED_AGENT_TASK_TYPES,
    add_and_stream_agent_message,
    agent_chat_evidence,
    agent_evidence,
    agent_memory_context,
    audit_agent_memory_use,
    capture_user_preference_memory,
    confirm_agent_report_conclusions,
    dispatch_agent_validation_job,
    dispatch_driver_turn,
    generate_word_conclusions,
    handle_agent_stop_message,
    is_agent_report_confirm_intent,
    is_agent_report_regenerate_intent,
    latest_pending_agent_report_draft,
    latest_report_draft_context,
    model_metadata,
    repo as agent_repo,
    require_agent_task,
    require_wired_agent_task_type,
    resolve_agent_model,
    resolve_driver_agent_client,
    review_validation_semantic_authorization,
)
from marvis.agent.validation_messages import format_conclusion_values
from marvis.repositories.validation_contracts import ValidationContractRevisionConflict
from marvis.agent.validation_repair import (
    STALE_COMMAND_REPLY,
    UNDO_UNAVAILABLE_REPLY,
    RepairStale,
    apply_repair_option,
    enrich_repair_reports,
    match_repair_command,
    repair_report_content,
    repair_undo_content,
    undo_repair,
)
from marvis.agent.validation_service import (
    require_agent_rerun_stage_reached,
    reset_agent_task_for_rerun,
)
from marvis.api_schemas import (
    AgentMessageRequest,
    AgentModelRequest,
    AgentReportDraftConfirmRequest,
    AgentReportDraftSaveRequest,
    StrategyTaskInputRequest,
)
from marvis.intent_commands import is_exact_rerun, is_rerun_and_continue, text_may_request_stop
from marvis.api_task_helpers import get_task_or_404, reject_if_task_has_active_job
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.domain import (
    TASK_TYPE_DATA_JOIN,
    TASK_TYPE_MODELING,
    TASK_TYPE_PORTFOLIO,
    TASK_TYPE_STRATEGY,
    TASK_TYPE_VALIDATION,
    TASK_TYPE_VALIDATION_BATCH,
    TASK_TYPE_VINTAGE,
    StrategyProfitInput,
    StrategyTaskInput,
)
from marvis.orchestrator.contracts import PlanStatus, StepStatus
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.state_machine import ConflictError
from marvis.validation_services.confirmation import confirm_unambiguous_batch_contracts
from marvis.validation_report_copy import (
    METRIC_REWRITE_REFUSAL,
    looks_like_accept_suggested_contracts,
    looks_like_metric_rewrite_request,
)


logger = logging.getLogger(__name__)
_UNTRUSTED_DOWNLOAD_PLANS_LOGGED: set[str] = set()

router = APIRouter(prefix="/api", tags=["validation-agent"])
# A generic "rewrite the report" turn maps to this exact parsed operation.
REGENERATE_REPORT_INSTRUCTION = "重新生成报告"


def _plan_message_composer(request: Request) -> PlanMessageComposer:
    """Build historical/recovery presentation with the same live trust roots."""

    plan_repo = request.app.state.plan_repo
    db_path = getattr(plan_repo, "db_path", None)
    if db_path is None:
        return PlanMessageComposer(load_output=plan_repo.load_step_output)
    trusted_db_path = Path(db_path).absolute()
    artifact_repo = TaskArtifactRepository(trusted_db_path)
    datasets_root = trusted_db_path.parent / "datasets"
    dataset_registry = DatasetRegistry(
        DatasetRepository(trusted_db_path),
        DataBackend(datasets_root),
        datasets_root,
    )
    return PlanMessageComposer(
        load_output=plan_repo.load_step_output,
        load_step_evidence=plan_repo.load_step_evidence,
        load_task_artifact=artifact_repo.get_for_task,
        load_dataset=dataset_registry.get,
        resolve_verified_dataset_path=dataset_registry.resolve_verified_path,
        tasks_root=trusted_db_path.parent / "tasks",
        db_path=trusted_db_path,
    )


def _domain_strategy_input(
    contract: StrategyTaskInputRequest | None,
) -> StrategyTaskInput | None:
    from marvis.business_acceptance import BusinessObjective
    if contract is None:
        return None
    profit = contract.profit
    domain_profit = (
        StrategyProfitInput(**profit.model_dump())
        if profit is not None
        else None
    )
    return StrategyTaskInput(
        entry_mode=contract.entry_mode,
        strategy_type=contract.strategy_type,
        objective=contract.objective,
        max_bad_rate=contract.max_bad_rate,
        min_approval_rate=contract.min_approval_rate,
        baseline_strategy_id=contract.baseline_strategy_id,
        profit=domain_profit,
        business_objective=BusinessObjective.from_dict(contract.business_objective) if contract.business_objective is not None else None,
    )


def _validate_confirmation_snapshot(payload: AgentMessageRequest) -> None:
    """Reject stale-control surfaces before any driver job or LLM call starts."""

    if payload.ui_action == "confirm_roles":
        # C1 is a source-file/content-bound pre-plan contract. Its historical
        # step id is not a PlanDriver confirmation and therefore has no plan
        # fingerprint; turn_handlers independently re-checks the C1 snapshot.
        if any(
            value is not None
            for value in (
                payload.expected_plan_id,
                payload.expected_plan_status,
                payload.expected_plan_revision,
                payload.expected_plan_fingerprint,
                payload.expected_step_fingerprint,
            )
        ):
            raise conflict("confirm_roles does not accept plan confirmation tokens")
        return

    plan_snapshot = (
        payload.expected_plan_status,
        payload.expected_plan_revision,
        payload.expected_plan_fingerprint,
    )
    has_any_snapshot = any(value is not None for value in plan_snapshot) or (
        payload.expected_step_fingerprint is not None
    )
    if payload.ui_action is None and not has_any_snapshot:
        # Free text is independently interpreted against the freshly loaded
        # gate. Legacy expected ids still prevent cross-gate routing; browser
        # snapshot tokens are mandatory for typed confirm controls below.
        return
    has_any_binding = bool(payload.expected_plan_id or payload.expected_step_id)
    if has_any_snapshot and not has_any_binding:
        raise conflict(
            "confirmation snapshot requires expected_plan_id"
        )
    if has_any_binding:
        if not payload.expected_plan_id or any(
            value is None for value in plan_snapshot
        ):
            raise conflict(
                "plan-bound controls require plan id, status, revision, and fingerprint"
            )
        if payload.expected_step_id and payload.expected_step_fingerprint is None:
            raise conflict(
                "step-bound controls require expected_step_fingerprint"
            )
        if payload.expected_step_fingerprint is not None and not payload.expected_step_id:
            raise conflict(
                "expected_step_fingerprint requires expected_step_id"
            )

    if payload.ui_action == "start_plan" and not payload.expected_plan_id:
        raise conflict("start_plan requires a rendered plan snapshot")
    step_actions = {
        "confirm_dedup",
        "apply_join_keys",
        "exclude_join_feature",
        "confirm_features",
        "adjust_screen_thresholds",
        "confirm_feature_binning",
        "apply_modeling_setup",
        "confirm_adoption",
        "confirm_gate",
    }
    if payload.ui_action in step_actions and not payload.expected_step_id:
        raise conflict(
            f"{payload.ui_action} requires a rendered step snapshot"
        )


def _validate_ui_action_contract(payload: AgentMessageRequest) -> None:
    """Validate every rendered control as a discriminated command."""

    action = payload.ui_action
    if action is None:
        return
    adjust = payload.adjust_params
    if action == "confirm_roles":
        if any(
            value is not None
            for value in (payload.selection, payload.dedup_strategies, adjust)
        ):
            raise unprocessable("confirm_roles 不接受计划步骤调整字段。")
        return
    if action == "start_plan":
        if payload.expected_step_id is not None or any(
            value is not None
            for value in (payload.selection, payload.dedup_strategies, adjust)
        ):
            raise unprocessable("start_plan 只能确认当前计划总览。")
        return
    if action == "confirm_dedup":
        if (
            not payload.dedup_strategies
            or payload.selection is not None
            or adjust is not None
        ):
            raise unprocessable("confirm_dedup 必须且只能提交非空去重策略。")
        return
    if action == "apply_join_keys":
        if (
            not isinstance(adjust, dict)
            or set(adjust) != {"key_overrides"}
            or not isinstance(adjust.get("key_overrides"), dict)
            or not adjust["key_overrides"]
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable("apply_join_keys 必须且只能提交非空 key_overrides。")
        return
    if action == "exclude_join_feature":
        if (
            not isinstance(adjust, dict)
            or set(adjust) != {"exclude_join_feature_id"}
            or not str(adjust.get("exclude_join_feature_id") or "").strip()
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable(
                "exclude_join_feature 必须且只能提交一个特征表标识。"
            )
        return
    if action == "confirm_features":
        if (
            not payload.selection
            or payload.dedup_strategies is not None
            or adjust is not None
        ):
            raise unprocessable("confirm_features 必须且只能提交已审核特征集合。")
        return
    if action == "adjust_screen_thresholds":
        allowed = {"leakage_ks", "max_missing_rate"}
        if (
            not isinstance(adjust, dict)
            or not adjust
            or not set(adjust).issubset(allowed)
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable("adjust_screen_thresholds 只能提交筛选阈值。")
        return
    if action == "confirm_feature_binning":
        if (
            not isinstance(adjust, dict)
            or set(adjust) != {"features", "bins"}
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable("confirm_feature_binning 必须提交 features 与 bins。")
        return
    if action == "apply_modeling_setup":
        allowed = {
            "target_type",
            "recipes",
            "n_trials",
            "sample_weight_col",
            "woe_weight_mode",
            "split_config",
        }
        if (
            not isinstance(adjust, dict)
            or not adjust
            or not set(adjust).issubset(allowed)
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable("apply_modeling_setup 只能提交建模规格调整。")
        return
    if action == "confirm_adoption":
        if (
            not isinstance(adjust, dict)
            or set(adjust) != {"adoption_reason"}
            or not str(adjust.get("adoption_reason") or "").strip()
            or payload.selection is not None
            or payload.dedup_strategies is not None
        ):
            raise unprocessable("confirm_adoption 必须且只能提交采纳理由。")
        return
    if action == "confirm_gate":
        if payload.dedup_strategies is not None or payload.selection is not None:
            raise unprocessable("confirm_gate 不接受去重策略或特征集合。")
        if adjust is not None and set(adjust) not in (
            {"decisions"},
            {"selected_experiment_id"},
            {"selected_experiment_id", "refit_on_train_plus_test"},
        ):
            raise unprocessable("confirm_gate 的结构化字段与当前动作不匹配。")
        if (
            adjust is not None
            and adjust.get("refit_on_train_plus_test") is not None
            and type(adjust["refit_on_train_plus_test"]) is not bool
        ):
            raise unprocessable("refit_on_train_plus_test 必须是布尔值 true 或 false。")


def _report_revision_clarification(content: str) -> tuple[str, str] | None:
    """Reject an unparseable revision before any reset, job or new draft card.

    The background stage parses the same approved instruction; refusing here
    keeps the current draft and report fields untouched.
    """
    from marvis.llm_outbound import OutboundContextError
    from marvis.llm_outbound_instructions import user_instruction
    from marvis.llm_outbound_revision import report_revision_request

    try:
        report_revision_request(user_instruction(content))
    except OutboundContextError as exc:
        return str(exc), str(getattr(exc, "code", "") or "unapproved_instruction")
    return None


@router.get("/tasks/{task_id}/agent/messages")
@native_task_read_scope
def get_agent_messages(
    task_id: str,
    request: Request,
    after_id: str | None = None,
    limit: int | None = None,
) -> dict:
    repo = agent_repo(request)
    get_task_or_404(repo, task_id)
    bounded_limit = None if limit is None else max(1, min(int(limit), 500))
    cursor_found = bool(after_id and repo.has_agent_message(task_id, after_id))
    query_limit = bounded_limit + 1 if bounded_limit is not None else None
    messages = repo.list_agent_messages(task_id, after_id=after_id, limit=query_limit)
    _enrich_historical_result_download(request, task_id, messages)
    _enrich_historical_workflow_errors(messages)
    # Incremental pages cannot see an earlier report; the client derives the
    # undone state from its full timeline as well.
    enrich_repair_reports(messages)
    # V2 workflow repair reports: whether the newest one can still be undone
    # (marvis/agent/workflow_repair.py; computed on read, never persisted).
    from marvis.agent.workflow_repair import annotate_workflow_repair_reports

    annotate_workflow_repair_reports(
        request.app.state.settings, request.app.state.plan_repo, task_id, messages
    )
    _enrich_current_plan_gate(request, task_id, messages)
    has_more = False
    if bounded_limit is not None and len(messages) > bounded_limit:
        has_more = True
        messages = messages[:bounded_limit]
    from marvis.api_memory_reference_payloads import enrich_message_memory_references
    from marvis.agent_memory.store import AgentMemoryStore

    enrich_message_memory_references(
        repo, AgentMemoryStore(request.app.state.settings.db_path), messages
    )
    from marvis.agent.presenters.table_presentation import enrich_message_tables

    enrich_message_tables(
        messages, workspace=request.app.state.settings.workspace, task_id=task_id
    )
    return {
        "messages": messages,
        "incremental": cursor_found,
        "has_more": has_more,
        "limit": bounded_limit,
    }


def _enrich_current_plan_gate(
    request: Request,
    task_id: str,
    messages: list[dict],
) -> None:
    """Recover the actionable gate after a raw plan-step retry.

    The editable retry form deliberately uses the plan endpoint so it can
    replace failed-step inputs. That executor path can stop at the next
    ``awaiting_confirm`` step without passing through ``PlanDriver``'s message
    composer, leaving the plan rail healthy but the middle workspace with no
    gate control. Expose a transient, deterministic gate message on read while
    keeping the persisted audit transcript unchanged.
    """

    plans = request.app.state.plan_repo.list_plans_for_task(task_id)
    if not plans:
        return
    plan = plans[-1]
    if plan.status != PlanStatus.AWAITING_CONFIRM:
        return
    gate = next(
        (
            step
            for step in sorted(plan.steps, key=lambda item: (item.index, item.id))
            if step.status == StepStatus.AWAITING_CONFIRM
        ),
        None,
    )
    if gate is None:
        return

    # Check the complete persisted transcript, not only this incremental page.
    # Otherwise polling with ``after_id=<current gate>`` would fabricate a
    # duplicate gate whenever the legitimate response page is empty.
    persisted = agent_repo(request).list_agent_messages(task_id)
    last_failure_index = -1
    last_current_gate_index = -1
    for index, message in enumerate(persisted):
        if message.get("role") != "assistant":
            continue
        metadata = message.get("metadata") or {}
        failure_envelope = metadata.get("failure_envelope") or {}
        message_plan_id = str(
            metadata.get("plan_id") or failure_envelope.get("plan_id") or ""
        )
        if (
            metadata.get("error") or metadata.get("error_diagnostic")
        ) and message_plan_id in {"", plan.id}:
            last_failure_index = index
        if (
            not metadata.get("error")
            and metadata.get("kind") == "gate"
            and str(metadata.get("plan_id") or "") == plan.id
            and str(metadata.get("step_id") or "") == gate.id
        ):
            last_current_gate_index = index
    if last_current_gate_index > last_failure_index:
        # A user turn after the gate consumes its interaction slot in the UI.
        # If the plan nevertheless remains on the same awaiting-confirm step
        # (for example an older client sent descriptive prose that was not
        # recognized as a canonical confirmation), the persisted gate is now
        # historical/read-only. Re-emit it transiently at the end so the user
        # always has a recovery action instead of a dead-end conversation.
        consumed_without_progress = any(
            index > last_current_gate_index and message.get("role") == "user"
            for index, message in enumerate(persisted)
        )
        if not consumed_without_progress:
            return

    composer = _plan_message_composer(request)
    recovered = composer.gate_message(plan, gate, run_seq=0)
    messages.append(
        {
            "id": f"recovered-gate:{plan.id}:{gate.id}:{plan.updated_at}",
            "task_id": task_id,
            "role": "assistant",
            "stage": "chat",
            "content": recovered.content,
            "created_at": plan.updated_at,
            "metadata": {
                **recovered.metadata,
                "recovered_from_plan": True,
            },
        }
    )


def _enrich_historical_workflow_errors(messages: list[dict]) -> None:
    """Upgrade old generic failure cards without rewriting their audit records."""

    for message in messages:
        metadata = message.get("metadata") or {}
        diagnostic = metadata.get("error_diagnostic")
        if not isinstance(diagnostic, dict):
            continue
        enriched = enrich_workflow_error_diagnostic(diagnostic)
        if enriched == diagnostic:
            continue
        generated_envelope = failure_envelope_for_diagnostic(enriched)
        existing_envelope = metadata.get("failure_envelope")
        if isinstance(existing_envelope, dict):
            generated_envelope.update(existing_envelope)
            generated_envelope.update(
                {
                    "error_kind": enriched.get(
                        "error_kind", generated_envelope["error_kind"]
                    ),
                    "message": enriched.get("summary", generated_envelope["message"]),
                    "retryable": bool(enriched.get("retryable", True)),
                    "suggested_actions": list(enriched.get("actions") or []),
                }
            )
        message["metadata"] = {
            **metadata,
            "error_diagnostic": enriched,
            "failure_envelope": generated_envelope,
        }


def _enrich_historical_result_download(
    request: Request,
    task_id: str,
    messages: list[dict],
) -> None:
    """Attach a transient download contract to old successful driver messages.

    Older tasks either persisted the result dataset only inside plan-step output
    or predate workflow-specific download copy.  The audit message remains
    untouched; the API response is enriched on read so a reload receives the
    same typed download action as a newly completed task.
    """
    plans = request.app.state.plan_repo.list_plans_for_task(task_id)
    plans_by_id = {str(item.id): item for item in plans}
    composer = None
    for completion in messages:
        if (
            completion.get("role") != "assistant"
            or "计划已全部完成" not in str(completion.get("content") or "")
        ):
            continue
        metadata = dict(completion.get("metadata") or {})
        existing = metadata.pop("result_dataset", None)
        completion["metadata"] = metadata
        plan_id = str(metadata.get("plan_id") or "").strip()
        plan = plans_by_id.get(plan_id)
        if plan is None:
            continue
        if composer is None:
            composer = _plan_message_composer(request)
        try:
            recovered = composer.latest_result_dataset_metadata(plan)
        except ConflictError:
            # An untrusted result binding means no download is offered for
            # that plan; it must not take the whole conversation down (500).
            # The client polls this list, so the warning is logged once per plan.
            if plan_id not in _UNTRUSTED_DOWNLOAD_PLANS_LOGGED:
                _UNTRUSTED_DOWNLOAD_PLANS_LOGGED.add(plan_id)
                logger.warning(
                    "historical result download skipped: untrusted binding task_id=%s plan_id=%s",
                    task_id,
                    plan_id,
                    exc_info=True,
                )
            continue
        if recovered is None:
            continue
        completion["metadata"] = {
            **metadata,
            "result_dataset": {
                **recovered,
                **(
                    {"recovered_from_plan": True}
                    if not isinstance(existing, dict)
                    or not str(existing.get("dataset_id") or "").strip()
                    else {}
                ),
            },
        }


@router.post("/tasks/{task_id}/agent/start", status_code=202)
@native_task_read_scope
def start_agent_task(
    task_id: str,
    payload: AgentModelRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    require_wired_agent_task_type(task, WIRED_AGENT_TASK_TYPES)
    if task.task_type in DRIVER_AGENT_TASK_TYPES:
        # The first risk-analysis turn is a deterministic intake question and
        # must be visible immediately after task creation, even before any
        # material (or model call) exists. Later turns keep the normal Agent
        # contract and resolve the configured LLM before a plan is driven.
        is_initial_deterministic_setup = task.task_type in {
            TASK_TYPE_VINTAGE,
            TASK_TYPE_PORTFOLIO,
        } and not repo.list_agent_messages(task.id, limit=1)
        agent_client = (
            None
            if is_initial_deterministic_setup
            else resolve_driver_agent_client(request, task, payload)
        )
        return dispatch_driver_turn(
            request,
            repo,
            task,
            user_text=None,
            agent_client=agent_client,
            acceptance_mode=payload.acceptance_mode,
            recovery_model_id=payload.model_id,
            recovery_effort=payload.effort,
        )
    model_profile = resolve_agent_model(request, payload.model_id, payload.effort)
    return dispatch_agent_validation_job(
        repo_=repo,
        task=task,
        settings=request.app.state.settings,
        model_profile=model_profile,
        acceptance_mode=payload.acceptance_mode,
        background_tasks=background_tasks,
    )


def _handle_validation_repair_command(
    request: Request,
    repo,
    task,
    *,
    content: str,
    payload: AgentMessageRequest,
    background_tasks: BackgroundTasks,
) -> dict | None:
    """Run a repair the latest failure card offered, or undo the last one.

    Only the exact offered command counts (``match_repair_command``); free
    text never triggers a repair. B-line spec 2026-10-16 §5.5.
    """

    matched = match_repair_command(repo.list_agent_messages(task.id), content)
    if matched is None:
        return None
    if matched[0] != "stale":
        reject_if_task_has_active_job(repo, task.id)
    settings = request.app.state.settings
    model_profile = resolve_agent_model(request, payload.model_id, payload.effort)
    kind = matched[0]
    user_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=content,
        metadata={
            **model_metadata(model_profile),
            "intent": "validation_repair_undo" if kind == "undo" else "validation_repair",
        },
    )
    capture_user_preference_memory(request, task.id, user_message)

    def reply(content: str) -> dict:
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content=content,
            metadata={**model_metadata(model_profile), "intent": "validation_repair"},
        )
        return {
            "task_id": task.id,
            "status": "message_saved",
            "messages": repo.list_agent_messages(task.id),
        }

    if kind == "stale":
        # Never fall through: the words name a repair nothing will execute.
        return reply(UNDO_UNAVAILABLE_REPLY if matched[1] == "undo" else STALE_COMMAND_REPLY)

    def rerun(stage: str | None) -> dict:
        latest = repo.get_task(task.id)
        if stage is not None:
            latest = reset_agent_task_for_rerun(repo, task.id, stage)
        return dispatch_agent_validation_job(
            repo_=repo,
            task=latest,
            settings=settings,
            model_profile=model_profile,
            acceptance_mode=payload.acceptance_mode,
            background_tasks=background_tasks,
            forced_stage=stage,
        )

    if kind == "undo":
        undo = undo_repair(settings, task, matched[1])
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="scan",
            content=repair_undo_content(undo),
            metadata={**model_metadata(model_profile), "repair_undo": undo},
        )
        return rerun("scan")

    option, source = matched[1], matched[2]
    if option.get("id") == "rerun_pmml_scoring":
        return rerun("reproducibility")
    diagnostic = (source.get("metadata") or {}).get("error_diagnostic") or {}
    try:
        report = apply_repair_option(
            settings,
            task,
            option,
            finding=str(diagnostic.get("summary") or ""),
            source_message_id=str(source.get("id") or "") or None,
        )
    except (RepairStale, ValidationContractRevisionConflict):
        return reply(
            "字段确认已经变了，这个办法不再适用，平台没有做任何改动；请按最新的字段确认卡操作。"
        )
    except (OSError, TypeError, ValueError) as exc:
        return reply(f"这个办法没能执行，平台没有做任何改动：{str(exc)[:300]}")
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage=str(diagnostic.get("stage") or "scan"),
        content=repair_report_content(report),
        metadata={**model_metadata(model_profile), "repair_report": report},
    )
    if not report["verified"]:
        return {
            "task_id": task.id,
            "status": "message_saved",
            "messages": repo.list_agent_messages(task.id),
        }
    # A field alias changes the scanned contract; a time-column switch
    # already confirmed it, so the next stage (PMML scoring) follows.
    return rerun("scan" if option.get("id") == "map_fields" else None)


@router.post("/tasks/{task_id}/agent/messages", status_code=202)
@native_task_read_scope
def post_agent_message(
    task_id: str,
    payload: AgentMessageRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    repo = agent_repo(request)
    get_task_or_404(repo, task_id)
    return run_message_submission(
        repo, task_id, payload=payload,
        operation=lambda: _post_agent_message_once(
            task_id, payload, request, background_tasks, repo=repo,
        ),
    )


def _dispatch_agent_driver_message(
    request: Request,
    repo,
    task,
    *,
    payload: AgentMessageRequest,
    content: str,
    strategy_input: StrategyTaskInput | None,
    business_objective,
    business_objective_provided: bool,
) -> dict:
    """Forward one validated turn; driver services own its messages and job lease."""
    # A typed UI or Candidate Lab request is already executable user input.
    # It must remain usable in agent mode without resolving or calling an LLM.
    agent_client = (
        None
        if (
            payload.ui_action is not None
            or payload.strategy_request is not None
            or payload.portfolio_request is not None
            or payload.labeling_request is not None
            or payload.model_monitoring_request is not None
            or payload.model_diagnostic_request is not None
            or payload.feature_preprocessing_request is not None
            or payload.feature_diagnostic_request is not None
            or payload.post_loan_request is not None
            or payload.reject_inference_request is not None
            or payload.calibration_request is not None
            or payload.bad_definition_request is not None
            or payload.feature_factory_request is not None
            or is_labeling_deterministic_turn(
                repo,
                request.app.state.plan_repo,
                task,
                content,
            )
            or is_portfolio_deterministic_turn(
                repo,
                request.app.state.plan_repo,
                task,
                content,
            )
        )
        else resolve_driver_agent_client(request, task, payload)
    )
    return dispatch_driver_turn(
        request,
        repo,
        task,
        user_text=content,
        agent_client=agent_client,
        acceptance_mode=payload.acceptance_mode,
        selection=payload.selection,
        dedup_strategies=payload.dedup_strategies,
        adjust_params=payload.adjust_params,
        expected_step_id=payload.expected_step_id,
        expected_plan_id=payload.expected_plan_id,
        expected_plan_status=payload.expected_plan_status,
        expected_plan_revision=payload.expected_plan_revision,
        expected_plan_fingerprint=payload.expected_plan_fingerprint,
        expected_step_fingerprint=payload.expected_step_fingerprint,
        ui_action=payload.ui_action,
        strategy_input=strategy_input,
        business_objective=business_objective,
        business_objective_provided=business_objective_provided,
        strategy_request=(
            None
            if payload.strategy_request is None
            else payload.strategy_request.model_dump(
                mode="python",
                exclude_none=True,
            )
        ),
        portfolio_request=(
            None
            if payload.portfolio_request is None
            else payload.portfolio_request.model_dump(
                mode="python",
                exclude_none=True,
            )
        ),
        labeling_request=(
            None
            if payload.labeling_request is None
            else payload.labeling_request.model_dump(
                mode="python",
                exclude_none=True,
            )
        ),
        model_monitoring_request=(
            None if payload.model_monitoring_request is None
            else payload.model_monitoring_request.model_dump(exclude_none=True)
        ),
        model_diagnostic_request=(
            None if payload.model_diagnostic_request is None
            else payload.model_diagnostic_request.model_dump(exclude_none=True, exclude_unset=True)
        ),
        calibration_request=(
            None if payload.calibration_request is None
            else payload.calibration_request.model_dump(exclude_none=True)
        ),
        bad_definition_request=(
            None if payload.bad_definition_request is None
            else payload.bad_definition_request.model_dump(exclude_none=True)
        ),
        reject_inference_request=(
            None if payload.reject_inference_request is None
            else payload.reject_inference_request.model_dump(exclude_none=True)
        ),
        feature_preprocessing_request=(
            None if payload.feature_preprocessing_request is None
            else payload.feature_preprocessing_request.model_dump(exclude_none=True)
        ),
        post_loan_request=(payload.post_loan_request.model_dump(mode="json") if payload.post_loan_request is not None else None),
        feature_diagnostic_request=(
            None if payload.feature_diagnostic_request is None
            else payload.feature_diagnostic_request.model_dump(exclude_none=True)
        ),
        feature_factory_request=(
            None if payload.feature_factory_request is None
            else payload.feature_factory_request.model_dump(mode="json")
        ),
        recovery_model_id=payload.model_id,
        recovery_effort=payload.effort,
    )


def _validate_strategy_message_controls(payload: AgentMessageRequest, content: str) -> None:
    if payload.strategy_request is not None:
        mixed_fields = [
            name
            for name, value in (
                ("strategy_input", payload.strategy_input),
                ("selection", payload.selection),
                ("dedup_strategies", payload.dedup_strategies),
                ("adjust_params", payload.adjust_params),
                ("expected_step_id", payload.expected_step_id),
                ("expected_plan_id", payload.expected_plan_id),
                ("expected_plan_status", payload.expected_plan_status),
                ("expected_plan_revision", payload.expected_plan_revision),
                ("expected_plan_fingerprint", payload.expected_plan_fingerprint),
                ("expected_step_fingerprint", payload.expected_step_fingerprint),
                ("ui_action", payload.ui_action),
                ("portfolio_request", payload.portfolio_request),
                ("labeling_request", payload.labeling_request),
            )
            if value is not None
        ]
        if mixed_fields:
            raise unprocessable(
                "strategy_request 不能与以下结构化输入同时提交："
                + "、".join(mixed_fields)
                + "。"
            )
        if text_may_request_stop(content):
            raise unprocessable("停止指令不能与 strategy_request 同时提交。")
        if getattr(payload.strategy_request, "workflow", None) == "bind_business_context":
            import re
            if not re.fullmatch(r"(?:请)?(?:绑定|发起)业务上下文[。]?", content.strip()):
                raise unprocessable("业务上下文结构化请求须明确发起绑定，不能混入相反或其它指令。")


def _validate_portfolio_message_controls(payload: AgentMessageRequest, content: str) -> None:
    if payload.portfolio_request is not None:
        mixed_fields = [
            name
            for name, value in (
                ("strategy_input", payload.strategy_input),
                ("strategy_request", payload.strategy_request),
                ("selection", payload.selection),
                ("dedup_strategies", payload.dedup_strategies),
                ("adjust_params", payload.adjust_params),
                ("expected_step_id", payload.expected_step_id),
                ("expected_plan_id", payload.expected_plan_id),
                ("expected_plan_status", payload.expected_plan_status),
                ("expected_plan_revision", payload.expected_plan_revision),
                ("expected_plan_fingerprint", payload.expected_plan_fingerprint),
                ("expected_step_fingerprint", payload.expected_step_fingerprint),
                ("ui_action", payload.ui_action),
                ("labeling_request", payload.labeling_request),
            )
            if value is not None
        ]
        if mixed_fields:
            raise unprocessable(
                "portfolio_request 不能与以下结构化输入同时提交："
                + "、".join(mixed_fields)
                + "。"
            )
        if text_may_request_stop(content):
            raise unprocessable("停止指令不能与 portfolio_request 同时提交。")


def _validate_labeling_message_controls(payload: AgentMessageRequest, content: str) -> None:
    if payload.labeling_request is not None:
        mixed_fields = [
            name
            for name, value in (
                ("strategy_input", payload.strategy_input),
                ("strategy_request", payload.strategy_request),
                ("portfolio_request", payload.portfolio_request),
                ("selection", payload.selection),
                ("dedup_strategies", payload.dedup_strategies),
                ("adjust_params", payload.adjust_params),
                ("expected_step_id", payload.expected_step_id),
                ("expected_plan_id", payload.expected_plan_id),
                ("expected_plan_status", payload.expected_plan_status),
                ("expected_plan_revision", payload.expected_plan_revision),
                ("expected_plan_fingerprint", payload.expected_plan_fingerprint),
                ("expected_step_fingerprint", payload.expected_step_fingerprint),
                ("ui_action", payload.ui_action),
            )
            if value is not None
        ]
        if mixed_fields:
            raise unprocessable(
                "labeling_request 不能与以下结构化输入同时提交："
                + "、".join(mixed_fields)
                + "。"
            )
        if text_may_request_stop(content):
            raise unprocessable("停止指令不能与 labeling_request 同时提交。")


def _validate_monitoring_message_controls(payload: AgentMessageRequest, content: str) -> None:
    if payload.feature_diagnostic_request is not None:
        from marvis.agent.feature_diagnostic_setup import feature_diagnostic_command
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request", "reject_inference_request",
            "model_monitoring_request", "model_diagnostic_request", "feature_factory_request", "feature_preprocessing_request",
            "calibration_request", "bad_definition_request", "selection", "dedup_strategies", "adjust_params",
            "expected_step_id", "expected_plan_id", "expected_plan_status", "expected_plan_revision",
            "expected_plan_fingerprint", "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or feature_diagnostic_command(content) != payload.feature_diagnostic_request.operation:
            raise unprocessable("特征诊断请求须为与诊断类型一致的单一明确动作，不能混入其他操作、否定或提问。")
    if payload.bad_definition_request is not None:
        from marvis.agent.bad_definition_setup import is_bad_definition_start
        typed_content = content.strip().removesuffix("，待审阅后执行。")
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request", "reject_inference_request",
            "model_monitoring_request", "model_diagnostic_request", "feature_factory_request", "feature_preprocessing_request",
            "calibration_request", "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint", "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if (mixed or any(char in typed_content for char in ";；\n") or not is_bad_definition_start(typed_content)
                or text_may_request_stop(content) or confirmation_is_explicitly_withheld(content)):
            raise unprocessable("坏定义建议不能与其他动作、停止或暂缓指令同时提交。")
    if payload.calibration_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request", "reject_inference_request",
            "model_monitoring_request", "model_diagnostic_request", "feature_factory_request", "feature_preprocessing_request",
            "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint", "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or text_may_request_stop(content) or confirmation_is_explicitly_withheld(content):
            raise unprocessable("校准请求不能与其他动作、停止或暂缓指令同时提交。")
    if payload.reject_inference_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request",
            "model_monitoring_request", "model_diagnostic_request", "feature_factory_request", "feature_preprocessing_request",
            "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint",
            "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        # Only the noun in an explicit invocation is exempt from the generic
        # refusal detector. "不要执行拒绝推断" still contains "不要执行";
        # standalone "我拒绝推断" and a later refusal remain refusals.
        control_content = re.sub(r"((?:发起|执行|运行|做|准备)\s*)拒绝推断", r"\1推断", content)
        if mixed or text_may_request_stop(content) or confirmation_is_explicitly_withheld(control_content):
            raise unprocessable("拒绝推断请求不能与其他动作、停止或暂缓指令同时提交。")
    if payload.feature_preprocessing_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request",
            "model_monitoring_request", "model_diagnostic_request", "feature_factory_request",
            "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint",
            "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or text_may_request_stop(content) or confirmation_is_explicitly_withheld(content):
            raise unprocessable("预处理请求不能与其他动作、停止或暂缓指令同时提交。")
    if payload.feature_factory_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request",
            "model_monitoring_request", "model_diagnostic_request", "selection", "dedup_strategies",
            "adjust_params", "expected_step_id", "expected_plan_id", "expected_plan_status",
            "expected_plan_revision", "expected_plan_fingerprint", "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or text_may_request_stop(content) or confirmation_is_explicitly_withheld(content):
            raise unprocessable("明细特征请求不能与其他动作、停止或暂缓指令同时提交。")
    if payload.model_monitoring_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request", "model_diagnostic_request",
            "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint",
            "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or text_may_request_stop(content):
            raise unprocessable("模型监控请求不能与其他动作或停止指令同时提交。")
    if payload.model_diagnostic_request is not None:
        mixed = [name for name in (
            "strategy_input", "strategy_request", "portfolio_request", "labeling_request", "model_monitoring_request",
            "selection", "dedup_strategies", "adjust_params", "expected_step_id", "expected_plan_id",
            "expected_plan_status", "expected_plan_revision", "expected_plan_fingerprint",
            "expected_step_fingerprint", "ui_action",
        ) if getattr(payload, name) is not None]
        if mixed or text_may_request_stop(content) or confirmation_is_explicitly_withheld(content):
            raise unprocessable("模型诊断请求不能与其他动作、停止或暂缓指令同时提交。")


def _validate_agent_message_controls(
    payload: AgentMessageRequest,
    content: str,
) -> StrategyTaskInput | None:
    """Validate snapshots, typed controls and business actions in their original order."""
    if payload.post_loan_request is not None:
        from marvis.agent.post_loan_setup import post_loan_command
        allowed = {"content", "model_id", "effort", "client_message_id", "post_loan_request", "acceptance_mode"}
        if (any(getattr(payload, key) is not None for key in payload.model_fields_set - allowed)
                or post_loan_command(content) != payload.post_loan_request.operation):
            raise unprocessable("请单独提交与所选贷后测算一致的开始指令。")
    _validate_confirmation_snapshot(payload)
    _validate_ui_action_contract(payload)
    _validate_strategy_message_controls(payload, content)
    _validate_portfolio_message_controls(payload, content)
    _validate_labeling_message_controls(payload, content)
    _validate_monitoring_message_controls(payload, content)
    allowed_ui_actions = {
        "confirm_roles",
        "confirm_dedup",
        "apply_join_keys",
        "exclude_join_feature",
        "confirm_features",
        "adjust_screen_thresholds",
        "confirm_feature_binning",
        "apply_modeling_setup",
        "confirm_adoption",
        "confirm_gate",
        "start_plan",
    }
    if payload.ui_action is not None and payload.ui_action not in allowed_ui_actions:
        raise unprocessable("invalid ui_action")
    if payload.ui_action is not None and (
        text_may_request_stop(content)
        or confirmation_is_explicitly_withheld(content)
    ):
        raise conflict("界面操作与停止指令冲突，请刷新页面后重新选择。")
    if payload.strategy_input is not None:
        mixed_fields = [
            name
            for name, value in (
                ("strategy_request", payload.strategy_request),
                ("portfolio_request", payload.portfolio_request),
                ("labeling_request", payload.labeling_request),
                ("selection", payload.selection),
                ("dedup_strategies", payload.dedup_strategies),
                ("adjust_params", payload.adjust_params),
                ("expected_step_id", payload.expected_step_id),
                ("expected_plan_id", payload.expected_plan_id),
                ("expected_plan_status", payload.expected_plan_status),
                ("expected_plan_revision", payload.expected_plan_revision),
                ("expected_plan_fingerprint", payload.expected_plan_fingerprint),
                ("expected_step_fingerprint", payload.expected_step_fingerprint),
                ("ui_action", payload.ui_action),
            )
            if value is not None
        ]
        if mixed_fields:
            raise unprocessable(
                "strategy_input 不能与以下结构化输入同时提交："
                + "、".join(mixed_fields)
                + "。"
            )
    strategy_input = _domain_strategy_input(payload.strategy_input)
    if strategy_input is not None and text_may_request_stop(content):
        raise unprocessable("停止指令不能与 strategy_input 同时提交。")
    if (
        strategy_input is not None
        and strategy_input.entry_mode == "strategy_development"
    ):
        clarification = strategy_development_clarification(strategy_input)
        if clarification is not None:
            raise unprocessable(clarification)
    return strategy_input


def _prepare_agent_message_input(task, payload: AgentMessageRequest) -> tuple:
    """Keep task-type, objective-presence and content errors ahead of action routing."""
    if payload.strategy_input is not None and task.task_type != TASK_TYPE_STRATEGY:
        raise unprocessable("strategy_input 只能用于 strategy 类型任务。")
    if payload.strategy_request is not None and task.task_type != TASK_TYPE_STRATEGY:
        raise unprocessable("strategy_request 只能用于 strategy 类型任务。")
    if payload.portfolio_request is not None and task.task_type != TASK_TYPE_PORTFOLIO:
        raise unprocessable("portfolio_request 只能用于 portfolio 类型任务。")
    if payload.model_monitoring_request is not None and task.task_type != TASK_TYPE_MODELING:
        raise unprocessable("model_monitoring_request 只能用于 modeling 类型任务。")
    if payload.model_diagnostic_request is not None and task.task_type != TASK_TYPE_MODELING:
        raise unprocessable("model_diagnostic_request 只能用于 modeling 类型任务。")
    if payload.calibration_request is not None and task.task_type != TASK_TYPE_MODELING:
        raise unprocessable("校准只能用于建模任务。")
    if payload.bad_definition_request is not None:
        from marvis.agent.bad_definition_setup import BAD_DEFINITION_TASK_TYPES
        if task.task_type not in BAD_DEFINITION_TASK_TYPES:
            raise unprocessable("当前任务类型不支持坏定义建议。")
    if payload.reject_inference_request is not None and task.task_type != TASK_TYPE_MODELING:
        raise unprocessable("拒绝推断只能用于建模任务。")
    if payload.post_loan_request is not None and task.task_type != TASK_TYPE_STRATEGY:
        raise unprocessable("请在策略任务中发起贷后测算。")
    if payload.feature_diagnostic_request is not None:
        from marvis.agent.feature_diagnostic_setup import FEATURE_DIAGNOSTIC_TASK_TYPES
        if task.task_type not in FEATURE_DIAGNOSTIC_TASK_TYPES:
            raise unprocessable("当前任务类型不支持独立特征诊断。")
    if payload.feature_preprocessing_request is not None:
        from marvis.agent.turn_handlers.feature_preprocessing import PREPROCESSING_TASK_TYPES
        if task.task_type not in PREPROCESSING_TASK_TYPES:
            raise unprocessable("当前任务类型不支持预处理。")
    if payload.feature_factory_request is not None:
        from marvis.agent.feature_factory_setup import FEATURE_FACTORY_TASK_TYPES
        if task.task_type not in FEATURE_FACTORY_TASK_TYPES:
            raise unprocessable("当前任务类型不支持明细特征工厂。")
    if payload.labeling_request is not None and task.task_type != TASK_TYPE_DATA_JOIN:
        raise unprocessable("labeling_request 只能用于 data_join 类型任务。")
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    require_wired_agent_task_type(task, WIRED_AGENT_TASK_TYPES)
    business_objective_provided = "business_objective" in payload.model_fields_set
    if business_objective_provided:
        from marvis.business_acceptance import BusinessObjective
        business_objective = None if payload.business_objective is None else BusinessObjective.from_dict(payload.business_objective)
        if payload.ui_action is not None or payload.strategy_request is not None or payload.portfolio_request is not None or payload.labeling_request is not None or payload.model_monitoring_request is not None or payload.model_diagnostic_request is not None or payload.feature_factory_request is not None or payload.feature_preprocessing_request is not None or payload.feature_diagnostic_request is not None or payload.reject_inference_request is not None or payload.calibration_request is not None or payload.bad_definition_request is not None:
            raise unprocessable("business_objective 不能与确认或其他业务动作同时提交。")
    else:
        business_objective = None
    content = payload.content.strip()
    if business_objective_provided and text_may_request_stop(content):
        raise unprocessable("停止指令不能与 business_objective 同时提交。")
    if not content:
        raise unprocessable("message content is required")
    return content, business_objective_provided, business_objective


def _handle_early_validation_message(request: Request, repo, task, task_id: str, content: str) -> dict | None:
    """Handle deterministic validation replies before confirmation-control checks."""
    if looks_like_metric_rewrite_request(content) and task.task_type in {
        TASK_TYPE_VALIDATION,
        TASK_TYPE_VALIDATION_BATCH,
    }:
        user_message = repo.add_agent_message(
            task_id,
            role="user",
            stage="chat",
            content=content,
            metadata={"intent": "reject_metric_rewrite"},
        )
        capture_user_preference_memory(request, task_id, user_message)
        repo.add_agent_message(
            task_id,
            role="assistant",
            stage="chat",
            content=METRIC_REWRITE_REFUSAL,
            metadata={"intent": "reject_metric_rewrite"},
        )
        return {
            "task_id": task_id,
            "status": "message_saved",
            "messages": repo.list_agent_messages(task_id),
        }
    if looks_like_accept_suggested_contracts(content) and task.task_type == TASK_TYPE_VALIDATION_BATCH:
        user_message = repo.add_agent_message(
            task_id,
            role="user",
            stage="chat",
            content=content,
            metadata={"intent": "accept_suggested_contracts"},
        )
        capture_user_preference_memory(request, task_id, user_message)
        outcome = confirm_unambiguous_batch_contracts(
            db_path=request.app.state.settings.db_path,
            parent_task_id=task_id,
        )
        parts = []
        if outcome["confirmed"]:
            parts.append("已按识别结果确认：" + "、".join(outcome["confirmed"]) + "。")
        if outcome["skipped"]:
            parts.append(
                "这些模型有歧义，请指出要改的模型名和字段："
                + "、".join(outcome["skipped"])
                + "。"
            )
        if outcome["failed"]:
            parts.append("确认失败：" + "；".join(outcome["failed"]) + "。")
        if not parts:
            parts.append("当前没有等待确认的输入合同。")
        elif outcome["skipped"] or outcome["failed"]:
            parts.append("无冲突的模型不必再逐项点选；表单仍可展开核对。")
        else:
            parts.append("无冲突合同已确认。点「继续」启动批次。")
        all_confirmed = bool(outcome["confirmed"]) and not (outcome["skipped"] or outcome["failed"])
        repo.add_agent_message(
            task_id,
            role="assistant",
            stage="input_confirmation",
            content="\n".join(parts),
            metadata=with_quick_replies(
                {
                    "intent": "accept_suggested_contracts",
                    "confirmed": outcome["confirmed"],
                    "skipped": outcome["skipped"],
                    "failed": outcome["failed"],
                },
                *([quick_reply("继续")] if all_confirmed else []),
            ),
        )
        return {
            "task_id": task_id,
            "status": "message_saved",
            "messages": repo.list_agent_messages(task_id),
        }
    return None


def _select_agent_validation_materials(request: Request, repo, task_id: str, content: str) -> dict:
    """Record material reselection and expose its UI without starting a scan."""
    reject_if_task_has_active_job(repo, task_id)
    ui_action = {"type": "select_validation_materials"}
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata={"intent": "select_materials"},
    )
    capture_user_preference_memory(request, task_id, user_message)
    repo.add_agent_message(
        task_id,
        role="assistant",
        stage="chat",
        content=(
            "请在随后弹出的“重新选择验证材料”窗口中重新绑定 Notebook、样本数据、"
            "PMML 和数据字典；补好的文件可以在窗口里用「上传补充文件」传入。"
            "保存后我会重新扫描材料。"
        ),
        metadata={"intent": "select_materials", "ui_action": ui_action},
    )
    return {
        "task_id": task_id,
        "status": "awaiting_material_selection",
        "ui_action": ui_action,
        "messages": repo.list_agent_messages(task_id),
    }


def _confirm_exact_agent_report_message(
    request: Request, repo, task, *, task_id: str, content: str,
    pending_report_draft: dict, background_tasks: BackgroundTasks,
) -> dict:
    """Confirm the current draft with its revision tokens, without resolving a model."""
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata={"intent": "confirm_report"},
    )
    capture_user_preference_memory(request, task_id, user_message)
    return confirm_agent_report_conclusions(
        repo_=repo,
        task=task,
        task_id=task_id,
        settings=request.app.state.settings,
        text_values=pending_report_draft["values"],
        expected_revision=pending_report_draft["report_revision"],
        draft_message_id=pending_report_draft["message_id"],
        draft_edit_revision=pending_report_draft["draft_edit_revision"],
        background_tasks=background_tasks,
        hook_dispatcher=getattr(request.app.state, "hook_dispatcher", None),
    )


def _rerun_agent_validation_message(
    request: Request, repo, task, *, task_id: str, payload: AgentMessageRequest,
    content: str, model_profile, rerun_stage: str, background_tasks: BackgroundTasks,
    semantic_authorization: dict | None = None,
) -> dict:
    """Validate a reached rerun stage, record intent, then reset and dispatch it."""
    reject_if_task_has_active_job(repo, task_id)
    require_agent_rerun_stage_reached(task, rerun_stage)
    continue_after_rerun = rerun_stage in {
        "scan",
        "reproducibility",
        "metrics",
    } and is_rerun_and_continue(content)
    regenerate_report = rerun_stage == "word_conclusion_draft" and (
        is_agent_report_regenerate_intent(content)
        or not is_agent_report_revision_intent(content)
    )
    rerun_intent = (
        "regenerate_report_draft"
        if rerun_stage == "word_conclusion_draft"
        and is_agent_report_regenerate_intent(content)
        else "rerun_stage"
    )
    stage_instruction = content
    if regenerate_report:
        # "帮我重新写一下报告草稿" asks for a fresh measured draft; the
        # free wording is kept in the transcript, not parsed as an edit.
        stage_instruction = REGENERATE_REPORT_INSTRUCTION
    elif rerun_stage == "word_conclusion_draft":
        # Each revision applies to the current draft, which already holds
        # earlier edits; replaying old directives would make the exact
        # field-operation parser refuse every follow-up revision.
        clarification = _report_revision_clarification(content)
        if clarification is not None:
            reason, code = clarification
            user_message = repo.add_agent_message(
                task_id,
                role="user",
                stage="chat",
                content=content,
                metadata={
                    **model_metadata(model_profile),
                    "intent": "report_revision",
                    "target_stage": rerun_stage,
                    "revision_error_code": code,
                },
            )
            capture_user_preference_memory(request, task_id, user_message)
            repo.add_agent_message(
                task_id,
                role="assistant",
                stage="chat",
                content=f"报告修订需要澄清：{reason}",
                metadata={
                    **model_metadata(model_profile),
                    "intent": "report_revision",
                    "outbound_context_status": "clarification_required",
                    "revision_error_code": code,
                    "report_fields_unchanged": True,
                },
            )
            return {
                "task_id": task_id,
                "status": "message_saved",
                "messages": repo.list_agent_messages(task_id),
            }
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata={
            **model_metadata(model_profile),
            "intent": rerun_intent,
            "target_stage": rerun_stage,
            "continue_after_rerun": continue_after_rerun,
            **({"semantic_authorization": semantic_authorization} if semantic_authorization else {}),
        },
    )
    capture_user_preference_memory(request, task_id, user_message)
    task = reset_agent_task_for_rerun(repo, task_id, rerun_stage)
    return dispatch_agent_validation_job(
        repo_=repo,
        task=task,
        settings=request.app.state.settings,
        model_profile=model_profile,
        acceptance_mode=(
            "auto_accept" if continue_after_rerun else payload.acceptance_mode
        ),
        background_tasks=background_tasks,
        forced_stage=rerun_stage,
        stage_instruction=stage_instruction,
    )


def _regenerate_agent_report_message(
    request: Request, repo, task, *, task_id: str, payload: AgentMessageRequest,
    content: str, model_profile, background_tasks: BackgroundTasks,
) -> dict:
    """Regenerate a pending draft only after its active-job guard."""
    reject_if_task_has_active_job(repo, task_id)
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata={
            **model_metadata(model_profile),
            "intent": "regenerate_report_draft",
        },
    )
    capture_user_preference_memory(request, task_id, user_message)
    return dispatch_agent_validation_job(
        repo_=repo,
        task=task,
        settings=request.app.state.settings,
        model_profile=model_profile,
        acceptance_mode=payload.acceptance_mode,
        background_tasks=background_tasks,
    )


def _try_semantic_agent_report_confirmation(
    request: Request, repo, task, *, task_id: str, payload: AgentMessageRequest,
    content: str, model_profile, pending_report_draft: dict, background_tasks: BackgroundTasks,
) -> dict | None:
    """Review report-stage authorization and retain the exact draft revision binding."""
    semantic_report_authorization = review_validation_semantic_authorization(
        request,
        repo,
        task,
        instruction=content,
        model_id=payload.model_id,
        effort=payload.effort,
        target_stage="report_confirmation",
    )
    if semantic_report_authorization is not None:
        user_message = repo.add_agent_message(
            task_id,
            role="user",
            stage="chat",
            content=content,
            metadata={
                **model_metadata(model_profile),
                "intent": "confirm_report",
                "semantic_authorization": semantic_report_authorization,
            },
        )
        capture_user_preference_memory(request, task_id, user_message)
        return confirm_agent_report_conclusions(
            repo_=repo,
            task=task,
            task_id=task_id,
            settings=request.app.state.settings,
            text_values=pending_report_draft["values"],
            expected_revision=pending_report_draft["report_revision"],
            draft_message_id=pending_report_draft["message_id"],
            draft_edit_revision=pending_report_draft["draft_edit_revision"],
            background_tasks=background_tasks,
            hook_dispatcher=getattr(request.app.state, "hook_dispatcher", None),
        )
    return None


def _answer_agent_validation_chat(
    request: Request, repo, task, task_id: str, content: str, model_profile,
) -> dict:
    """Read fresh conversation after the user message, stream the reply, and audit memory."""
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata=model_metadata(model_profile),
    )
    capture_user_preference_memory(request, task_id, user_message)
    conversation = repo.list_agent_messages(task_id)
    evidence = agent_chat_evidence(request, repo, task, conversation)
    memory_context = agent_memory_context(
        request,
        task,
        stage="chat",
        user_message=content,
        evidence=evidence,
    )
    message = add_and_stream_agent_message(
        repo,
        task_id,
        stage="chat",
        model_profile=model_profile,
        producer=lambda on_delta: answer_chat_message(
            task=task,
            user_message=content,
            conversation=conversation,
            evidence=evidence,
            memory_context=memory_context,
            model_profile=model_profile,
            on_delta=on_delta,
        ),
    )
    audit_agent_memory_use(request, message, task_id=task_id)
    return {
        "task_id": task_id,
        "status": "message_saved",
        "messages": repo.list_agent_messages(task_id),
    }


def _advance_agent_validation_message(
    request: Request, repo, task, *, task_id: str, payload: AgentMessageRequest,
    content: str, model_profile, semantic_authorization, background_tasks: BackgroundTasks,
) -> dict:
    """Record the authorized advance before delegating the legacy validation job."""
    user_message = repo.add_agent_message(
        task_id,
        role="user",
        stage="chat",
        content=content,
        metadata={
            **model_metadata(model_profile),
            "intent": "advance",
            **(
                {"semantic_authorization": semantic_authorization}
                if semantic_authorization is not None
                else {}
            ),
        },
    )
    capture_user_preference_memory(request, task_id, user_message)
    return dispatch_agent_validation_job(
        repo_=repo,
        task=task,
        settings=request.app.state.settings,
        model_profile=model_profile,
        acceptance_mode=payload.acceptance_mode,
        background_tasks=background_tasks,
    )


def _post_agent_message_once(
    task_id: str,
    payload: AgentMessageRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    *,
    repo,
) -> dict:
    task = get_task_or_404(repo, task_id)
    content, business_objective_provided, business_objective = _prepare_agent_message_input(task, payload)
    early_response = _handle_early_validation_message(request, repo, task, task_id, content)
    if early_response is not None:
        return early_response
    strategy_input = _validate_agent_message_controls(payload, content)
    if payload.ui_action is None and is_stop_validation_intent(content):
        user_message = repo.add_agent_message(
            task_id,
            role="user",
            stage="chat",
            content=content,
            metadata={"intent": "stop"},
        )
        capture_user_preference_memory(request, task_id, user_message)
        return handle_agent_stop_message(repo, task)
    if task.task_type in DRIVER_AGENT_TASK_TYPES:
        return _dispatch_agent_driver_message(
            request, repo, task,
            payload=payload,
            content=content,
            strategy_input=strategy_input,
            business_objective=business_objective,
            business_objective_provided=business_objective_provided,
        )
    if task.task_type == TASK_TYPE_VALIDATION:
        repaired = _handle_validation_repair_command(
            request,
            repo,
            task,
            content=content,
            payload=payload,
            background_tasks=background_tasks,
        )
        if repaired is not None:
            return repaired
    if is_agent_material_reselection_intent(content):
        return _select_agent_validation_materials(request, repo, task_id, content)
    conversation = repo.list_agent_messages(task_id)
    pending_report_draft = latest_pending_agent_report_draft(conversation)
    if is_agent_report_confirm_intent(content) and pending_report_draft:
        return _confirm_exact_agent_report_message(
            request, repo, task, task_id=task_id, content=content,
            pending_report_draft=pending_report_draft, background_tasks=background_tasks,
        )
    model_profile = resolve_agent_model(request, payload.model_id, payload.effort)
    rerun_stage = agent_rerun_stage(content)
    if rerun_stage:
        rerun_evidence = None
        # A structured report edit has its own exact field/operation parser.
        if not (is_exact_rerun(content) or is_agent_report_regenerate_intent(content)
                or is_agent_report_revision_intent(content)):
            rerun_evidence = review_validation_semantic_authorization(
                request, repo, task, instruction=content, model_id=payload.model_id,
                effort=payload.effort, target_stage=rerun_stage, rerun=True,
            )
            if rerun_evidence is None:
                return _answer_agent_validation_chat(request, repo, task, task_id, content, model_profile)
        return _rerun_agent_validation_message(
            request, repo, task, task_id=task_id, payload=payload, content=content,
            model_profile=model_profile, rerun_stage=rerun_stage, background_tasks=background_tasks,
            semantic_authorization=rerun_evidence,
        )
    if is_agent_report_regenerate_intent(content) and pending_report_draft:
        return _regenerate_agent_report_message(
            request, repo, task, task_id=task_id, payload=payload, content=content,
            model_profile=model_profile, background_tasks=background_tasks,
        )
    if pending_report_draft:
        report_response = _try_semantic_agent_report_confirmation(
            request, repo, task, task_id=task_id, payload=payload, content=content,
            model_profile=model_profile, pending_report_draft=pending_report_draft,
            background_tasks=background_tasks,
        )
        if report_response is not None:
            return report_response
    advance_intent = is_agent_advance_intent(content)
    semantic_authorization = None
    if not advance_intent and not pending_report_draft and not is_confirm(content):
        semantic_authorization = review_validation_semantic_authorization(
            request,
            repo,
            task,
            instruction=content,
            model_id=payload.model_id,
            effort=payload.effort,
        )
    if not advance_intent and semantic_authorization is None:
        return _answer_agent_validation_chat(request, repo, task, task_id, content, model_profile)
    return _advance_agent_validation_message(
        request, repo, task, task_id=task_id, payload=payload, content=content,
        model_profile=model_profile, semantic_authorization=semantic_authorization,
        background_tasks=background_tasks,
    )


@router.post("/tasks/{task_id}/agent/stop", status_code=202)
@native_task_read_scope
def stop_agent_action(task_id: str, request: Request) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    return handle_agent_stop_message(repo, task)


@router.post("/tasks/{task_id}/agent/summarize")
@native_task_read_scope
def summarize_agent_task(
    task_id: str,
    payload: AgentModelRequest,
    request: Request,
) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    model_profile = resolve_agent_model(request, payload.model_id, payload.effort)
    evidence = agent_evidence(request, task_id)
    memory_context = agent_memory_context(
        request,
        task,
        stage="metrics",
        evidence=evidence,
    )
    content, metadata = summarize_stage(
        task=task,
        stage="metrics",
        evidence=evidence,
        memory_context=memory_context,
        model_profile=model_profile,
        fallback="已读取当前验证证据。请结合分数一致性、效果稳定性和压力测试明细复核模型表现。",
    )
    metadata.update(model_metadata(model_profile))
    message = repo.add_agent_message(
        task_id,
        role="assistant",
        stage="summary",
        content=content,
        metadata=metadata,
    )
    audit_agent_memory_use(request, message, task_id=task_id)
    return {"message": message, "messages": repo.list_agent_messages(task_id)}


@router.post("/tasks/{task_id}/agent/report-draft")
@native_task_read_scope
def draft_agent_report_conclusions(
    task_id: str,
    payload: AgentModelRequest,
    request: Request,
) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    try:
        snapshot = repo.capture_report_draft_generation(task_id)
    except ConflictError as exc:
        raise conflict(exception_detail(exc)) from exc
    task = snapshot.task
    model_profile = resolve_agent_model(request, payload.model_id, payload.effort)
    evidence = agent_evidence(request, task_id)
    evidence["saved_report_narrative"] = saved_report_narrative_context(
        snapshot.report_values, snapshot.task.report_values_revision,
    )
    saved_draft = latest_report_draft_context(list(snapshot.report_messages))
    if saved_draft:
        evidence["report_draft"] = saved_draft
    memory_context = agent_memory_context(
        request,
        task,
        stage="word_conclusion_draft",
        evidence=evidence,
    )
    values, metadata = generate_word_conclusions(
        task=task,
        evidence=evidence,
        memory_context=memory_context,
        model_profile=model_profile,
    )
    metadata.update(model_metadata(model_profile))
    metadata["generation_source"] = {
        "message_id": saved_draft.get("message_id"),
        "draft_edit_revision": saved_draft.get("draft_edit_revision"),
        "report_revision": snapshot.task.report_values_revision,
    }
    try:
        message = repo.publish_generated_report_draft(
            snapshot, content=format_conclusion_values(values), values=values, metadata=metadata,
        )
    except ConflictError as exc:
        raise conflict(exception_detail(exc)) from exc
    audit_agent_memory_use(request, message, task_id=task_id)
    return {
        "message": message,
        "text_values": values,
        "messages": repo.list_agent_messages(task_id),
    }


@router.put("/tasks/{task_id}/agent/report-draft")
@native_task_read_scope
def save_agent_report_draft_route(
    task_id: str, payload: AgentReportDraftSaveRequest, request: Request,
) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    try:
        message = repo.save_agent_report_draft(
            task_id, message_id=payload.draft_message_id,
            edit_revision=payload.draft_edit_revision,
            expected_revision=payload.revision, values=payload.text_values,
        )
    except ConflictError as exc:
        raise conflict(exception_detail(exc)) from exc
    except ValueError as exc:
        raise unprocessable(exception_detail(exc)) from exc
    return {"message": message}


@router.post("/tasks/{task_id}/agent/report-draft/confirm", status_code=202)
@native_task_read_scope
def confirm_agent_report_conclusions_route(
    task_id: str,
    payload: AgentReportDraftConfirmRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    repo = agent_repo(request)
    task = get_task_or_404(repo, task_id)
    require_agent_task(task, DRIVER_AGENT_TASK_TYPES)
    return confirm_agent_report_conclusions(
        repo_=repo,
        task=task,
        task_id=task_id,
        settings=request.app.state.settings,
        text_values=payload.text_values,
        expected_revision=payload.revision,
        draft_message_id=payload.draft_message_id,
        draft_edit_revision=payload.draft_edit_revision,
        background_tasks=background_tasks,
        hook_dispatcher=getattr(request.app.state, "hook_dispatcher", None),
    )
