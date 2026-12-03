"""Dispatch for governed Agent turns."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
import hashlib
import json
from dataclasses import dataclass, replace
from marvis.agent.auto_drive import decide_gate
from marvis.agent.memory_bridge import build_memory_anchor
from marvis.agent.feature_diagnostic_setup import (
    FEATURE_DIAGNOSTIC_TASK_TYPES, is_feature_diagnostic_start, is_feature_diagnostic_text,
)
from marvis.agent.model_diagnostic_setup import is_model_diagnostic_start, is_model_diagnostic_text
from marvis.agent.feature_factory_setup import (
    is_feature_factory_start, is_feature_factory_text, FEATURE_FACTORY_TASK_TYPES,
)
from marvis.agent.feature_preprocessing_setup import (
    is_feature_preprocessing_text, is_feature_preprocessing_start, PREPROCESSING_TASK_TYPES,
)
from marvis.agent.llm_turn_budget import (
    TurnBudget, TurnBudgetExceeded, bind_turn_budget, budget_stop_response,
)
from marvis.agent.plan_driver import CONFIRMATION_SOURCE_AUTO
from marvis.agent.plan_driver import CONFIRMATION_SOURCE_HUMAN
from marvis.agent.plan_driver import DriverError
from marvis.agent.semantic_diagnostics import diagnostic
from marvis.agent.semantic_intent import INTENT_ADHOC_CONFIRM
from marvis.agent.semantic_intent import INTENT_ADHOC_QUERY
from marvis.agent.semantic_intent import INTENT_ADHOC_REJECT
from marvis.agent.semantic_intent import INTENT_ADHOC_REVISE
from marvis.agent.semantic_intent import INTENT_CURRENT_WORKFLOW
from marvis.agent.semantic_intent import INTENT_DATASET_ANALYSIS
from marvis.agent.semantic_intent import INTENT_DATASET_EXPORT
from marvis.agent.semantic_intent import INTENT_DATASET_JOIN
from marvis.agent.semantic_intent import INTENT_DATASET_TRANSFORM
from marvis.agent.semantic_intent import INTENT_RISK_PROFITABILITY
from marvis.agent.semantic_intent import INTENT_RISK_STANDARD_VINTAGE
from marvis.agent.semantic_intent import INTENT_RISK_VTG_TERMINAL
from marvis.agent.semantic_intent import INTENT_STRATEGY_SAMPLE_BINDING
from marvis.agent.semantic_intent import INTENT_STRATEGY_WORKFLOW
from marvis.agent.semantic_intent import INTENT_MONITORING_SCHEDULE
from marvis.agent.semantic_intent import INTENT_MODEL_DIAGNOSTIC
from marvis.agent.semantic_intent import INTENT_FEATURE_FACTORY
from marvis.agent.semantic_intent import INTENT_FEATURE_PREPROCESSING
from marvis.agent.post_loan_setup import is_post_loan_start
from .post_loan import handle_post_loan_request
from marvis.agent.semantic_intent import INTENT_POST_LOAN, INTENT_FEATURE_DIAGNOSTIC
from marvis.agent.semantic_intent import INTENT_REJECT_INFERENCE, INTENT_CALIBRATION
from marvis.agent.calibration_setup import is_calibration_text, is_calibration_start
from marvis.agent.semantic_intent import INTENT_BAD_DEFINITION
from marvis.agent.bad_definition_setup import BAD_DEFINITION_TASK_TYPES, is_bad_definition_text, is_bad_definition_start
from marvis.agent.reject_inference_setup import is_reject_inference_text, is_reject_inference_start
from marvis.agent.semantic_intent import INTENT_SQL_QUERY
from marvis.agent.semantic_intent import route_semantic_intent
from marvis.agent.strategy_request_compiler import (
    utterance_targets_candidate_monthly_stability,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_interactive_tree_frontier_group_materialization,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_interactive_tree_frontier_materialization,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_model_score_comparison_v2,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_scorecard_band_build,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_scorecard_cutoff_selection,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_dsl_delivery,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_impact_cube,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_pool_stability,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_project_context,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_report_bundle_v2,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_strategy_sample_design,
)
from marvis.agent.workflow_recovery import is_explicit_workflow_retry
from marvis.agent.workflow_recovery import latest_unresolved_workflow_failure
from marvis.agent_memory.api_support import audit_agent_memory_use_from_store
from marvis.agent_memory.store import AgentMemoryStore
from marvis.domain import TASK_TYPE_FEATURE_ANALYSIS
from marvis.domain import TASK_TYPE_MODELING
from marvis.domain import TASK_TYPE_STRATEGY
from marvis.domain import TaskRecord
from marvis.llm_client import LLMClientError, llm_budget_scope
from marvis.repositories.tasks import TaskRepository
from . import _registry as _registry_lane
from . import adhoc as adhoc_lane
from . import c1_state as c1_state_lane
from . import contracts as contracts_lane
from . import conversation_actions as conversation_actions_lane
from . import dataset_turns as dataset_turns_lane
from . import feature as feature_lane
from . import labeling as labeling_lane
from . import portfolio as portfolio_lane
from . import recovery as recovery_lane
from . import responses as responses_lane
from . import semantic as semantic_lane
from . import shared as shared_lane
from . import strategy_contracts as strategy_contracts_lane
from . import strategy_request as strategy_request_lane
from . import strategy_sample as strategy_sample_lane
from . import typed_ui as typed_ui_lane
from . import vintage as vintage_lane


def _safe_semantic_intent_state_snapshot(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
) -> str | None:
    """Return ``None`` when the complete route target cannot be authenticated."""

    try:
        return semantic_lane._semantic_intent_state_snapshot(runtime, repo, task)
    except Exception:  # noqa: BLE001 - an incomplete snapshot must fail closed
        return None


@contextmanager
def _record_interrupted_intake(repo: TaskRepository, task_id: str, text: str):
    # Intake routing happens before a handler takes ownership of the user message.
    try:
        yield
    except TurnBudgetExceeded:
        repo.add_agent_message(task_id, role="user", stage="chat", content=text,
                               metadata={"intent": "semantic_intent"})
        raise


def dispatch_driver_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str | None,
    agent_client,
    auto_accept_enabled: bool = False,
    **kwargs,
) -> dict:
    budget = TurnBudget.from_client(agent_client or runtime.llm_client)
    runtime = bind_turn_budget(runtime, budget)
    with llm_budget_scope(budget):
        try:
            return _dispatch_driver_turn(
                runtime, repo, task, user_text=user_text,
                agent_client=budget.wrap(agent_client),
                auto_accept_enabled=auto_accept_enabled, **kwargs,
            )
        except TurnBudgetExceeded as exc:
            return budget_stop_response(repo, task.id, exc)


@dataclass(frozen=True)
class _DriverTurnInput:
    """One caller's controls, retained by reference without normalization."""

    user_text: str | None
    agent_client: object
    auto_accept_enabled: bool
    selection: list | None
    dedup_strategies: dict | None
    adjust_params: dict | None
    expected_step_id: str | None
    expected_plan_id: str | None
    expected_plan_status: str | None
    expected_plan_revision: int | None
    expected_plan_fingerprint: str | None
    expected_step_fingerprint: str | None
    strategy_request: Mapping[str, object] | None
    portfolio_request: Mapping[str, object] | None
    labeling_request: Mapping[str, object] | None
    model_monitoring_request: Mapping[str, object] | None
    model_diagnostic_request: Mapping[str, object] | None
    feature_preprocessing_request: Mapping[str, object] | None
    feature_diagnostic_request: Mapping[str, object] | None
    post_loan_request: Mapping[str, object] | None
    reject_inference_request: Mapping[str, object] | None
    calibration_request: Mapping[str, object] | None
    bad_definition_request: Mapping[str, object] | None
    feature_factory_request: Mapping[str, object] | None
    confirmation_source: str
    ui_action: str | None
    recovery_bypass: bool


# A route may legitimately return an empty mapping or None. Neither means
# that another lane may reinterpret the request.
_UNHANDLED = object()


def _run_task_driver_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
) -> dict:
    """Run the selected task workflow, then apply its existing AUTO policy."""
    result = _registry_lane.DRIVER_TURN_FUNCS[task.task_type](
        runtime,
        repo,
        task,
        user_text=turn.user_text,
        selection=turn.selection,
        dedup_strategies=turn.dedup_strategies,
        adjust_params=turn.adjust_params,
        expected_step_id=turn.expected_step_id,
        expected_plan_id=turn.expected_plan_id,
        expected_plan_status=turn.expected_plan_status,
        expected_plan_revision=turn.expected_plan_revision,
        expected_plan_fingerprint=turn.expected_plan_fingerprint,
        expected_step_fingerprint=turn.expected_step_fingerprint,
        confirmation_source=turn.confirmation_source,
        ui_action=turn.ui_action,
    )
    if result.get("status") == "clarification_required":
        return result
    if turn.agent_client is not None and turn.auto_accept_enabled:
        agent_autodrive_turn(runtime, repo, task, client=turn.agent_client)
        return responses_lane.join_turn_response(repo, task.id)
    return result


def _dispatch_typed_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
) -> object:
    """Give canonical requests and controls their existing first refusal."""
    if turn.post_loan_request is not None:
        return handle_post_loan_request(runtime, repo, task, user_text=turn.user_text, post_loan_request=turn.post_loan_request)
    if (task.task_type == TASK_TYPE_STRATEGY and turn.ui_action is None and is_post_loan_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("请完成或取消当前计划后，再发起贷后测算。")
    if turn.bad_definition_request is not None:
        from .bad_definition import handle_bad_definition_request
        return handle_bad_definition_request(runtime, repo, task, user_text=turn.user_text,
                                             bad_definition_request=turn.bad_definition_request)
    if (task.task_type in BAD_DEFINITION_TASK_TYPES and turn.ui_action is None
            and is_bad_definition_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起坏定义建议。")
    if turn.calibration_request is not None:
        from .calibration import handle_calibration_request
        return handle_calibration_request(runtime, repo, task, user_text=turn.user_text,
                                          calibration_request=turn.calibration_request)
    if (task.task_type == TASK_TYPE_MODELING and turn.ui_action is None
            and is_calibration_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起校准。")
    if turn.reject_inference_request is not None:
        from .reject_inference import handle_reject_inference_request
        return handle_reject_inference_request(runtime, repo, task, user_text=turn.user_text,
            reject_inference_request=turn.reject_inference_request)
    if turn.feature_diagnostic_request is not None:
        from .feature_diagnostics import handle_feature_diagnostic_request
        return handle_feature_diagnostic_request(runtime, repo, task, user_text=turn.user_text,
                                                 feature_diagnostic_request=turn.feature_diagnostic_request)
    if (task.task_type in FEATURE_DIAGNOSTIC_TASK_TYPES and turn.ui_action is None
            and is_feature_diagnostic_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起特征诊断。")
    if turn.feature_preprocessing_request is not None:
        from .feature_preprocessing import handle_feature_preprocessing_request
        return handle_feature_preprocessing_request(runtime, repo, task, user_text=turn.user_text,
            feature_preprocessing_request=turn.feature_preprocessing_request)
    if turn.feature_factory_request is not None:
        from .feature_factory import handle_feature_factory_request
        return handle_feature_factory_request(runtime, repo, task, user_text=turn.user_text,
                                              feature_factory_request=turn.feature_factory_request)
    if (task.task_type == TASK_TYPE_MODELING and turn.ui_action is None
            and is_reject_inference_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起拒绝推断。")
    if (task.task_type in PREPROCESSING_TASK_TYPES and turn.ui_action is None
            and is_feature_preprocessing_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起预处理。")
    if (task.task_type in FEATURE_FACTORY_TASK_TYPES and turn.ui_action is None
            and is_feature_factory_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起明细特征工厂。")
    if turn.model_diagnostic_request is not None:
        from .model_diagnostics import handle_model_diagnostic_request
        return handle_model_diagnostic_request(
            runtime, repo, task, user_text=turn.user_text,
            model_diagnostic_request=turn.model_diagnostic_request,
        )
    if (task.task_type == TASK_TYPE_MODELING and turn.ui_action is None
            and is_model_diagnostic_start(turn.user_text)
            and shared_lane._active_plan(runtime.plan_repo, task.id) is not None):
        raise DriverError("当前任务已有待确认或执行中的计划，请完成或取消后再发起模型诊断。")
    if turn.model_monitoring_request is not None:
        from .model_monitoring import handle_model_monitoring_request
        return handle_model_monitoring_request(
            runtime, repo, task, user_text=turn.user_text,
            model_monitoring_request=turn.model_monitoring_request,
        )
    if turn.labeling_request is not None:
        return labeling_lane._handle_structured_labeling_request_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            labeling_request=turn.labeling_request,
        )
    if turn.portfolio_request is not None:
        return portfolio_lane._handle_structured_portfolio_request_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            portfolio_request=turn.portfolio_request,
        )
    # Candidate Lab controls are already a canonical user request. They get
    # first refusal inside the same task driver-job lock and never pass through
    # recovery, text intent routing, or an LLM.
    if turn.strategy_request is not None:
        return strategy_request_lane._handle_structured_strategy_request_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            strategy_request=turn.strategy_request,
        )
    if turn.ui_action is None:
        labeling_confirmation = (
            labeling_lane._maybe_handle_labeling_preplan_confirmation_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
                confirmation_source=turn.confirmation_source,
            )
        )
        if labeling_confirmation is not None:
            return labeling_confirmation
    # UI controls are already typed, governed commands. Route them directly to
    # the task driver so generic recovery/analysis/strategy text classifiers
    # cannot reinterpret their display copy before optimistic-lock validation.
    if turn.ui_action is not None:
        return _run_task_driver_turn(runtime, repo, task, turn)
    return _UNHANDLED


def _dispatch_recovery_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
) -> object:
    """Handle offered repairs and unresolved failures before new requests."""
    # B-line extension: the exact command of an offered repair option, the
    # undo command, or an expired repair command (workflow_repair_turn.py).
    if not turn.recovery_bypass and all(
        value is None for value in (turn.selection, turn.dedup_strategies, turn.adjust_params, turn.expected_step_id)
    ):
        from . import workflow_repair_turn as workflow_repair_lane

        repaired = workflow_repair_lane.maybe_handle_command(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            append=shared_lane.append_driver_messages,
        )
        if repaired is not None:
            return repaired
    # An unresolved structured failure owns ordinary conversation first.  In
    # particular, “为什么策略分析失败” is a question about existing evidence,
    # not authorization to compile and run a new strategy request.
    recovery = recovery_lane._maybe_handle_workflow_recovery_turn(
        runtime,
        repo,
        task,
        user_text=turn.user_text,
        selection=turn.selection,
        dedup_strategies=turn.dedup_strategies,
        adjust_params=turn.adjust_params,
        expected_step_id=turn.expected_step_id,
        recovery_bypass=turn.recovery_bypass,
    )
    if recovery is not None:
        return recovery
    return _UNHANDLED


def _dispatch_setup_answer(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
) -> object:
    """Resume a proven setup retry or a live Feature target selection."""
    if (
        shared_lane._active_plan(runtime.plan_repo, task.id) is None
        and is_explicit_workflow_retry(text)
        and latest_unresolved_workflow_failure(
            repo.list_agent_messages(task.id),
            workflow=task.task_type,
        )
        is not None
    ):
        # Setup/material failures can occur before a Plan exists.  The recovery
        # helper intentionally returns None for that case so the task-owned
        # setup can run again.  Keep this state-bound retry on the deterministic
        # recovery path; sending it through top-level semantic routing would
        # turn a proven retry command into an unrelated clarification whenever
        # the router model is unavailable.
        return _run_task_driver_turn(runtime, repo, task, turn)
    # A reply that names exactly one candidate from the live Feature target
    # card is setup input, not an ad-hoc analysis request.  Keep it ahead of
    # the generic intent helpers both on the first attempt and after a
    # transaction-level setup failure.  The setup handler still performs the
    # full two-pass semantic authorization in Agent mode, so this routing
    # priority cannot itself authorize or persist the choice.
    feature_target_state = (
        feature_lane._latest_feature_target_state(repo.list_agent_messages(task.id))
        if task.task_type == TASK_TYPE_FEATURE_ANALYSIS
        else None
    )
    if (
        feature_target_state is not None
        and c1_state_lane._natural_language_c1_target(text, feature_target_state)
        is not None
    ):
        return _run_task_driver_turn(runtime, repo, task, turn)
    return _UNHANDLED


def _dispatch_pending_answer(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
    conversation: list,
) -> object:
    """Keep answers to existing intake questions with their task owner."""
    # The risk intake's own 当期新增 / 截至当期状态 question: a reply that
    # names one reading fills that slot (see vintage.is_pending_label_answer).
    if vintage_lane.is_pending_label_answer(
        runtime, task, text=text, conversation=conversation
    ):
        runtime = replace(runtime, semantic_intent=INTENT_RISK_STANDARD_VINTAGE)
        return _run_task_driver_turn(runtime, repo, task, turn)
    # A reply to the Agent's own strategy-development question belongs to that
    # question, not to top-level routing: the original request was already
    # authorized, the reply only supplies its business slots, and questions or
    # hold-backs inside the reply never start a plan.
    development_answer = strategy_request_lane._maybe_handle_strategy_development_answer(
        runtime,
        repo,
        task,
        text=text,
        conversation=conversation,
    )
    if development_answer is not None:
        return development_answer
    if task.task_type == TASK_TYPE_STRATEGY and not (
        utterance_targets_strategy_project_context(text)
        or strategy_request_lane._is_strategy_request_intent(text)
    ):
        project_context_answer = (
            strategy_request_lane._maybe_handle_project_context_missing_answer(
                runtime,
                repo,
                task,
                text=text,
                conversation=conversation,
            )
        )
        if project_context_answer is not None:
            return project_context_answer
    return _UNHANDLED


def _has_existing_pending_contract(task: TaskRecord, conversation: list) -> bool:
    # These legacy pending contracts already have their own deterministic
    # state-bound confirmation parser. Keep them out of top-level routing so
    # the new classifier cannot steal an existing confirmation turn. Ad-hoc
    # pending is intentionally excluded: it is the contract upgraded below.
    return (
        dataset_turns_lane._latest_pending_transform_protected_drop(conversation)
        is not None
        or (
            task.task_type == TASK_TYPE_STRATEGY
            and (
                strategy_request_lane._latest_strategy_request_pending(conversation)
                is not None
                or strategy_sample_lane._latest_strategy_nan_label_confirmation(
                    conversation
                )
                is not None
            )
        )
    )


def _dispatch_contextual_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
    conversation: list,
    has_existing_pending_contract: bool,
) -> object:
    """Resolve contextual entries, intake and finished results before routing."""
    # D-7: a collections request is answered with its entry (the strategy
    # task's collections workspace) before any routing; no plan is created.
    if (
        not has_existing_pending_contract
        and shared_lane._active_plan(runtime.plan_repo, task.id) is None
        and shared_lane.latest_open_gate(conversation) is None
    ):
        from .collections_guidance import maybe_handle_collections_request

        collections_answer = maybe_handle_collections_request(repo, task, text=text)
        if collections_answer is not None:
            return collections_answer
    if (
        runtime.require_semantic_text_authorization
        and text.strip()
        and not has_existing_pending_contract
        and shared_lane._active_plan(runtime.plan_repo, task.id) is None
        and shared_lane.latest_open_gate(conversation) is None
        and not (task.task_type == TASK_TYPE_MODELING and is_model_diagnostic_text(text))
        and not (task.task_type in FEATURE_FACTORY_TASK_TYPES and is_feature_factory_text(text))
        and not (task.task_type in PREPROCESSING_TASK_TYPES and is_feature_preprocessing_text(text))
        and not (task.task_type in FEATURE_DIAGNOSTIC_TASK_TYPES and is_feature_diagnostic_text(text))
        and not (task.task_type == TASK_TYPE_MODELING and is_reject_inference_text(text))
        and not (task.task_type == TASK_TYPE_MODELING and is_calibration_text(text))
        and not (task.task_type in BAD_DEFINITION_TASK_TYPES and is_bad_definition_text(text))
        and not (task.task_type == TASK_TYPE_STRATEGY and strategy_request_lane.business_context_intent(text))
        and strategy_request_lane._specialized_workflow_intake_is_pending(
            runtime, task, conversation
        )
    ):
        before_snapshot = _safe_semantic_intent_state_snapshot(runtime, repo, task)
        if before_snapshot is None:
            return semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason="当前任务或数据状态无法完成一致性校验，未创建计划。",
            )
        with _record_interrupted_intake(repo, task.id, text):
            intake_route, intake_reason = strategy_request_lane._specialized_workflow_intake_route(
                runtime,
                task,
                instruction=text,
            )
        if intake_route is None:
            return semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason=intake_reason,
            )
        after_snapshot = _safe_semantic_intent_state_snapshot(runtime, repo, task)
        if after_snapshot is None or before_snapshot != after_snapshot:
            return semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason="专属工作流语义理解期间任务状态已变化，旧判断已作废。",
            )
        runtime = replace(
            runtime,
            semantic_intent=INTENT_CURRENT_WORKFLOW,
            workflow_intake_route=intake_route,
        )
        return _run_task_driver_turn(runtime, repo, task, turn)
    # A question about a finished plan is answered read-only from its stored
    # outputs before any routing; nothing here creates a plan or runs a Tool.
    if not has_existing_pending_contract:
        result_answer = semantic_lane._maybe_answer_result_question(
            runtime,
            repo,
            task,
            text=text,
            conversation=conversation,
        )
        if result_answer is not None:
            return result_answer
    return _UNHANDLED


def _handle_model_diagnostic_turn(runtime, repo, task, user_text):
    from .model_diagnostics import handle_model_diagnostic_request
    return handle_model_diagnostic_request(runtime, repo, task, user_text=user_text)


def _handle_feature_factory_turn(runtime, repo, task, user_text):
    from .feature_factory import handle_feature_factory_request
    return handle_feature_factory_request(runtime, repo, task, user_text=user_text)


def _handle_calibration_turn(runtime, repo, task, user_text):
    from .calibration import handle_calibration_request
    return handle_calibration_request(runtime, repo, task, user_text=user_text)


def _handle_bad_definition_turn(runtime, repo, task, user_text):
    from .bad_definition import handle_bad_definition_request
    return handle_bad_definition_request(runtime, repo, task, user_text=user_text)


def _handle_reject_inference_turn(runtime, repo, task, user_text):
    from .reject_inference import handle_reject_inference_request
    return handle_reject_inference_request(runtime, repo, task, user_text=user_text)


def _handle_feature_diagnostic_turn(runtime, repo, task, user_text):
    from .feature_diagnostics import handle_feature_diagnostic_request
    return handle_feature_diagnostic_request(runtime, repo, task, user_text=user_text)


def _handle_feature_preprocessing_turn(runtime, repo, task, user_text):
    from .feature_preprocessing import handle_feature_preprocessing_request
    return handle_feature_preprocessing_request(runtime, repo, task, user_text=user_text)


def _dispatch_semantic_handler(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
    semantic_decision,
    pending_adhoc,
) -> object:
    """Run only the deterministic lane selected by the accepted intent."""
    semantic_handler = {
        INTENT_CALIBRATION: lambda: _handle_calibration_turn(runtime, repo, task, turn.user_text),
        INTENT_BAD_DEFINITION: lambda: _handle_bad_definition_turn(runtime, repo, task, turn.user_text),
        INTENT_REJECT_INFERENCE: lambda: _handle_reject_inference_turn(runtime, repo, task, turn.user_text),
        INTENT_POST_LOAN: lambda: handle_post_loan_request(runtime, repo, task, user_text=turn.user_text),
        INTENT_FEATURE_DIAGNOSTIC: lambda: _handle_feature_diagnostic_turn(runtime, repo, task, turn.user_text),
        INTENT_FEATURE_PREPROCESSING: lambda: _handle_feature_preprocessing_turn(runtime, repo, task, turn.user_text),
        INTENT_FEATURE_FACTORY: lambda: _handle_feature_factory_turn(runtime, repo, task, turn.user_text),
        INTENT_MODEL_DIAGNOSTIC: lambda: _handle_model_diagnostic_turn(runtime, repo, task, turn.user_text),
        INTENT_ADHOC_QUERY: lambda: adhoc_lane._maybe_handle_adhoc_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            force_intent=True,
        ),
        INTENT_ADHOC_CONFIRM: lambda: adhoc_lane._maybe_handle_adhoc_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            pending_decision=INTENT_ADHOC_CONFIRM,
        ),
        INTENT_ADHOC_REJECT: lambda: adhoc_lane._maybe_handle_adhoc_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            pending_decision=INTENT_ADHOC_REJECT,
        ),
        INTENT_ADHOC_REVISE: lambda: adhoc_lane._maybe_handle_adhoc_turn(
            runtime,
            repo,
            task,
            user_text=turn.user_text,
            pending_decision=INTENT_ADHOC_REVISE,
        ),
        INTENT_DATASET_TRANSFORM: lambda: (
            dataset_turns_lane._maybe_handle_dataset_transform_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
                force_intent=True,
            )
        ),
        INTENT_DATASET_EXPORT: lambda: (
            dataset_turns_lane._maybe_handle_dataset_export_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
                force_intent=True,
            )
        ),
        INTENT_DATASET_ANALYSIS: lambda: (
            dataset_turns_lane._maybe_handle_dataset_analysis_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
                force_intent=True,
            )
        ),
        INTENT_STRATEGY_SAMPLE_BINDING: lambda: (
            strategy_request_lane._handle_strategy_sample_binding_intent(
                runtime,
                repo,
                task,
                user_text=text,
            )
        ),
        INTENT_STRATEGY_WORKFLOW: lambda: (
            strategy_request_lane._maybe_handle_strategy_request_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
                force_intent=True,
            )
        ),
        INTENT_SQL_QUERY: lambda: (
            conversation_actions_lane.handle_sql_query_turn(
                runtime, repo, task, user_text=turn.user_text,
            )
        ),
        INTENT_MONITORING_SCHEDULE: lambda: (
            conversation_actions_lane.handle_monitoring_schedule_turn(
                runtime, repo, task, user_text=turn.user_text,
            )
        ),
    }.get(semantic_decision.intent)
    if semantic_handler is not None:
        semantic_result = semantic_handler()
        if semantic_result is not None:
            return semantic_result
        return semantic_lane._semantic_intent_clarification_response(
            repo,
            task,
            user_text=text,
            reason="语义路由已识别，但确定性入口当前不满足执行条件。",
            pending_adhoc=pending_adhoc,
        )
    return _UNHANDLED


def _dispatch_semantic_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
    conversation: list,
    has_existing_pending_contract: bool,
) -> tuple[contracts_lane.DriverTurnRuntime, object]:
    """Authenticate state around semantic routing and retain the routed runtime."""
    semantic_decision = None
    pending_adhoc = None
    if (
        runtime.require_semantic_text_authorization
        and text.strip()
        and not has_existing_pending_contract
        and shared_lane._active_plan(runtime.plan_repo, task.id) is None
        and shared_lane.latest_open_gate(conversation) is None
    ):
        before_snapshot = _safe_semantic_intent_state_snapshot(runtime, repo, task)
        if before_snapshot is None:
            return runtime, semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason="当前任务或数据状态无法完成一致性校验，未执行任何动作。",
                pending_adhoc=adhoc_lane._latest_adhoc_pending(
                    repo.list_agent_messages(task.id)
                ),
            )
        try:
            semantic_context, allowed_intents, pending_adhoc = (
                semantic_lane._semantic_intent_route_contract(runtime, repo, task)
            )
        except Exception:  # noqa: BLE001 - incomplete material context must fail closed
            return runtime, semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason="当前任务或可用材料无法完成语义路由校验，未执行任何动作。",
                pending_adhoc=adhoc_lane._latest_adhoc_pending(
                    repo.list_agent_messages(task.id)
                ),
            )
        with _record_interrupted_intake(repo, task.id, text):
            semantic_decision = route_semantic_intent(
                runtime.llm_client,
                task_type=task.task_type,
                instruction=text,
                context=semantic_context,
                allowed_intents=allowed_intents,
            )
        if not semantic_decision.accepted:
            return runtime, semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason=semantic_decision.reason,
                diagnostics=getattr(semantic_decision, "diagnostics", None),
                pending_adhoc=pending_adhoc,
                about_results=(
                    semantic_lane._looks_like_question(text)
                    and semantic_lane._task_has_finished_results(runtime, task)
                ),
            )
        after_snapshot = _safe_semantic_intent_state_snapshot(runtime, repo, task)
        if after_snapshot is None or before_snapshot != after_snapshot:
            return runtime, semantic_lane._semantic_intent_clarification_response(
                repo,
                task,
                user_text=text,
                reason="语义复核期间任务状态已变化，旧判断已作废。",
                diagnostics=diagnostic(
                    "intent",
                    failure_code="snapshot_changed",
                    passes=(
                        getattr(semantic_decision, "diagnostics", None) or {}
                    ).get("passes", ()),
                ),
                pending_adhoc=adhoc_lane._latest_adhoc_pending(
                    repo.list_agent_messages(task.id)
                ),
            )
        runtime = replace(runtime, semantic_intent=semantic_decision.intent)

        semantic_result = _dispatch_semantic_handler(
            runtime, repo, task, turn, text, semantic_decision, pending_adhoc,
        )
        if semantic_result is not _UNHANDLED:
            return runtime, semantic_result
        # A current-workflow or risk-kind decision deliberately bypasses every
        # generic lexical detector below. The task state machine and its typed
        # compiler/validator remain the only owners of the next action.
        if semantic_decision.intent in {
            INTENT_CURRENT_WORKFLOW,
            INTENT_DATASET_JOIN,
            INTENT_RISK_PROFITABILITY,
            INTENT_RISK_VTG_TERMINAL,
            INTENT_RISK_STANDARD_VINTAGE,
        }:
            return runtime, _run_task_driver_turn(runtime, repo, task, turn)
    return runtime, _UNHANDLED


def _reviewed_entry_handler(task, text):
    if task.task_type == TASK_TYPE_STRATEGY and is_post_loan_start(text):
        return handle_post_loan_request
    if task.task_type in BAD_DEFINITION_TASK_TYPES and is_bad_definition_text(text):
        return _handle_bad_definition_turn
    if task.task_type == TASK_TYPE_MODELING and is_calibration_text(text):
        return _handle_calibration_turn
    if task.task_type == TASK_TYPE_MODELING and is_reject_inference_text(text):
        return _handle_reject_inference_turn
    if task.task_type in FEATURE_DIAGNOSTIC_TASK_TYPES and is_feature_diagnostic_text(text):
        return _handle_feature_diagnostic_turn
    if task.task_type in PREPROCESSING_TASK_TYPES and is_feature_preprocessing_text(text):
        return _handle_feature_preprocessing_turn
    if task.task_type in FEATURE_FACTORY_TASK_TYPES and is_feature_factory_text(text):
        return _handle_feature_factory_turn
    if task.task_type == TASK_TYPE_MODELING and is_model_diagnostic_text(text):
        return _handle_model_diagnostic_turn
    return None


def _dispatch_legacy_text_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    turn: _DriverTurnInput,
    text: str,
) -> object:
    """Preserve the existing narrow-to-general lexical fallback order."""
    # The reviewed-entry lanes below only start new proposals. While a plan
    # runs or a gate waits, a reply such as "缺失填补改用中位数，其余确认" is an
    # answer to that gate, so it belongs to the task driver, not to a lane
    # that would refuse it for having an active plan.
    handler = _reviewed_entry_handler(task, text)
    if (handler is not None and shared_lane._active_plan(runtime.plan_repo, task.id) is None
            and shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is None):
        return handler(runtime, repo, task, user_text=turn.user_text)
    # A positive command to create StrategySampleDesign owns phrases such as
    # "不设筛选" and "不丢弃缺失标签": those are sample-design contract fields,
    # not authorization to mutate the dataset.  Give only this narrowly
    # recognized Strategy workflow first refusal before the generic transform
    # detector.  References to an already-fixed SampleDesign do not match
    # utterance_targets_strategy_sample_design(), so genuine data-processing
    # requests retain the transform route and its existing safety checks.
    # Diagnostic population declarations likewise contain "筛选" without
    # authorizing data mutation; their closed request grammar owns the clause.
    if (
        task.task_type == TASK_TYPE_STRATEGY
        and (
            utterance_targets_strategy_sample_design(text)
            or strategy_request_lane.diagnostic_intent(text)
            or strategy_request_lane.business_context_intent(text)
        )
    ):
        strategy_sample_design_request = (
            strategy_request_lane._maybe_handle_strategy_request_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
            )
        )
        if strategy_sample_design_request is not None:
            return strategy_sample_design_request
    # Dataset changes get first refusal over descriptive analysis.  Phrases
    # such as "填充缺失值" describe a governed mutation, not a request for a
    # missing-value report; the transform always creates an immutable child.
    dataset_transform = dataset_turns_lane._maybe_handle_dataset_transform_turn(
        runtime,
        repo,
        task,
        user_text=turn.user_text,
    )
    if dataset_transform is not None:
        return dataset_transform
    dataset_export = dataset_turns_lane._maybe_handle_dataset_export_turn(
        runtime,
        repo,
        task,
        user_text=turn.user_text,
    )
    if dataset_export is not None:
        return dataset_export
    if task.task_type == TASK_TYPE_STRATEGY and (
        utterance_targets_candidate_monthly_stability(text)
        or utterance_targets_model_score_comparison_v2(text)
        or utterance_targets_interactive_tree_frontier_group_materialization(text)
        or utterance_targets_interactive_tree_frontier_materialization(text)
        or utterance_targets_scorecard_band_build(text)
        or utterance_targets_scorecard_cutoff_selection(text)
        or utterance_targets_strategy_sample_design(text)
        or utterance_targets_strategy_dsl_delivery(text)
        or utterance_targets_strategy_report_bundle_v2(text)
        or utterance_targets_strategy_impact_cube(text)
        or utterance_targets_strategy_pool_stability(text)
        or strategy_contracts_lane._STRATEGY_MODEL_EVIDENCE_V2_REQUEST_RE.search(text)
        is not None
    ):
        strategy_evidence_request = (
            strategy_request_lane._maybe_handle_strategy_request_turn(
                runtime,
                repo,
                task,
                user_text=turn.user_text,
            )
        )
        if strategy_evidence_request is not None:
            return strategy_evidence_request
    # Explicit dataset diagnostics are narrower than the strategy compiler's
    # generic "分析" operation. Give this branch first refusal so phrases such
    # as "分析当前样本" cannot be mistaken for a request to design a strategy.
    dataset_analysis = dataset_turns_lane._maybe_handle_dataset_analysis_turn(
        runtime,
        repo,
        task,
        user_text=turn.user_text,
    )
    if dataset_analysis is not None:
        return dataset_analysis
    # A strategy-specific request gets first refusal only when it names both a
    # strategy subject and an operation. Raw data questions then retain the S6
    # ad-hoc path; anything else falls through to the normal task handler.
    strategy_request = strategy_request_lane._maybe_handle_strategy_request_turn(
        runtime,
        repo,
        task,
        user_text=turn.user_text,
    )
    if strategy_request is not None:
        return strategy_request
    adhoc = adhoc_lane._maybe_handle_adhoc_turn(
        runtime, repo, task, user_text=turn.user_text
    )
    if adhoc is not None:
        return adhoc
    return _UNHANDLED


def _dispatch_driver_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str | None,
    agent_client,
    auto_accept_enabled: bool = False,
    selection: list | None = None,
    dedup_strategies: dict | None = None,
    adjust_params: dict | None = None,
    expected_step_id: str | None = None,
    expected_plan_id: str | None = None,
    expected_plan_status: str | None = None,
    expected_plan_revision: int | None = None,
    expected_plan_fingerprint: str | None = None,
    expected_step_fingerprint: str | None = None,
    strategy_request: Mapping[str, object] | None = None,
    portfolio_request: Mapping[str, object] | None = None,
    labeling_request: Mapping[str, object] | None = None,
    model_monitoring_request: Mapping[str, object] | None = None,
    model_diagnostic_request: Mapping[str, object] | None = None,
    feature_preprocessing_request: Mapping[str, object] | None = None,
    feature_diagnostic_request: Mapping[str, object] | None = None,
    post_loan_request: Mapping[str, object] | None = None,
    reject_inference_request: Mapping[str, object] | None = None,
    calibration_request: Mapping[str, object] | None = None,
    bad_definition_request: Mapping[str, object] | None = None,
    feature_factory_request: Mapping[str, object] | None = None,
    confirmation_source: str = CONFIRMATION_SOURCE_HUMAN,
    ui_action: str | None = None,
    recovery_bypass: bool = False,
) -> dict:
    """Dispatch one turn through its ordered, short-circuiting stages."""
    turn = _DriverTurnInput(
        user_text=user_text,
        agent_client=agent_client,
        auto_accept_enabled=auto_accept_enabled,
        selection=selection,
        dedup_strategies=dedup_strategies,
        adjust_params=adjust_params,
        expected_step_id=expected_step_id,
        expected_plan_id=expected_plan_id,
        expected_plan_status=expected_plan_status,
        expected_plan_revision=expected_plan_revision,
        expected_plan_fingerprint=expected_plan_fingerprint,
        expected_step_fingerprint=expected_step_fingerprint,
        strategy_request=strategy_request,
        portfolio_request=portfolio_request,
        labeling_request=labeling_request,
        model_monitoring_request=model_monitoring_request,
        model_diagnostic_request=model_diagnostic_request,
        feature_preprocessing_request=feature_preprocessing_request,
        feature_diagnostic_request=feature_diagnostic_request,
        post_loan_request=post_loan_request,
        reject_inference_request=reject_inference_request,
        calibration_request=calibration_request,
        bad_definition_request=bad_definition_request,
        feature_factory_request=feature_factory_request,
        confirmation_source=confirmation_source,
        ui_action=ui_action,
        recovery_bypass=recovery_bypass,
    )
    result = _dispatch_typed_turn(runtime, repo, task, turn)
    if result is not _UNHANDLED:
        return result
    result = _dispatch_recovery_turn(runtime, repo, task, turn)
    if result is not _UNHANDLED:
        return result
    text = str(user_text or "")
    result = _dispatch_setup_answer(runtime, repo, task, turn, text)
    if result is not _UNHANDLED:
        return result
    conversation = repo.list_agent_messages(task.id)
    result = _dispatch_pending_answer(runtime, repo, task, turn, text, conversation)
    if result is not _UNHANDLED:
        return result
    has_existing_pending_contract = _has_existing_pending_contract(task, conversation)
    result = _dispatch_contextual_turn(
        runtime, repo, task, turn, text, conversation, has_existing_pending_contract,
    )
    if result is not _UNHANDLED:
        return result
    runtime, result = _dispatch_semantic_turn(
        runtime, repo, task, turn, text, conversation, has_existing_pending_contract,
    )
    if result is not _UNHANDLED:
        return result
    result = _dispatch_legacy_text_turn(runtime, repo, task, turn, text)
    if result is not _UNHANDLED:
        return result
    return _run_task_driver_turn(runtime, repo, task, turn)


def agent_autodrive_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    client,
) -> None:
    parent = getattr(runtime, "llm_budget", None)
    budget = TurnBudget(
        max_calls=shared_lane._auto_gate_budget(runtime, task.id) * 2,
        max_seconds=parent.max_seconds if parent is not None else TurnBudget.from_client(client).max_seconds,
        deadline=parent.deadline if parent is not None else None,
        scope="auto",
    )
    # Standalone compatibility calls may use a lightweight runtime double.
    if isinstance(runtime, contracts_lane.DriverTurnRuntime):
        runtime = bind_turn_budget(runtime, budget)
    with llm_budget_scope(budget):
        try:
            _agent_autodrive_turn(runtime, repo, task, client=budget.wrap(client))
        except TurnBudgetExceeded as exc:
            if parent is not None:
                raise
            budget_stop_response(repo, task.id, exc)


def _agent_autodrive_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    client,
) -> None:
    turn_fn = _registry_lane.DRIVER_TURN_FUNCS[task.task_type]
    max_gates = shared_lane._auto_gate_budget(runtime, task.id)
    processed_gates = 0
    from marvis.llm_outbound import OutboundContextError

    def halt_for_human(code: str, detail: str, *, technical_detail: str | None = None) -> None:
        # Every exit that leaves a gate open says so in the conversation. A
        # silent return reads as the agent having stopped responding, and the
        # preceding "AUTO decided ..." message would otherwise stand as the
        # last word on a step that did not actually move.
        content = f"自动决定没有执行：{detail}当前节点仍在等待，请手动确认或调整。"
        metadata = {"intent": "agent_error", "kind": "auto_halt", "code": code}
        if technical_detail is not None:
            # Existing diagnostic cards put raw exceptions in a code disclosure;
            # no tool status or identifier is interpolated into normal prose.
            metadata["error_diagnostic"] = {
                "schema_version": "workflow_error.v1", "code": code,
                "title": "自动决定没有执行", "summary": content,
                "technical_detail": technical_detail,
            }
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content=content,
            metadata=metadata,
        )

    acted_gate_key = None
    while True:
        # A turn can start at the pre-plan C1 gate and create its real plan only
        # after the first AUTO decision.  Re-read the bounded tier budget before
        # each subsequent gate so that the newly known plan depth is honored;
        # otherwise the one-time eight-gate fallback can stop immediately before
        # the mandatory human gate it was meant to reach.
        max_gates = max(max_gates, shared_lane._auto_gate_budget(runtime, task.id))
        budget = getattr(runtime, "llm_budget", None)
        if budget is not None and budget.scope == "auto":
            budget.max_calls = max(budget.max_calls, max_gates * 2)
        if processed_gates >= max_gates:
            break
        gate = shared_lane.latest_open_gate(repo.list_agent_messages(task.id))
        if gate is None:
            return
        # Content alone is not enough: a re-run step often keeps its generic
        # prompt text while run_seq, tables and the confirmation snapshot in
        # the metadata change. Only a gate identical in both counts as "nothing
        # moved"; anything else falls back to the gate budget.
        gate_key = hashlib.sha256(
            json.dumps(
                [gate.get("content"), gate.get("metadata")],
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        ).hexdigest()
        if acted_gate_key is not None and gate_key == acted_gate_key:
            # The previous AUTO action returned without error yet the very same
            # gate is open again: nothing moved. Repeating the action until the
            # budget runs out only stacks identical "AUTO confirmed" messages.
            halt_for_human(
                "auto_action_no_progress",
                "平台执行后节点没有变化。",
            )
            return
        c1 = (gate.get("metadata") or {}).get("join_c1")
        if (
            task.task_type in {TASK_TYPE_MODELING, TASK_TYPE_FEATURE_ANALYSIS}
            and isinstance(c1, dict)
            and not c1.get("target_col")
        ):
            anchor = next(
                (item for item in c1.get("files", [])
                 if item.get("dataset_id") == c1.get("anchor_id")),
                {},
            )
            if len(anchor.get("target_candidates") or []) > 1:
                # A schema ambiguity is a missing business choice, not a low-risk
                # approval. Preserve the actionable C1 prompt; a bare AUTO
                # confirm cannot select a target and only appends a false error.
                return
        processed_gates += 1
        # MEM-1 read side: attach a read-only 【历史同类实验】 anchor to the gate
        # metadata (rendered by auto_drive._format_gate) before the LLM sees it.
        # build_memory_anchor is a strict no-op (returns None) unless this is a
        # modeling select-experiment/tuning gate with comparable history and the
        # reference_cross_task policy is on, so every other gate/task type is
        # completely unaffected.
        memory_anchor = None
        driver_settings = getattr(runtime, "settings", None)
        if driver_settings is not None:
            memory_anchor = build_memory_anchor(
                driver_settings,
                task,
                gate_metadata=gate.get("metadata")
                if isinstance(gate.get("metadata"), dict)
                else {},
            )
        if memory_anchor is not None:
            gate = dict(gate)
            gate_metadata = dict(gate.get("metadata") or {})
            gate_metadata["memory_anchor"] = memory_anchor["lines"]
            gate["metadata"] = gate_metadata
        try:
            metadata = gate.get("metadata") or {}
            if metadata.get("kind") == "plan_overview":
                from marvis.llm_outbound_plan_overview import approved_plan_overview

                overview = approved_plan_overview(runtime.plan_repo, runtime.plan_validator,
                    task_id=task.id, gate_metadata=metadata)
                decision = decide_gate(client, gate=gate, plan_overview=overview)
            elif isinstance(metadata.get("join_c1"), dict):
                from marvis.llm_outbound_role_assignment import approved_role_assignment

                roles = approved_role_assignment(repo, runtime.settings,
                    task_id=task.id, gate_metadata=metadata)
                decision = decide_gate(client, gate=gate, role_assignment=roles)
            else:
                decision = decide_gate(client, gate=gate)
        except (LLMClientError, OutboundContextError) as exc:
            repo.add_agent_message(
                task.id,
                role="assistant",
                stage="chat",
                content="自动决策未完成，请手动确认或重试。",
                metadata={
                    "intent": "agent_error",
                    "error_diagnostic": {
                        "schema_version": "workflow_error.v1", "code": "auto_decision_failed",
                        "title": "自动决策未完成", "summary": "当前节点仍在等待，请手动确认或重试。",
                        "technical_detail": str(exc),
                    },
                },
            )
            return
        action = decision["action"]
        decision_meta = {"intent": "agent_decision", "action": action}
        for key in (
            "params",
            "selection",
            "dedup_strategies",
            "replan_goal",
            "clarifying_question",
            "confidence",
            "safety_rationale",
            "platform_policy_reason",
        ):
            if key in decision:
                decision_meta[key] = decision[key]
        if memory_anchor is not None:
            decision_meta["memory_references"] = memory_anchor["references"]
        decision_message = repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content=typed_ui_lane._auto_decision_content(decision),
            metadata=decision_meta,
        )
        if memory_anchor is not None and driver_settings is not None:
            try:
                audit_agent_memory_use_from_store(
                    AgentMemoryStore(driver_settings.db_path),
                    decision_message,
                    task_id=task.id,
                )
            except Exception as exc:
                repo.add_agent_message(
                    task.id,
                    role="assistant",
                    stage="chat",
                    content=(
                        "自动决策引用的历史记忆未能写入审计记录；"
                        "为避免无审计执行，本次已停止。请重试或手动确认当前步骤。"
                    ),
                    metadata={
                        "intent": "agent_error",
                        "kind": "governance_block",
                        "code": "memory_use_audit_failed",
                        "decision_message_id": (
                            decision_message.get("id")
                            if isinstance(decision_message, dict)
                            else None
                        ),
                        "error_type": type(exc).__name__,
                    },
                )
                return
        gate_meta = (
            gate.get("metadata") if isinstance(gate.get("metadata"), dict) else {}
        )
        gate_step_id = gate_meta.get("step_id")
        acted_gate_key = gate_key
        if action == "confirm":
            try:
                turn_fn(
                    runtime,
                    repo,
                    task,
                    user_text="确认",
                    expected_step_id=gate_step_id,
                    confirmation_source=CONFIRMATION_SOURCE_AUTO,
                )
            except DriverError as exc:
                halt_for_human("auto_confirm_rejected", "平台拒绝了自动确认。", technical_detail=str(exc))
                return
            continue
        if action == "adjust":
            params = (
                decision.get("params")
                if isinstance(decision.get("params"), dict)
                else None
            )
            selection = (
                decision.get("selection")
                if isinstance(decision.get("selection"), list)
                else None
            )
            dedup = (
                decision.get("dedup_strategies")
                if isinstance(decision.get("dedup_strategies"), dict)
                else None
            )
            if not (params or selection or dedup):
                halt_for_human(
                    "auto_adjust_without_values",
                    "模型要求调整，但没有给出任何可执行的调整值。",
                )
                return
            try:
                turn_fn(
                    runtime,
                    repo,
                    task,
                    user_text=decision["reason"],
                    selection=selection,
                    dedup_strategies=dedup,
                    adjust_params=params,
                    expected_step_id=gate_meta.get("step_id"),
                    confirmation_source=CONFIRMATION_SOURCE_AUTO,
                )
            except DriverError as exc:
                halt_for_human("auto_adjust_rejected", "平台拒绝了自动调整。", technical_detail=str(exc))
                return
            continue
        if action == "replan":
            # AGT-8: go straight to the driver's structured replan path instead of
            # feeding replan_goal back as free-text user_text. Text loopback risked
            # (a) is_confirm misreading a phrase like "……并继续调参" as a plain
            # confirm and confirming the very gate that was supposed to be
            # restructured (same root cause as AGT-1), and (b) an extra LLM
            # round-trip re-classifying a decision that was already structured,
            # which could misjudge it as clarify and silently drop the replan.
            goal = decision.get("replan_goal") or decision["reason"]
            plan_id = gate_meta.get("plan_id")
            if not plan_id:
                halt_for_human(
                    "auto_replan_without_plan",
                    "模型要求重规划，但当前节点还没有对应的计划。",
                )
                return
            driver = shared_lane._driver(runtime)
            try:
                turn = driver.replan_structured(
                    plan_id=plan_id,
                    goal=goal,
                    expected_step_id=gate_step_id,
                    confirmation_source=CONFIRMATION_SOURCE_AUTO,
                )
            except DriverError as exc:
                halt_for_human("auto_replan_rejected", "平台拒绝了自动重规划。", technical_detail=str(exc))
                return
            shared_lane.append_driver_messages(repo, task, turn, runtime=runtime)
            continue
        return
    # AGT-7: the budget ran out with a gate STILL open (every iteration matched a
    # real gate and looped back via confirm/adjust/replan) — tell the user
    # explicitly instead of silently going quiet, which previously looked like
    # the agent had inexplicably stopped responding.
    if shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None:
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content=(
                f"🤖 AUTO 已连续自动处理 {max_gates} 个节点，为安全起见转人工确认；"
                "请查看当前节点，确认没问题就点确认，或直接说要怎么调整。"
            ),
            metadata={"intent": "agent_budget_exhausted", "max_gates": max_gates},
        )
