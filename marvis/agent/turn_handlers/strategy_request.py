"""Strategy request for governed Agent turns."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence
from marvis.llm_outbound_gate_context import authorization_gate
from marvis.agent.instruction_router import route_instruction
from marvis.agent.plan_driver import CONFIRMATION_SOURCE_AUTO
from marvis.agent.plan_driver import DriverError
from marvis.agent.plan_driver import is_confirm
from marvis.agent.quick_replies import quick_reply
from marvis.agent.quick_replies import with_quick_replies
from marvis.agent.semantic_intent import INTENT_STRATEGY_SAMPLE_BINDING
from marvis.agent.strategy_request_compiler import CompiledStrategyRequestDraft
from marvis.agent.strategy_request_compiler import StandardWorkflowRequestDraft
from marvis.agent.strategy_request_compiler import StrategyRequestDraft
from marvis.agent.strategy_request_compiler import compile_strategy_request
from marvis.agent.strategy_request_compiler.development import (
    development_slot_summary,
)
from marvis.agent.strategy_request_compiler.development import (
    is_strategy_development_request,
)
from marvis.agent.strategy_request_compiler.development import (
    merge_development_slots,
)
from marvis.agent.strategy_request_compiler.development import (
    missing_development_slots,
)
from marvis.agent.strategy_request_compiler.development import (
    parse_development_slots,
)
from marvis.agent.strategy_request_compiler.development import utterance_cancels
from marvis.agent.strategy_request_compiler.development import (
    utterance_is_conditional,
)
from marvis.agent.strategy_request_compiler.development import (
    utterance_is_question,
)
from marvis.agent.strategy_request_compiler.development import utterance_starts
from marvis.agent.strategy_request_compiler.development import (
    utterance_targets_other_strategy_operation,
)
from marvis.agent.strategy_request_compiler.development import (
    utterance_withholds,
)
from marvis.agent.strategy_request_compiler.core import ground_sample_design_command
from marvis.agent.strategy_request_compiler.development import (
    missing_sample_design_answer,
    parse_sample_design_answer,
    propose_sample_design,
    sample_design_blockers,
    sample_design_command,
    sample_design_maturity_gap,
    sample_design_profile_columns,
    sample_design_proposal_lines,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_candidate_monthly_stability,
)
from marvis.agent.strategy_request_compiler import (
    utterance_targets_interactive_tree_frontier_group_materialization,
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
    utterance_targets_strategy_pool_materialize,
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
from marvis.agent.strategy_request_compiler import validate_strategy_request
from marvis.agent.strategy_setup import STRATEGY_INTENT_FULL_DEVELOPMENT
from marvis.agent.strategy_setup import STRATEGY_INTENT_MONITORING
from marvis.agent.strategy_setup import STRATEGY_INTENT_RULE_MINING
from marvis.agent.strategy_setup import StrategySetupError
from marvis.agent.strategy_setup import build_strategy_dataset_context
from marvis.agent.strategy_setup import preview_strategy_dataset_context
from marvis.agent.strategy_workflows import StrategyWorkflowPreparationContext
from marvis.agent.strategy_workflows import StrategyWorkflowValidationError
from marvis.agent.strategy_workflows import prepare_strategy_plan
from marvis.agent.strategy_workflows._diagnostics import DIAGNOSTIC_WORKFLOWS
from marvis.agent.business_context_setup import business_context_intent, compile_business_context, prepare_business_context, BUSINESS_CONTEXT_ERRORS
from marvis.agent.strategy_request_compiler.diagnostics import diagnostic_intent
from .strategy_diagnostics import (
    compile_chinese_diagnostic,
    decorate_diagnostic_overview,
    diagnostic_plan_slots,
    diagnostic_workspace_digest,
)
from marvis.agent.workflow_recovery import is_explicit_workflow_retry
from marvis.agent.workflow_recovery import latest_unresolved_workflow_failure
from marvis.data.errors import DatasetContentDriftError
from marvis.data.workspace import DataSemanticMapping
from marvis.data.workspace import DataWorkspaceDraft
from marvis.domain import TASK_TYPE_MODELING
from marvis.domain import TASK_TYPE_STRATEGY
from marvis.domain import TaskRecord
from marvis.llm_client import LLMClientError
from marvis.packs.strategy.project_context import (
    strategy_project_context_structured_request_sha256,
)
from marvis.repositories.data_workspace import DataWorkspaceDataError
from marvis.repositories.data_workspace import DataWorkspaceDatasetNotFound
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.data_workspace import DataWorkspaceRevisionConflict
from marvis.repositories.pending_strategy_requests import (
    PendingStrategyRequestConflictError,
)
from marvis.repositories.pending_strategy_requests import (
    PendingStrategyRequestNotFoundError,
)
from marvis.repositories.pending_strategy_requests import (
    PendingStrategyRequestRepository,
)
from marvis.repositories.strategy import StrategyRepository
from marvis.repositories.strategy_project_context import StrategyProjectContextDataError
from marvis.repositories.strategy_project_context import (
    StrategyProjectContextRepository,
)
from marvis.repositories.tasks import TaskRepository
from marvis.strategy_lifecycle import ASSET_STATUS_ADOPTED_LOCAL
from pathlib import Path
import logging
import sqlite3
from . import adhoc as adhoc_lane
from . import c1_state as c1_state_lane
from . import contracts as contracts_lane
from . import data_context as data_context_lane
from . import feature as feature_lane
from . import responses as responses_lane
from . import semantic as semantic_lane
from . import semantic_authorization as semantic_authorization_lane
from . import shared as shared_lane
from . import strategy_candidates as strategy_candidates_lane
from . import strategy_contracts as strategy_contracts_lane
from . import strategy_evidence as strategy_evidence_lane
from . import strategy_sample as strategy_sample_lane
from . import strategy_turns as strategy_turns_lane
from . import typed_ui as typed_ui_lane

logger = logging.getLogger(__name__)


def _handle_strategy_sample_binding_intent(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str,
) -> dict:
    """Bind the sole authenticated strategy sample without creating a plan.

    Two independent semantic passes authorize only the operation kind.  This
    handler never infers identifiers from action keywords: it grounds the exact
    file and target names in the utterance, re-resolves the single candidates
    exposed in the reviewed route context, validates the full target column,
    pins the normalized bytes, and atomically commits dataset target semantics,
    task target, workspace, audit, and conversation state.
    """

    try:
        route_context = semantic_lane._semantic_strategy_sample_binding_context(
            runtime, task
        )
        if not bool(route_context.get("strategy_sample_binding_available")):
            raise StrategySetupError(
                "当前材料不能唯一确定一个可绑定的策略样本与二元目标列。"
            )
        names = route_context.get("available_strategy_samples")
        if not isinstance(names, list) or len(names) != 1:
            raise StrategySetupError("当前策略样本候选不唯一。")
        expected_relative_name = str(names[0])
        expected_name = Path(expected_relative_name).name
        target_col = str(
            route_context.get("strategy_sample_target_candidate") or ""
        ).strip()
        if not target_col:
            raise StrategySetupError("当前策略样本的二元目标列不唯一。")
        if not semantic_authorization_lane._instruction_explicitly_names_identifier(
            user_text, expected_name
        ):
            raise StrategySetupError(
                f"原话没有明确指定当前唯一策略样本 `{expected_name}`。"
            )
        if not semantic_authorization_lane._instruction_explicitly_names_identifier(
            user_text, target_col
        ):
            raise StrategySetupError(
                f"原话没有明确指定当前目标/坏样本字段 `{target_col}`。"
            )

        source_materials = semantic_lane._semantic_workflow_source_materials(task)
        if (
            len(source_materials) != 1
            or str(source_materials[0].get("relative_path") or "")
            != expected_relative_name
        ):
            raise StrategySetupError("策略样本材料在语义复核后发生变化。")
        expected_source_sha = str(source_materials[0].get("sha256") or "")

        workspace_repo = DataWorkspaceRepository(runtime.settings.db_path)
        snapshot = workspace_repo.get_or_default(task.id)
        if snapshot.active_dataset_id is not None:
            raise StrategySetupError("当前 DataWorkspace 已有活动数据，未覆盖原绑定。")

        backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
        preview = preview_strategy_dataset_context(
            registry,
            backend,
            task.id,
            task.source_dir,
            target_col=None,
        )
        if preview.dataset_name != expected_name or preview.target_col != target_col:
            raise StrategySetupError("策略样本或目标列在绑定前发生变化。")

        context = build_strategy_dataset_context(
            registry,
            backend,
            task.id,
            task.source_dir,
            target_col=target_col,
            require_target=True,
        )
        if (
            context.target_col != target_col
            or tuple(context.columns) != tuple(preview.columns)
            or not context.dataset_content_hash
        ):
            raise StrategySetupError("注册后的策略样本身份或目标列与已复核候选不一致。")
        source_identity = registry.source_identity(context.dataset_id)
        if (
            not isinstance(source_identity, dict)
            or source_identity.get("original_name") != expected_name
            or (
                expected_source_sha
                and source_identity.get("sha256") != expected_source_sha
            )
        ):
            raise StrategySetupError("注册后的策略样本来源身份与已复核材料不一致。")

        binding = registry.authenticate_dataset_binding(
            context.dataset_id,
            expected_task_id=task.id,
            expected_content_hash=context.dataset_content_hash,
        )
        if target_col not in set(registry.authenticated_binding_column_names(binding)):
            raise StrategySetupError(f"目标列 `{target_col}` 不在认证后的策略样本中。")
        strategy_sample_lane._validate_strategy_sample_design_target(
            registry,
            backend,
            dataset_id=binding.dataset_id,
            target_col=target_col,
        )

        completion_content = (
            f"已绑定 `{expected_name}` 为当前策略样本，并将 `{target_col}` "
            "确认为目标/坏样本字段。当前只完成了受认证的数据绑定，"
            "没有创建或执行策略计划。\n\n"
            "要继续创建 StrategySampleDesign V2，请补充并确认："
            "坏样本取值（0/1）、缺失标签处理政策、审批人群与风险人群及其关系、"
            "分区规则、成熟度、表现窗、观察窗和字段绑定。"
            "平台不会替你推断这些口径。"
        )

        def persist_binding(conn: sqlite3.Connection) -> None:
            registry.persist_authenticated_target_on_connection(
                conn,
                binding,
                target_col,
            )
            repo.update_target_col_on_connection(conn, task.id, target_col)
            repo.add_agent_message_on_connection(
                conn,
                task.id,
                role="user",
                stage="chat",
                content=user_text,
                metadata={"intent": INTENT_STRATEGY_SAMPLE_BINDING},
            )
            repo.add_agent_message_on_connection(
                conn,
                task.id,
                role="assistant",
                stage="chat",
                content=completion_content,
                metadata={
                    "intent": INTENT_STRATEGY_SAMPLE_BINDING,
                    "kind": "data_workspace_binding",
                    "code": "strategy_sample_binding_complete",
                    "dataset_id": binding.dataset_id,
                    "dataset_content_hash": binding.content_hash,
                    "dataset_name": expected_name,
                    "dataset_relative_path": expected_relative_name,
                    "target_col": target_col,
                    "missing_controls": list(
                        strategy_contracts_lane._STRATEGY_SAMPLE_DESIGN_V2_MISSING_CONTROLS
                    ),
                },
            )

        workspace_repo.save_initial_binding(
            task.id,
            DataWorkspaceDraft(
                active_dataset_id=binding.dataset_id,
                active_dataset_content_hash=binding.content_hash,
                page="overview",
                selected_field=target_col,
                semantic_mapping=DataSemanticMapping(
                    target_col=target_col,
                    field_roles={target_col: "target"},
                    business_names={},
                ),
            ),
            expected_revision=snapshot.revision,
            audit={
                "actor": "user:strategy-sample-binding",
                "detail": {
                    "reason": ("bind semantic-authorized strategy sample and target"),
                    "dataset_id": binding.dataset_id,
                    "dataset_content_hash": binding.content_hash,
                    "dataset_name": expected_name,
                    "dataset_relative_path": expected_relative_name,
                    "target_col": target_col,
                },
            },
            dataset_authenticator=lambda: (
                registry.verify_authenticated_binding_snapshot(binding)
            ),
            on_connection=persist_binding,
        )
        return responses_lane.join_turn_response(repo, task.id)
    except (
        DataWorkspaceDataError,
        DataWorkspaceDatasetNotFound,
        DataWorkspaceRevisionConflict,
        DatasetContentDriftError,
        KeyError,
        OSError,
        StrategySetupError,
        TypeError,
        ValueError,
    ) as exc:
        return semantic_lane._semantic_intent_clarification_response(
            repo,
            task,
            user_text=user_text,
            reason=str(exc),
        )


def _specialized_workflow_intake_is_pending(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    conversation: list[dict],
) -> bool:
    """Whether the task-owned workflow still owns its initial text turn.

    Task type is already a governed workflow selection.  Before that workflow
    has published a plan or a C1 setup contract, a generic data-analysis route
    must not reinterpret its first natural-language specification.  A previous
    fail-closed clarification does not consume the intake, so the user can
    safely retry with a clearer instruction.
    """

    if task.task_type not in contracts_lane._SPECIALIZED_WORKFLOW_INTAKE_TYPES:
        return False
    if runtime.plan_repo.list_plans_for_task(task.id):
        return False
    if c1_state_lane._latest_c1_state(conversation) is not None:
        return False
    if feature_lane._latest_feature_target_state(conversation) is not None:
        return False
    if adhoc_lane._latest_adhoc_pending(conversation) is not None:
        return False
    return True


def _specialized_workflow_intake_route(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    *,
    instruction: str,
) -> tuple[dict[str, object] | None, str]:
    """Ask the selected workflow's own LLM contract whether intake may start.

    This is deliberately not another top-level intent taxonomy.  The task type
    already selected modeling or feature analysis; the LLM only decides whether
    the current utterance is an unconditional workflow command and, for
    modeling, extracts the bounded controls already owned by modeling setup.
    Questions, conditions, refusals, malformed replies, and low confidence all
    leave the task unchanged.
    """

    if runtime.llm_client is None:
        return (None, "当前专属工作流没有可用的语义理解模型，未创建计划。")

    is_modeling = task.task_type == TASK_TYPE_MODELING
    param_schema = (
        data_context_lane._modeling_intake_param_schema(task) if is_modeling else []
    )
    gate_context = authorization_gate("create_workflow_plan", bindings={"workflow_family": task.task_type})
    try:
        route = route_instruction(
            runtime.llm_client,
            gate_context=gate_context,
            instruction=instruction,
            param_schema=param_schema,
            strict_contract=True,
        )
    except LLMClientError:
        return (None, "专属工作流语义理解失败，未创建计划。")

    reason = str(route.get("reason") or "").strip() or "首轮工作流授权不明确。"
    if route.get("confidence") != "high" or bool(
        str(route.get("constraint") or "").strip()
    ):
        return (None, reason)

    action = route.get("action")
    params = route.get("params")
    if not isinstance(params, dict):
        return (None, reason)
    if action == "confirm":
        if route.get("explicit_authorization") is not True or params:
            return (None, reason)
    elif (
        is_modeling
        and action == "adjust"
        and route.get("explicit_authorization") is False
        and params
        and set(params) <= contracts_lane._MODELING_INTAKE_PARAM_NAMES
    ):
        pass
    else:
        return (None, reason)
    from marvis.agent.semantic_authorization import review_semantic_authorization

    review = review_semantic_authorization(
        runtime.llm_client,
        gate_context=gate_context,
        instruction=instruction,
        proposed_params=params,
    )
    if review.authorized:
        return (dict(route), reason)
    return (None, review.reason or "独立语义复核未确认当前创建计划的无条件授权。")


def _is_strategy_request_intent(text: str) -> bool:
    """Recognize standard strategy requests plus narrow tree-build shorthand."""

    from marvis.agent.asset_stability_request import is_asset_stability_command
    return bool(
        is_asset_stability_command(text)
        or diagnostic_intent(text)
        or business_context_intent(text)
        or
        utterance_targets_candidate_monthly_stability(text)
        or utterance_targets_model_score_comparison_v2(text)
        or utterance_targets_interactive_tree_frontier_group_materialization(text)
        or utterance_targets_scorecard_band_build(text)
        or utterance_targets_scorecard_cutoff_selection(text)
        or utterance_targets_strategy_dsl_delivery(text)
        or utterance_targets_strategy_pool_materialize(text)
        or utterance_targets_strategy_pool_stability(text)
        or strategy_contracts_lane._STRATEGY_AUTOMATIC_TREE_SHORTHAND_RE.search(text)
        or (
            strategy_contracts_lane._STRATEGY_REQUEST_ACTION_RE.search(text)
            and strategy_contracts_lane._STRATEGY_REQUEST_SUBJECT_RE.search(text)
        )
    )


def _handle_structured_strategy_request_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str | None,
    strategy_request: Mapping[str, object],
) -> dict:
    """Validate and run one LLM-free Candidate Lab request.

    The HTTP adapter constrains this envelope, while this core boundary keeps
    direct callers fail-closed. Platform-owned bindings are still selected by
    the same preparation path used by natural-language requests.
    """

    if task.task_type != TASK_TYPE_STRATEGY:
        raise DriverError("strategy_request 只能用于 strategy 类型任务。")
    request_kind = strategy_request.get("request_kind")
    workflow = strategy_request.get("workflow")
    if request_kind == "standard_workflow":
        if (
            not isinstance(workflow, str)
            or workflow not in typed_ui_lane._MANUAL_STRATEGY_WORKFLOWS
        ):
            raise DriverError("strategy_request 包含未开放的 Candidate Lab workflow。")
        source_metadata = {
            "intent": "strategy_request",
            "request_source": "manual_ui",
            "workflow": workflow,
        }
    elif request_kind == "strategy_lifecycle":
        operation = strategy_request.get("operation")
        strategy_type = strategy_request.get("strategy_type")
        if operation != "adopt" or not isinstance(strategy_type, str):
            raise DriverError("Candidate Lab 生命周期入口只开放本地采纳复核。")
        source_metadata = {
            "intent": "strategy_request",
            "request_source": "manual_ui",
            "operation": operation,
            "strategy_type": strategy_type,
        }
    else:
        raise DriverError("strategy_request.request_kind 无效。")

    conversation = repo.list_agent_messages(task.id)
    if shared_lane._active_plan(runtime.plan_repo, task.id) is not None:
        raise DriverError(
            "当前策略任务已有进行中的计划，不能启动新的 Candidate Lab 请求。"
        )
    if shared_lane.latest_open_gate(conversation) is not None:
        raise DriverError(
            "当前策略任务有待处理确认门，不能启动新的 Candidate Lab 请求。"
        )

    pending = _latest_strategy_request_pending(conversation)
    if pending is not None:
        _invalidate_pending_strategy_request(runtime, task, pending)

    preview = None
    preview_error = None
    try:
        preview = (
            strategy_sample_lane._strategy_sample_design_dataset_preview(runtime, task)
            if request_kind == "standard_workflow"
            and workflow in {"strategy_sample_design", "strategy_sample_design_v2"}
            else (
                strategy_sample_lane._strategy_impact_cube_dataset_preview(
                    runtime, task
                )
                if request_kind == "standard_workflow"
                and workflow == "strategy_impact_cube"
                else strategy_evidence_lane._strategy_dataset_preview(runtime, task)
            )
        )
    except StrategySetupError as exc:
        preview_error = str(exc)

    compilation = validate_strategy_request(
        strategy_request,
        allowed_columns=strategy_evidence_lane._strategy_request_allowed_columns(
            preview
        ),
        target_col=None if preview is None else preview.target_col,
    )
    if compilation.draft is None:
        repo.add_agent_message(
            task.id,
            role="user",
            stage="chat",
            content=str(user_text or "").strip(),
            metadata=source_metadata,
        )
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=(
                compilation.clarification_code or "strategy_request_needs_clarification"
            ),
            message=compilation.clarification or "请修正 Candidate Lab 策略请求。",
            fields=compilation.clarification_fields,
        )
    draft = compilation.draft
    if request_kind == "standard_workflow":
        if (
            not isinstance(draft, StandardWorkflowRequestDraft)
            or draft.workflow != workflow
        ):
            raise DriverError("Candidate Lab 请求未编译为预期的标准 Workflow。")
    elif (
        not isinstance(draft, StrategyRequestDraft)
        or draft.operation != "adopt"
        or draft.strategy_type != strategy_request.get("strategy_type")
    ):
        raise DriverError("Candidate Lab 请求未编译为预期的本地采纳复核。")

    if isinstance(draft, StandardWorkflowRequestDraft):
        draft_inputs = draft.to_dict()["workflow_inputs"]
        if draft.workflow == "strategy_project_context":
            source_metadata["structured_request_sha256"] = (
                strategy_project_context_structured_request_sha256(
                    as_of=draft_inputs["as_of"],
                    scope=draft_inputs.get("scope"),
                    business_context=draft_inputs["business_context"],
                    explicit_unavailable=draft_inputs["explicit_unavailable"],
                    external_report_filenames=draft_inputs["external_report_filenames"],
                )
            )
    source_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=str(user_text or "").strip(),
        metadata=source_metadata,
    )

    if isinstance(draft, StandardWorkflowRequestDraft) and draft.workflow in {
        "strategy_sample_design",
        "strategy_sample_design_v2",
    }:
        try:
            strategy_sample_lane._confirm_manual_sample_design_time_semantics(
                runtime,
                task,
                draft=draft,
                preview=preview,
            )
            preview = strategy_sample_lane._strategy_sample_design_dataset_preview(
                runtime, task
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_sample_design_time_semantics_invalid",
                message=str(exc),
                fields=("field_bindings.time_field",),
            )

    preflight = _strategy_request_preflight(runtime, task, draft)
    if preflight is not None:
        code, message = preflight
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=code,
            message=message,
        )
    if (
        strategy_evidence_lane._strategy_request_requires_dataset(draft)
        and preview is None
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_required",
            message=preview_error or "当前策略操作需要一个任务内样本。",
        )
    if strategy_evidence_lane._strategy_request_requires_target(draft) and (
        preview is None or not preview.target_col
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_target_context_required",
            message="当前策略操作需要明确的二元目标列，请先在任务中指定 target_col。",
        )

    return _prepare_and_run_validated_strategy_request(
        runtime,
        repo,
        task,
        draft,
        preview=preview,
        auto_start=True,
        source_message=source_message,
    )


def _unconfirmed_strategy_operation(repo, task):
    return responses_lane._strategy_request_clarification_response(
        repo, task, code="strategy_operation_not_confirmed",
        message="独立复核未确认同一策略操作及类型，请明确需要执行的操作。",
    )


def _review_strategy_operation(runtime, repo, task, text):
    from marvis.intent_routing import review_compiled_intent
    from marvis.llm_outbound import application_schema
    from marvis.llm_outbound_intent import strategy_operation_prompt
    from marvis.llm_prompts import STRATEGY_OPERATION_REVIEW_SYS
    from marvis.strategy_workflow_ids import strategy_operation_candidates

    try:
        before = semantic_lane._semantic_intent_state_snapshot(runtime, repo, task)
        operation = review_compiled_intent(
            runtime.llm_client, prompt_spec=STRATEGY_OPERATION_REVIEW_SYS,
            caller="strategy_operation_reviewer", user_prompt=strategy_operation_prompt(text),
            schema=application_schema("strategy_operation_intent"), instruction=text,
            allowed=strategy_operation_candidates(),
        )
        if before == semantic_lane._semantic_intent_state_snapshot(runtime, repo, task):
            return operation
    except Exception as exc:  # noqa: BLE001 - any failure stays an unconfirmed operation
        logger.warning("strategy operation review failed code=strategy_operation_review_failed type=%s",
                       type(exc).__name__)
    return "none"


def _maybe_handle_strategy_request_turn(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str | None,
    force_intent: bool = False,
) -> dict | None:
    """Compile a natural-language strategy request and route it safely.

    A strict compiler result plus preflight authorizes reversible execution. The
    plan overview is auto-resumed in the same request and platform AUTO safety
    still stops at real human-responsibility gates (adoption/disposition). Legacy
    persisted request confirmations remain readable for compatibility only.
    """

    from marvis.agent.asset_stability_request import handle_asset_stability_command
    asset_response = handle_asset_stability_command(runtime, repo, task, user_text)
    if asset_response is not None:
        return asset_response
    if task.task_type != TASK_TYPE_STRATEGY or (runtime.llm_client is None and not business_context_intent(user_text)):
        return None
    text = str(user_text or "").strip()
    if not text:
        return None

    conversation = repo.list_agent_messages(task.id)
    if latest_unresolved_workflow_failure(
        conversation,
        workflow=task.task_type,
    ) is not None and is_explicit_workflow_retry(text):
        # The recovery branch deliberately returns None for an explicit retry;
        # do not reinterpret that command as a brand-new strategy request.
        return None
    pending = _latest_strategy_request_pending(conversation)
    if pending is not None and is_confirm(text):
        repo.add_agent_message(
            task.id,
            role="user",
            stage="chat",
            content=text,
            metadata={"intent": "strategy_request_confirmation"},
        )
        if (
            shared_lane._active_plan(runtime.plan_repo, task.id) is not None
            or shared_lane.latest_open_gate(conversation) is not None
        ):
            _invalidate_pending_strategy_request(runtime, task, pending)
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_request_stale_confirmation",
                message="任务状态已变化，旧策略草案已失效；请完成当前计划后重新发起。",
            )
        return _run_confirmed_strategy_request(runtime, repo, task, pending)
    if (
        pending is not None
        and strategy_contracts_lane._STRATEGY_REQUEST_CANCEL_RE.fullmatch(text.rstrip("。.!！").strip())
    ):
        repo.add_agent_message(
            task.id,
            role="user",
            stage="chat",
            content=text,
            metadata={"intent": "strategy_request_cancel"},
        )
        try:
            PendingStrategyRequestRepository(runtime.settings.db_path).cancel(
                task_id=task.id,
                request_id=str(pending.get("request_id") or ""),
                expected_payload_sha256=str(pending.get("payload_sha256") or ""),
            )
        except (
            PendingStrategyRequestConflictError,
            PendingStrategyRequestNotFoundError,
            ValueError,
        ):
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_request_stale_cancellation",
                message="上一份策略草案已被处理或失效，请重新发起需要执行的操作。",
            )
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content="已取消上一份策略执行草案，没有创建计划或执行工具。",
            metadata={"intent": "strategy_request_cancelled"},
        )
        return responses_lane.join_turn_response(repo, task.id)
    if pending is not None:
        # Any non-confirm/non-cancel reply replaces the confirmation context.
        # Make the opaque row terminal as well as hiding the old message ref so
        # abandoned drafts cannot accumulate as apparently actionable state.
        _invalidate_pending_strategy_request(runtime, task, pending)

    nan_confirmation = strategy_sample_lane._latest_strategy_nan_label_confirmation(
        conversation
    )
    if nan_confirmation is not None:
        if strategy_contracts_lane._STRATEGY_DROP_NAN_CANCEL_RE.fullmatch(text.rstrip("。.!！").strip()):
            repo.add_agent_message(
                task.id,
                role="user",
                stage="chat",
                content=text,
                metadata={"intent": "strategy_drop_nan_labels_cancel"},
            )
            repo.add_agent_message(
                task.id,
                role="assistant",
                stage="chat",
                content="已取消本次策略执行；未应用任何空标签排除口径，也没有创建计划。",
                metadata={
                    "intent": "strategy_drop_nan_labels_cancelled",
                    "kind": "clarification",
                    "code": "strategy_drop_nan_labels_cancelled",
                },
            )
            return responses_lane.join_turn_response(repo, task.id)
        if text.rstrip("。.!！").strip() == strategy_sample_lane._nan_label_command(nan_confirmation):
            repo.add_agent_message(
                task.id,
                role="user",
                stage="chat",
                content=text,
                metadata={"intent": "strategy_drop_nan_labels_confirm"},
            )
            return _resume_strategy_after_nan_label_confirmation(
                runtime,
                repo,
                task,
                nan_confirmation,
            )
        if is_confirm(text) or not _is_strategy_request_intent(text):
            repo.add_agent_message(
                task.id,
                role="user",
                stage="chat",
                content=text,
                metadata={"intent": "strategy_drop_nan_labels_ambiguous"},
            )
            return strategy_sample_lane._repeat_strategy_nan_label_clarification(
                repo,
                task,
                nan_confirmation,
            )

    # An explicit project-context command is a new workflow request, even when
    # it also happens to answer one pending field.  Only bare follow-up answers
    # use the shortcut below; otherwise a refresh could be mistaken for an
    # answer and silently skip the newly supplied as-of/scope controls.
    project_context_answer = (
        None
        if (
            force_intent
            or utterance_targets_strategy_project_context(text)
            or _is_strategy_request_intent(text)
        )
        else _maybe_handle_project_context_missing_answer(
            runtime,
            repo,
            task,
            text=text,
            conversation=conversation,
        )
    )
    if project_context_answer is not None:
        return project_context_answer

    if not force_intent and not _is_strategy_request_intent(text):
        return None
    if shared_lane._active_plan(runtime.plan_repo, task.id) is not None:
        return None
    if shared_lane.latest_open_gate(conversation) is not None:
        return None

    if strategy_contracts_lane._STRATEGY_REQUEST_NON_EXECUTION_RE.search(
        text
    ) and not strategy_contracts_lane._STRATEGY_POOL_COMPILE_REQUEST_RE.search(text) and not business_context_intent(text):
        repo.add_agent_message(
            task.id,
            role="user",
            stage="chat",
            content=text,
            metadata={"intent": "strategy_preview_only"},
        )
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content=(
                "已按仅预览/讨论处理：本轮不会编译执行草案、创建计划或调用策略工具。"
                "需要实际执行时，请另发一条明确的执行请求。"
            ),
            metadata={
                "intent": "strategy_preview_only",
                "kind": "clarification",
                "code": "strategy_execution_not_authorized",
            },
        )
        return {
            "task_id": task.id,
            "status": "preview_only",
            "code": "strategy_execution_not_authorized",
            "messages": repo.list_agent_messages(task.id),
        }

    source_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=text,
        metadata={
            "intent": "strategy_request",
            "request_source": "agent_nl",
        },
    )
    preview = None
    preview_error = None
    is_project_context_request = utterance_targets_strategy_project_context(text)
    is_sample_design_request = utterance_targets_strategy_sample_design(text)
    is_report_bundle_v2_request = utterance_targets_strategy_report_bundle_v2(text)
    is_candidate_stability_request = utterance_targets_candidate_monthly_stability(text)
    is_pool_validation_request = (
        strategy_contracts_lane._STRATEGY_POOL_VALIDATION_REQUEST_RE.search(text)
        is not None
    )
    is_scorecard_request = utterance_targets_scorecard_band_build(
        text
    ) or utterance_targets_scorecard_cutoff_selection(text)
    is_impact_cube_request = utterance_targets_strategy_impact_cube(text)
    is_pool_stability_request = utterance_targets_strategy_pool_stability(text)
    is_model_evidence_v2_request = (
        strategy_contracts_lane._STRATEGY_MODEL_EVIDENCE_V2_REQUEST_RE.search(text)
        is not None
    )
    try:
        preview = (
            None
            if (
                is_project_context_request
                or is_model_evidence_v2_request
                or is_report_bundle_v2_request
                or is_candidate_stability_request
                or is_pool_validation_request
                or is_pool_stability_request
                or is_scorecard_request
            )
            else (
                strategy_sample_lane._strategy_impact_cube_dataset_preview(
                    runtime, task
                )
                if is_impact_cube_request
                else (
                    strategy_sample_lane._strategy_pool_impact_dataset_preview(
                        runtime, task
                    )
                    if strategy_contracts_lane._STRATEGY_POOL_IMPACT_REQUEST_RE.search(
                        text
                    )
                    else (
                        strategy_sample_lane._strategy_sample_design_dataset_preview(
                            runtime, task
                        )
                        if is_sample_design_request
                        else strategy_evidence_lane._strategy_dataset_preview(
                            runtime, task
                        )
                    )
                )
            )
        )
    except StrategySetupError as exc:
        preview_error = str(exc)

    if is_sample_design_request and preview is None:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=(
                "strategy_sample_design_target_invalid"
                if preview_error and "必须是数值 0/1 或真实空值" in preview_error
                else "strategy_sample_design_workspace_required"
            ),
            message=preview_error or "样本设计要求先确认活动 DataWorkspace。",
        )

    if business_context_intent(text):
        compilation = compile_business_context(text)
    elif diagnostic_intent(text):
        # Runtime-only intake provenance is never supplied by a model or user.
        # Carry the pre-parse identity through the existing source-message path
        # so "当前数据" cannot be rebound to a new workspace during preparation.
        source_message = {**source_message, "diagnostic_workspace_sha256":
                          diagnostic_workspace_digest(runtime.settings.db_path, task.id)}
        compilation = compile_chinese_diagnostic(runtime, task, text)
    else:
        compilation = None
    if compilation is None:
        compilation = compile_strategy_request(
            text,
            allowed_columns=strategy_evidence_lane._strategy_request_allowed_columns(
                preview
            ),
            target_col=None if preview is None else preview.target_col,
            field_aliases=() if preview is None else getattr(preview, "field_aliases", ()),
            field_directions=None if preview is None else getattr(preview, "field_directions", None),
            llm=runtime.llm_client,
        )
    # In Agent mode every strategy operation needs the independent review, also
    # when a pending contract made dispatch skip the two-pass top-level router
    # and this request arrived through the lexical entry.
    review_operation = runtime.require_semantic_text_authorization
    if compilation.draft is None:
        if compilation.clarification_code != "strategy_operation_ambiguous" and is_strategy_development_request(text):
            # A development request needs only business slots; read them from
            # the user's own words and the task contract instead of looping on
            # a compiler clarification the user cannot answer precisely.
            slots = merge_development_slots(_task_contract_development_slots(task), parse_development_slots(text))
            strategy_type = slots.get("strategy_type")
            proposed = f"develop/{strategy_type}" if strategy_type else "develop"
            if review_operation and _review_strategy_operation(runtime, repo, task, text) != proposed:
                return _unconfirmed_strategy_operation(repo, task)
            return _continue_strategy_development(
                runtime,
                repo,
                task,
                request_text=text,
                slots=slots,
                compiled=None,
                source_message=source_message,
                preview=preview,
                preview_error=preview_error,
            )
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=(
                compilation.clarification_code or "strategy_request_needs_clarification"
            ),
            message=compilation.clarification or "请补充策略操作、策略类型和业务口径。",
            fields=compilation.clarification_fields,
        )
    draft = compilation.draft
    if review_operation:
        proposed = (draft.workflow if isinstance(draft, StandardWorkflowRequestDraft)
                    else f"{draft.operation}/{draft.strategy_type}")
        if _review_strategy_operation(runtime, repo, task, text) != proposed:
            return _unconfirmed_strategy_operation(repo, task)
    if isinstance(draft, StandardWorkflowRequestDraft) and draft.workflow in {
        "strategy_sample_design",
        "strategy_sample_design_v2",
    }:
        # Natural-language and Candidate Lab requests share the same validated
        # draft contract.  Once the exact time_field has passed grounding and
        # column validation, persist its date role before preflight so the
        # deterministic materializer sees the same confirmed semantics in both
        # entry paths.
        try:
            strategy_sample_lane._confirm_manual_sample_design_time_semantics(
                runtime,
                task,
                draft=draft,
                preview=preview,
            )
            preview = strategy_sample_lane._strategy_sample_design_dataset_preview(
                runtime, task
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_sample_design_time_semantics_invalid",
                message=str(exc),
                fields=("field_bindings.time_field",),
            )
    preflight = _strategy_request_preflight(runtime, task, draft)
    if (
        preflight is not None
        and preflight[0] in _STRATEGY_DEVELOPMENT_GAP_CODES
        and _is_approval_development_draft(draft)
    ):
        return _continue_strategy_development(
            runtime,
            repo,
            task,
            request_text=text,
            slots=merge_development_slots(
                _task_contract_development_slots(task),
                _draft_development_slots(draft),
                parse_development_slots(text),
            ),
            compiled=draft,
            source_message=source_message,
            preview=preview,
            preview_error=preview_error,
        )
    return _run_preflighted_strategy_draft(
        runtime,
        repo,
        task,
        draft,
        preflight=preflight,
        preview=preview,
        preview_error=preview_error,
        source_message=source_message,
        request_text=text,
    )


def _run_preflighted_strategy_draft(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    draft: CompiledStrategyRequestDraft,
    *,
    preflight: tuple[str, str] | None,
    preview,
    preview_error: str | None,
    source_message: Mapping | None,
    request_text: str = "",
    drop_nan_labels: bool = False,
) -> dict:
    if preflight is not None:
        code, message = preflight
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=code,
            message=message,
        )
    requires_dataset = strategy_evidence_lane._strategy_request_requires_dataset(draft)
    if requires_dataset and preview is None:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_required",
            message=preview_error or "当前策略操作需要一个任务内样本。",
        )
    if strategy_evidence_lane._strategy_request_requires_target(draft) and (
        preview is None or not preview.target_col
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_target_context_required",
            message="当前策略操作需要明确的二元目标列，请先在任务中指定 target_col。",
        )
    if _is_approval_development_draft(draft) and _development_sample_design_missing(
        runtime, task
    ):
        return _propose_development_sample_design(
            runtime, repo, task, draft=draft, request_text=request_text
        )

    return _prepare_and_run_validated_strategy_request(
        runtime,
        repo,
        task,
        draft,
        preview=preview,
        auto_start=True,
        drop_nan_labels=drop_nan_labels,
        source_message=source_message,
        request_text=request_text,
    )


# Approval/reject development needs four business facts.  When the compiler
# cannot settle them, the Agent asks for the missing ones in business Chinese,
# keeps the answers in this metadata key, and resumes the same authorized
# request when the user answers (dispatch routes the answer back here).
_STRATEGY_DEVELOPMENT_CLARIFICATION_KEY = "strategy_development_clarification"
_STRATEGY_DEVELOPMENT_GAP_CODES = frozenset(
    {
        "strategy_objective_required",
        "strategy_constraint_required",
        "strategy_profit_contract_required",
    }
)
_DEVELOPMENT_SLOT_QUESTIONS = {
    "strategy_type": (
        "这套策略是审批（准入）策略，还是拒绝策略？审批策略决定哪些申请可以通过；"
        "拒绝策略是在现有流程上增加拒绝规则，把高风险客户挡在外面。",
        (quick_reply("审批（准入）策略", "审批策略"), quick_reply("拒绝策略")),
    ),
    "objective": (
        "在约束范围内，你希望优先尽量提高通过率，还是尽量提高收益？",
        (quick_reply("尽量提高通过率"), quick_reply("尽量提高收益")),
    ),
    "constraint": (
        "还需要一条经营约束：通过客群的坏账率上限，或通过率下限（至少一个），"
        "例如“坏账不超过 5%”或“通过率不低于 60%”。这个数平台不会替你填。",
        (),
    ),
    "baseline": (
        "要和哪一套现有策略对比？当前任务里如果还没有已保存的策略，就从零开发。",
        (quick_reply("没有基线，从零开发"),),
    ),
    "profit": (
        "以收益为目标还需要收益口径：EAD 和 PD 所在的列，以及年利率、资金成本、"
        "损失率（LGD）、单笔运营成本和期限。可以在创建任务的策略口径里补齐，"
        "或改为在约束内尽量提高通过率。",
        (quick_reply("改为尽量提高通过率", "尽量提高通过率"),),
    ),
    "start": (
        "准备好了就点「开始策略开发」。",
        (quick_reply("开始策略开发"),),
    ),
}
_DEVELOPMENT_SLOT_EXPLANATION = (
    "审批（准入）策略：在通过率、坏账率约束下决定哪些申请通过；拒绝策略：在现有流程上"
    "增加拒绝规则，把高风险客户挡掉。目标上，“尽量提高通过率”是在坏账上限内让更多人"
    "通过；“尽量提高收益”还需要 EAD、PD、利率和成本等收益口径。"
)


def _is_approval_development_draft(draft: CompiledStrategyRequestDraft) -> bool:
    return (
        isinstance(draft, StrategyRequestDraft)
        and draft.operation == "develop"
        and draft.strategy_type in {"approval", "reject"}
        and draft.strategy_spec is None
        and draft.candidate_design is None
    )


def _draft_development_slots(draft: StrategyRequestDraft) -> dict[str, object]:
    slots: dict[str, object] = {"strategy_type": draft.strategy_type}
    for name in ("objective", "max_bad_rate", "min_approval_rate"):
        value = getattr(draft, name)
        if value is not None:
            slots[name] = value
    if draft.baseline_strategy_id:
        slots["baseline_strategy_id"] = draft.baseline_strategy_id
    return slots


def _task_contract_development_slots(task: TaskRecord) -> dict[str, object]:
    """Slots the user already fixed in the task's governed strategy contract.

    ``strategy_type`` defaults to approval in the stored dataclass, so it is
    only trusted together with an explicitly chosen objective (the create
    dialog's full-development form).
    """

    contract = getattr(task, "strategy_input", None)
    if contract is None:
        return {}
    slots: dict[str, object] = {}
    objective = str(getattr(contract, "objective", "") or "")
    if objective in {"max_approval", "max_profit"}:
        slots["objective"] = objective
        strategy_type = str(getattr(contract, "strategy_type", "") or "")
        if strategy_type in {"approval", "reject"}:
            slots["strategy_type"] = strategy_type
    for name in ("max_bad_rate", "min_approval_rate"):
        value = getattr(contract, name, None)
        if value is not None:
            slots[name] = float(value)
    return slots


def _latest_strategy_development_clarification(
    conversation: Sequence[Mapping],
) -> dict | None:
    """The pending question, only while it is the Agent's latest message."""

    for message in reversed(conversation):
        if message.get("role") != "assistant":
            continue
        state = (message.get("metadata") or {}).get(
            _STRATEGY_DEVELOPMENT_CLARIFICATION_KEY
        )
        return dict(state) if isinstance(state, dict) else None
    return None


def _continue_strategy_development(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    request_text: str,
    slots: Mapping[str, object],
    compiled: StrategyRequestDraft | None,
    source_message: Mapping | None,
    preview=None,
    preview_error: str | None = None,
    preview_loaded: bool = True,
    drop_nan_labels: bool = False,
) -> dict:
    """Start development when every business slot is known, else ask for the rest."""

    slots = dict(slots)
    profit = None
    if compiled is not None and compiled.profit is not None:
        profit = dict(compiled.profit)
    elif getattr(getattr(task, "strategy_input", None), "profit", None) is not None:
        profit = task.strategy_input.profit.to_dict()
    missing = missing_development_slots(slots)
    if slots.get("objective") == "max_profit" and profit is None:
        missing.append("profit")
    if missing:
        return _ask_strategy_development_slots(
            repo, task, request_text=request_text, slots=slots, missing=missing
        )
    draft = StrategyRequestDraft(
        operation="develop",
        strategy_type=str(slots["strategy_type"]),
        objective=str(slots["objective"]),
        max_bad_rate=slots.get("max_bad_rate"),
        min_approval_rate=slots.get("min_approval_rate"),
        baseline_strategy_id=(
            None
            if slots.get("baseline") == "none"
            else (str(slots.get("baseline_strategy_id") or "") or None)
        ),
        profit=profit if slots["objective"] == "max_profit" else None,
    )
    if not preview_loaded:
        try:
            preview = strategy_evidence_lane._strategy_dataset_preview(runtime, task)
        except StrategySetupError as exc:
            preview_error = str(exc)
    return _run_preflighted_strategy_draft(
        runtime,
        repo,
        task,
        draft,
        preflight=_strategy_request_preflight(runtime, task, draft),
        preview=preview,
        preview_error=preview_error,
        source_message=source_message,
        request_text=request_text,
        drop_nan_labels=drop_nan_labels,
    )


def _ask_strategy_development_slots(
    repo: TaskRepository,
    task: TaskRecord,
    *,
    request_text: str,
    slots: Mapping[str, object],
    missing: Sequence[str],
    preface: str | None = None,
) -> dict:
    known = development_slot_summary(slots)
    question, replies = _DEVELOPMENT_SLOT_QUESTIONS[missing[0]]
    later = [
        {
            "strategy_type": "策略类型",
            "objective": "优化目标",
            "constraint": "坏账率上限或通过率下限",
            "baseline": "是否有基线策略",
            "profit": "收益口径",
            "start": "是否开始",
        }[item]
        for item in missing[1:]
    ]
    parts = [preface] if preface else []
    if known:
        parts.append("已记下：" + "；".join(known) + "。")
    parts.append(question)
    if later:
        parts.append("之后还需要确认：" + "、".join(later) + "。")
    parts.append("还没有创建计划或执行工具。")
    state = {
        "slots": {key: value for key, value in slots.items() if value is not None},
        "missing": list(missing),
        "request_text": str(request_text or "")[:2000],
    }
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content="".join(parts),
        metadata=with_quick_replies(
            {
                "intent": "strategy_request",
                "kind": "clarification",
                "code": "strategy_development_inputs_required",
                "fields": list(missing),
                _STRATEGY_DEVELOPMENT_CLARIFICATION_KEY: state,
            },
            *replies,
        ),
    )
    return {
        "task_id": task.id,
        "status": "clarification_required",
        "code": "strategy_development_inputs_required",
        "fields": list(missing),
        "messages": repo.list_agent_messages(task.id),
    }


def _maybe_handle_strategy_development_answer(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    text: str,
    conversation: Sequence[Mapping],
) -> dict | None:
    """Route a reply to the Agent's own development question back to it.

    The original request was already authorized to reach the strategy
    compiler; an answer only supplies its business slots.  Questions,
    conditions and hold-backs never start the plan, and a reply that carries
    no slot at all falls through to normal routing.
    """

    if task.task_type != TASK_TYPE_STRATEGY:
        return None
    state = _latest_strategy_development_clarification(conversation)
    if state is None:
        return None
    if (
        shared_lane._active_plan(runtime.plan_repo, task.id) is not None
        or shared_lane.latest_open_gate(list(conversation)) is not None
    ):
        return None
    raw = str(text or "").strip()
    if raw and "sample_design" in (state.get("missing") or []):
        return _answer_development_sample_design(
            runtime, repo, task, raw=raw, state=state
        )
    if not raw or utterance_targets_other_strategy_operation(raw):
        # A different strategy operation is a new request for normal routing.
        return None
    prior = merge_development_slots(state.get("slots") or {})
    missing = [str(item) for item in state.get("missing") or []] or (
        missing_development_slots(prior) or ["strategy_type"]
    )
    request_text = str(state.get("request_text") or "")
    if utterance_cancels(raw):
        return _cancel_strategy_development(repo, task, raw)
    answer = parse_development_slots(raw)
    starts = utterance_starts(raw)
    if not answer and not starts and not utterance_is_question(raw):
        return None
    source_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=raw,
        metadata={"intent": "strategy_request", "request_source": "agent_nl"},
    )
    if utterance_is_question(raw):
        return _ask_strategy_development_slots(
            repo,
            task,
            request_text=request_text,
            slots=prior,
            missing=missing,
            preface=_DEVELOPMENT_SLOT_EXPLANATION,
        )
    slots = merge_development_slots(prior, answer)
    if utterance_is_conditional(raw) or utterance_withholds(raw):
        return _ask_strategy_development_slots(
            repo,
            task,
            request_text=request_text,
            slots=slots,
            missing=missing_development_slots(slots) or ["start"],
            preface="好的，先不开始。",
        )
    return _continue_strategy_development(
        runtime,
        repo,
        task,
        request_text=request_text,
        slots=slots,
        compiled=None,
        source_message=source_message,
        preview_loaded=False,
    )


def _cancel_strategy_development(repo: TaskRepository, task: TaskRecord, raw: str) -> dict:
    repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=raw,
        metadata={"intent": "strategy_request_cancel"},
    )
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content="好的，先不开始策略开发，没有创建计划或执行工具。需要时直接告诉我。",
        metadata={"intent": "strategy_request_cancelled"},
    )
    return responses_lane.join_turn_response(repo, task.id)


# Development binds a governed, mature sample design.  When the active sample
# has none, the Agent proposes one read from the sample itself (eval S8
# follow-up) instead of surfacing the raw prerequisite error, keeps the already
# authorized development request in the same metadata key, and asks only for
# the facts data cannot show.  A complete answer fixes the design through the
# normal sample-design path and then resumes the development.
_SAMPLE_DESIGN_PROPOSAL_CODE = "strategy_development_sample_design_required"
_SAMPLE_DESIGN_EXPLANATION = (
    "表现期：从申请开始观察多久来判定好坏，例如申请后 90 天内出现逾期 30 天以上算坏。"
    "标签统计到哪一天：这份数据里的好坏标签是截至哪一天统计的。"
    "标签已成熟：每笔样本从申请到这一天都已经满一个表现期；没满的样本标签还会变，"
    "只能做探索分析。"
)
_SAMPLE_DESIGN_REPLY_HINT = (
    "直接回复，例如：标签已成熟，表现期 90 天，标签统计到 2026-06-30"
    "（换成你们的实际口径）。"
)


def _development_sample_design_missing(
    runtime: contracts_lane.DriverTurnRuntime, task: TaskRecord
) -> bool:
    """True only when no sample design exists for either missing-label policy.

    Any other sample-design problem (an unusable newer design, a policy
    mismatch, an unreadable registry) keeps its own existing error path.
    """

    try:
        context = strategy_evidence_lane._strategy_dataset_context(
            runtime, task, require_target=True
        )
    except StrategySetupError:
        return False
    for drop_nan_labels in (False, True):
        try:
            strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=drop_nan_labels,
                allow_native_risk_development=True,
            )
        except strategy_contracts_lane._StrategySampleDesignRequiredError:
            continue
        except StrategySetupError:
            return False
        return False
    return True


def _read_development_sample_design(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    *,
    request_text: str,
) -> dict:
    """Profile the confirmed active sample into a sample-design proposal."""

    strategy_sample_lane._strategy_sample_design_dataset_preview(runtime, task)
    context = strategy_sample_lane._strategy_sample_design_dataset_context(
        runtime, task
    )
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    try:
        dataset = registry.get(context.dataset_id)
        roles = dict(
            DataWorkspaceRepository(runtime.settings.db_path)
            .get_or_default(task.id)
            .semantic_mapping.field_roles
        )
        columns = sample_design_profile_columns(
            {column.name: column.dtype for column in dataset.columns},
            target_col=context.target_col,
            field_roles=roles,
        )
        frame = backend.read_frame(
            registry.resolve_path(context.dataset_id), columns=columns
        )
    except (DataWorkspaceDataError, KeyError, OSError, TypeError, ValueError) as exc:
        raise StrategySetupError(
            "无法读取当前活动样本来整理样本口径，请先确认数据工作区里的样本后重试。"
        ) from exc
    proposal = propose_sample_design(
        frame,
        target_col=context.target_col,
        columns=context.columns,
        field_roles=roles,
        request_text=request_text,
    )
    proposal["dataset_id"] = context.dataset_id
    proposal["dataset_content_hash"] = context.dataset_content_hash
    return proposal


def _propose_development_sample_design(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    draft: StrategyRequestDraft,
    request_text: str,
) -> dict:
    # Same contract persistence the development path performs before it binds
    # the sample, so a later "开始策略开发" never re-asks a stated constraint.
    task = repo.update_strategy_input(
        task.id, strategy_evidence_lane._strategy_contract_from_draft(draft)
    )
    try:
        proposal = _read_development_sample_design(
            runtime, task, request_text=request_text
        )
    except StrategySetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_sample_design_workspace_required",
            message=str(exc),
        )
    state = {
        "slots": {
            key: value
            for key, value in _draft_development_slots(draft).items()
            if value is not None
        },
        "missing": ["sample_design"],
        "request_text": str(request_text or "")[:2000],
        "sample_design": proposal,
        "answer": {},
    }
    return _ask_development_sample_design(repo, task, state=state)


def _ask_development_sample_design(
    repo: TaskRepository,
    task: TaskRecord,
    *,
    state: Mapping[str, object],
    preface: str | None = None,
) -> dict:
    proposal = state["sample_design"]
    answer = dict(state.get("answer") or {})
    assert isinstance(proposal, Mapping)
    blockers = sample_design_blockers(proposal)
    lines = sample_design_proposal_lines(proposal)
    parts = [preface] if preface else []
    parts.append(
        "开始策略开发前要先把样本口径定下来：平台用它划分开发、验证和时间外样本，"
        "并核对标签能不能用于正式开发。我从当前样本读到：\n"
        + "\n".join(f"{index}. {line}" for index, line in enumerate(lines, 1))
    )
    replies: tuple[dict[str, str], ...] = ()
    hint = None
    if blockers:
        parts.append(
            "\n这份样本现在还不能固化为正式开发样本：" + "；".join(blockers) + "。"
            "换一份补齐这些信息的样本后点「开始策略开发」，我会重新读取。"
        )
        replies = (quick_reply("开始策略开发"),)
    else:
        missing = missing_sample_design_answer(proposal, answer)
        if missing:
            parts.append(
                "\n数据里看不出来、需要你告诉我的：" + "；".join(missing) + "。"
                "你回复这几项，就视为确认以上口径；哪一项读得不对，请直接按完整口径描述"
                "样本设计。标签没成熟时只能做探索分析，不能用于正式策略开发。"
            )
            hint = _SAMPLE_DESIGN_REPLY_HINT
        else:
            parts.append(
                "\n样本口径已经齐了，点「开始策略开发」就按以上口径固化样本并开始开发。"
            )
            replies = (quick_reply("开始策略开发"),)
    noted = list(development_slot_summary(state.get("slots") or {}))
    if answer.get("performance_window_days") is not None:
        noted.append(f"表现期 {answer['performance_window_days']} 天")
    if answer.get("cutoff_date") is not None:
        noted.append(f"标签统计到 {answer['cutoff_date']}")
    if answer.get("maturity") == "confirmed_matured":
        noted.append("标签已成熟")
    if answer.get("drop_nan_labels") is not None:
        noted.append(
            "空标签只从风险分母排除" if answer["drop_nan_labels"] else "保留空标签"
        )
    if noted:
        parts.append(
            "\n已记下：" + "；".join(noted) + "。样本口径确认后直接按这些条件开始策略开发，"
            "不用再说一遍。"
        )
    parts.append("还没有创建计划或执行工具。")
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content="".join(parts),
        metadata=with_quick_replies(
            {
                "intent": "strategy_request",
                "kind": "clarification",
                "code": _SAMPLE_DESIGN_PROPOSAL_CODE,
                "fields": ["sample_design"],
                _STRATEGY_DEVELOPMENT_CLARIFICATION_KEY: dict(state),
            },
            *replies,
            hint=hint,
        ),
    )
    return {
        "task_id": task.id,
        "status": "clarification_required",
        "code": _SAMPLE_DESIGN_PROPOSAL_CODE,
        "fields": ["sample_design"],
        "messages": repo.list_agent_messages(task.id),
    }


def _answer_development_sample_design(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    raw: str,
    state: Mapping[str, object],
) -> dict | None:
    """Fix the proposed sample design from a reply, then resume development.

    Questions, conditions, hold-backs and unmatured labels never start a plan.
    A reply that states no sample-design fact falls through to normal routing,
    so a fully typed sample design or another request keeps its own path.
    """

    if utterance_cancels(raw):
        return _cancel_strategy_development(repo, task, raw)
    proposal = state.get("sample_design")
    if not isinstance(proposal, Mapping):
        return None
    answer = parse_sample_design_answer(raw)
    starts = utterance_starts(raw) or is_confirm(raw)
    question = utterance_is_question(raw)
    if not answer and not starts and not question:
        return None
    source_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=raw,
        metadata={"intent": "strategy_request", "request_source": "agent_nl"},
    )
    slots = merge_development_slots(state.get("slots") or {})
    request_text = str(state.get("request_text") or "")
    merged = {**dict(state.get("answer") or {}), **answer}
    next_state = {**state, "answer": merged}
    if question:
        return _ask_development_sample_design(
            repo, task, state=next_state, preface=_SAMPLE_DESIGN_EXPLANATION + "\n"
        )
    if starts and not _development_sample_design_missing(runtime, task):
        # The sample design was fixed some other way meanwhile.
        return _continue_strategy_development(
            runtime,
            repo,
            task,
            request_text=request_text,
            slots=slots,
            compiled=None,
            source_message=source_message,
            preview_loaded=False,
        )
    if sample_design_blockers(proposal):
        try:
            fresh = _read_development_sample_design(
                runtime, task, request_text=request_text
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_sample_design_workspace_required",
                message=str(exc),
            )
        return _ask_development_sample_design(
            repo,
            task,
            state={**next_state, "sample_design": fresh},
            preface="我重新读取了当前样本。\n",
        )
    if merged.get("maturity") in {"not_matured", "unknown"}:
        return _ask_development_sample_design(
            repo,
            task,
            state=next_state,
            preface=(
                "标签还没成熟（或还不确定）时，这批样本只能做探索分析，不能用于正式"
                "策略开发，所以先不开始。\n"
            ),
        )
    if utterance_is_conditional(raw) or utterance_withholds(raw):
        return _ask_development_sample_design(
            repo, task, state=next_state, preface="好的，先不开始。\n"
        )
    if missing_sample_design_answer(proposal, merged):
        return _ask_development_sample_design(repo, task, state=next_state)
    gap = sample_design_maturity_gap(proposal, merged)
    if gap is not None:
        return _ask_development_sample_design(
            repo, task, state=next_state, preface=gap + "\n"
        )
    return _run_development_sample_design(
        runtime,
        repo,
        task,
        state=next_state,
        answer=merged,
        source_message=source_message,
    )


def _run_development_sample_design(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    state: Mapping[str, object],
    answer: Mapping[str, object],
    source_message: Mapping | None,
) -> dict:
    proposal = state["sample_design"]
    assert isinstance(proposal, Mapping)
    try:
        preview = strategy_sample_lane._strategy_sample_design_dataset_preview(
            runtime, task
        )
        context = strategy_sample_lane._strategy_sample_design_dataset_context(
            runtime, task
        )
    except StrategySetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_sample_design_workspace_required",
            message=str(exc),
        )
    if (
        context.dataset_id != proposal.get("dataset_id")
        or context.dataset_content_hash != proposal.get("dataset_content_hash")
    ):
        try:
            fresh = _read_development_sample_design(
                runtime, task, request_text=str(state.get("request_text") or "")
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_sample_design_workspace_required",
                message=str(exc),
            )
        return _ask_development_sample_design(
            repo,
            task,
            state={**state, "sample_design": fresh},
            preface="当前样本已经换过，我按新样本重新整理了口径，请再确认一次。\n",
        )
    command, inputs = sample_design_command(proposal, answer)
    compilation = ground_sample_design_command(
        command,
        inputs,
        allowed_columns=strategy_evidence_lane._strategy_request_allowed_columns(
            preview
        ),
        target_col=preview.target_col,
    )
    if compilation.draft is None:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=(
                compilation.clarification_code
                or "strategy_sample_design_v2_controls_not_grounded"
            ),
            message=compilation.clarification or "样本口径没有通过平台校验，本次没有创建计划。",
            fields=compilation.clarification_fields,
        )
    draft = compilation.draft
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content=(
            f"好的，按以上口径固化样本设计（表现期 {answer['performance_window_days']} 天，"
            f"标签统计到 {answer['cutoff_date']}，标签已成熟），完成后直接开始策略开发。"
        ),
        metadata={
            "intent": "strategy_sample_design_confirmed",
            "sample_design_command": command,
        },
    )
    try:
        strategy_sample_lane._confirm_manual_sample_design_time_semantics(
            runtime, task, draft=draft, preview=preview
        )
        preview = strategy_sample_lane._strategy_sample_design_dataset_preview(
            runtime, task
        )
    except StrategySetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_sample_design_time_semantics_invalid",
            message=str(exc),
            fields=("field_bindings.time_field",),
        )
    before = {plan.id for plan in runtime.plan_repo.list_plans_for_task(task.id)}
    response = _run_preflighted_strategy_draft(
        runtime,
        repo,
        task,
        draft,
        preflight=_strategy_request_preflight(runtime, task, draft),
        preview=preview,
        preview_error=None,
        source_message=source_message,
    )
    created = [
        plan
        for plan in runtime.plan_repo.list_plans_for_task(task.id)
        if plan.id not in before
    ]
    if not created or getattr(created[-1].status, "value", created[-1].status) != "done":
        return response
    return _continue_strategy_development(
        runtime,
        repo,
        repo.get_task(task.id),
        request_text=str(state.get("request_text") or ""),
        slots=merge_development_slots(state.get("slots") or {}),
        compiled=None,
        source_message=source_message,
        preview_loaded=False,
        drop_nan_labels=bool(inputs["drop_nan_labels"]),
    )


def _maybe_handle_project_context_missing_answer(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    text: str,
    conversation: Sequence[Mapping],
) -> dict | None:
    """Turn a direct answer to a pending context question into an audited refresh.

    The answer is retained as user evidence.  It is never parsed into a
    deterministic metric here; the Tool labels such values as user-provided
    and unverified, while an explicit unavailable answer remains null.
    """

    if (
        shared_lane._active_plan(runtime.plan_repo, task.id) is not None
        or shared_lane.latest_open_gate(list(conversation)) is not None
    ):
        return None
    try:
        current = StrategyProjectContextRepository(
            runtime.settings.db_path
        ).get_current(task.id)
    except (StrategyProjectContextDataError, KeyError, TypeError, ValueError):
        return None
    if current is None:
        return None
    pending = [
        record
        for record in current["state"]["missing_information_records"]
        if record["status"] == "pending"
    ]
    if not pending:
        return None
    pending_paths = {record["field_path"] for record in pending}
    mentioned = [
        field_path
        for field_path, pattern in strategy_contracts_lane._PROJECT_CONTEXT_ANSWER_PATTERNS.items()
        if field_path in pending_paths and pattern.search(text)
    ]
    unavailable = (
        strategy_contracts_lane._PROJECT_CONTEXT_UNAVAILABLE_ANSWER_RE.search(text)
        is not None
    )
    if not mentioned and unavailable:
        if strategy_contracts_lane._PROJECT_CONTEXT_ALL_PENDING_RE.search(text):
            mentioned = sorted(pending_paths)
        elif len(pending_paths) == 1:
            mentioned = list(pending_paths)
        else:
            repo.add_agent_message(
                task.id,
                role="user",
                stage="chat",
                content=text,
                metadata={"intent": "strategy_project_context_answer_ambiguous"},
            )
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_project_context_answer_field_required",
                message=(
                    "请说明哪些字段暂时没有；可点名通过率、风险率、业务量、"
                    "收益成本、样本成熟度或历史策略，也可以明确说“以上全部暂时没有”。"
                ),
                fields=tuple(sorted(pending_paths)),
            )
    if not mentioned:
        return None

    source_message = repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=text,
        metadata={
            "intent": "strategy_project_context_answer",
            "field_paths": list(mentioned),
            "answer_status": "unavailable" if unavailable else "provided",
        },
    )
    workflow_inputs = {
        "as_of": current["state"]["as_of"],
        "business_context": (
            {} if unavailable else {field_path: text for field_path in mentioned}
        ),
        "explicit_unavailable": list(mentioned) if unavailable else [],
        "external_report_filenames": [],
    }
    draft = StandardWorkflowRequestDraft(
        workflow="strategy_project_context",
        workflow_inputs=workflow_inputs,
    )
    return _prepare_and_run_validated_strategy_request(
        runtime,
        repo,
        task,
        draft,
        preview=None,
        auto_start=True,
        source_message=source_message,
    )


def _prepare_and_run_validated_strategy_request(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    draft: CompiledStrategyRequestDraft,
    *,
    preview,
    auto_start: bool,
    drop_nan_labels: bool = False,
    expected_pool_binding: Mapping | None = None,
    source_message: Mapping | None = None,
    request_text: str = "",
) -> dict:
    """Bind current evidence, resolve the NaN policy, then instantiate once."""

    expected_impact_cube_sample_binding = None
    if (
        isinstance(draft, StandardWorkflowRequestDraft)
        and draft.workflow == "strategy_impact_cube"
        and preview is not None
    ):
        identity = getattr(preview, "identity", None)
        if not isinstance(identity, Mapping):
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_impact_cube_sample_invalid",
                message=(
                    "ImpactCube 编译预览缺少认证 SampleDesign 身份；"
                    "请重新固化样本设计后重试。"
                ),
            )
        expected_impact_cube_sample_binding = dict(identity)

    if (
        isinstance(draft, StandardWorkflowRequestDraft)
        and draft.workflow_inputs.get("drop_nan_labels") is True
    ):
        # This boolean has already passed exact utterance grounding in the
        # compiler; it is the user's explicit authorization, not an LLM default.
        drop_nan_labels = True
    requires_dataset = strategy_evidence_lane._strategy_request_requires_dataset(draft)
    is_pool_impact = (
        isinstance(draft, StandardWorkflowRequestDraft)
        and draft.workflow
        in strategy_contracts_lane._STRATEGY_POOL_MEASUREMENT_WORKFLOWS
    )
    is_sample_design = isinstance(
        draft, StandardWorkflowRequestDraft
    ) and draft.workflow in {"strategy_sample_design", "strategy_sample_design_v2"}
    context = None
    if requires_dataset:
        try:
            context = (
                strategy_sample_lane._strategy_pool_impact_dataset_context(
                    runtime, task
                )
                if is_pool_impact
                else (
                    strategy_sample_lane._strategy_sample_design_dataset_context(
                        runtime, task
                    )
                    if is_sample_design
                    else strategy_evidence_lane._strategy_dataset_context(
                        runtime,
                        task,
                        require_target=strategy_evidence_lane._strategy_request_requires_target(
                            draft
                        ),
                    )
                )
            )
        except StrategySetupError as exc:
            return responses_lane.append_join_error(repo, task.id, str(exc))
        if strategy_candidates_lane._is_automatic_tree_build_draft(draft):
            if (
                preview is None
                or not strategy_sample_lane._strategy_dataset_binding_matches(
                    runtime,
                    task,
                    preview=preview,
                    context=context,
                )
            ):
                return responses_lane._strategy_request_clarification_response(
                    repo,
                    task,
                    code="strategy_dataset_context_changed",
                    message=(
                        "策略样本在编译与活动工作区绑定之间发生变化；本次请求未执行，"
                        "请基于当前数据重新描述。"
                    ),
                )
            try:
                preview, context = (
                    strategy_candidates_lane._ensure_automatic_tree_active_workspace(
                        runtime,
                        task,
                        preview=preview,
                        context=context,
                    )
                )
            except StrategySetupError as exc:
                return responses_lane._strategy_request_clarification_response(
                    repo,
                    task,
                    code="automatic_tree_active_workspace_required",
                    message=str(exc),
                )
        if (
            preview is None
            or not strategy_sample_lane._strategy_dataset_binding_matches(
                runtime,
                task,
                preview=preview,
                context=context,
                use_confirmed_workspace_target=is_pool_impact,
                use_sample_design_workspace=is_sample_design,
            )
        ):
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_dataset_context_changed",
                message=(
                    "策略样本在编译与计划创建之间发生变化；本次请求未执行，"
                    "请基于当前数据重新描述。"
                ),
            )

    if isinstance(draft, StrategyRequestDraft) and draft.operation == "adopt":
        try:
            drop_nan_labels = (
                strategy_sample_lane._inherit_strategy_sample_drop_nan_policy(
                    runtime,
                    task,
                    context=context,
                )
            )
        except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code=exc.code,
                message=str(exc),
            )
        except StrategySetupError as exc:
            return responses_lane.append_join_error(repo, task.id, str(exc))

    if strategy_evidence_lane._strategy_request_requires_complete_labels(draft):
        assert context is not None and context.target_col
        try:
            n_total, n_nan = strategy_evidence_lane._strategy_target_nan_stats(
                runtime, context
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_target_labels_invalid",
                message=str(exc),
                fields=("target_col",),
            )
        if n_nan and not drop_nan_labels:
            return strategy_sample_lane._strategy_nan_label_clarification_response(
                runtime,
                repo,
                task,
                draft=draft,
                context=context,
                n_total=n_total,
                n_nan=n_nan,
            )
        inherits_sample_drop_nan_policy = (
            isinstance(draft, StandardWorkflowRequestDraft)
            and draft.workflow
            in strategy_contracts_lane._STRATEGY_SAMPLE_BOUND_CANDIDATE_WORKFLOWS
            and "drop_nan_labels" not in draft.workflow_inputs
        )
        if inherits_sample_drop_nan_policy:
            try:
                drop_nan_labels = (
                    strategy_sample_lane._inherit_strategy_sample_drop_nan_policy(
                        runtime,
                        task,
                        context=context,
                    )
                )
            except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
                return responses_lane._strategy_request_clarification_response(
                    repo,
                    task,
                    code=exc.code,
                    message=str(exc),
                )
            except StrategySetupError as exc:
                return responses_lane.append_join_error(repo, task.id, str(exc))

    try:
        return _run_validated_strategy_request(
            runtime,
            repo,
            task,
            draft,
            context=context,
            auto_start=auto_start,
            drop_nan_labels=drop_nan_labels,
            expected_pool_binding=expected_pool_binding,
            expected_impact_cube_sample_binding=(expected_impact_cube_sample_binding),
            source_message=source_message,
            request_text=request_text,
        )
    except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=exc.code,
            message=str(exc),
        )
    except strategy_contracts_lane._StrategySampleDesignRequiredError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_sample_design_required",
            message=str(exc),
        )
    except StrategyWorkflowValidationError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=exc.code,
            message=str(exc),
        )
    except StrategySetupError as exc:
        return responses_lane.append_join_error(repo, task.id, str(exc))
    except DriverError:
        raise
    except Exception as exc:
        return responses_lane.append_join_error(
            repo, task.id, f"策略请求执行出错：{exc}"
        )


def _run_validated_strategy_request(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    draft: CompiledStrategyRequestDraft,
    *,
    context,
    auto_start: bool,
    drop_nan_labels: bool,
    expected_pool_binding: Mapping | None = None,
    expected_impact_cube_sample_binding: Mapping | None = None,
    source_message: Mapping | None = None,
    request_text: str = "",
) -> dict:
    """Route one already-validated draft without another execution confirmation."""

    if isinstance(draft, StandardWorkflowRequestDraft):
        workflow_inputs = draft.to_dict()["workflow_inputs"]

        def bind_sample_design(allow_native_risk_development: bool):
            if context is None:
                raise StrategyWorkflowValidationError(
                    "当前 Workflow 需要任务内数据上下文。",
                    code="strategy_dataset_required",
                )
            return strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=bool(drop_nan_labels),
                allow_native_risk_development=allow_native_risk_development,
            )

        def validate_strategy_ref(
            strategy_id: str,
            allowed_types: frozenset[str],
        ) -> None:
            meta = StrategyRepository(runtime.settings.db_path).get_strategy_meta(
                strategy_id
            )
            if meta is None or meta.get("task_id") != task.id:
                raise StrategyWorkflowValidationError(
                    "没有在当前任务中找到要关联的策略，不能跨任务挂载矩阵产物。",
                    code="strategy_not_owned_by_task",
                    fields=("strategy_id",),
                )
            if meta.get("strategy_type") not in allowed_types:
                raise StrategyWorkflowValidationError(
                    "额度定价矩阵只能关联当前任务中的额度或定价策略。",
                    code="strategy_type_mismatch",
                    fields=("strategy_id",),
                )

        def bind_model_score_comparison(
            population: str,
            partition: str,
        ) -> Mapping[str, object]:
            return strategy_candidates_lane._model_score_comparison_plan_slots(
                runtime,
                task,
                population=population,
                partition=partition,
            )

        def bind_workflow_evidence(
            workflow_id: str,
            normalized_inputs: Mapping[str, object],
        ) -> Mapping[str, object]:
            if workflow_id == "bind_business_context":
                try:
                    from marvis.agent.strategy_workflows.contracts import deep_thaw
                    return prepare_business_context(runtime.settings, task.id, deep_thaw(normalized_inputs))
                except BUSINESS_CONTEXT_ERRORS as exc:
                    raise StrategyWorkflowValidationError("业务上下文来源未通过核验，请刷新样本后重试。", code="business_context_source_invalid") from exc
            if workflow_id in DIAGNOSTIC_WORKFLOWS:
                return diagnostic_plan_slots(
                    runtime, task, workflow_id, normalized_inputs,
                    expected_workspace_sha256=(source_message or {}).get("diagnostic_workspace_sha256"),
                )

            def evidence_only(
                bound_slots: Mapping[str, object],
                *canonical_fields: str,
                canonical_overrides: Mapping[str, object] | None = None,
            ) -> dict[str, object]:
                expected_user_slots = {
                    field: workflow_inputs[field]
                    for field in canonical_fields
                    if field in workflow_inputs
                }
                if canonical_overrides is not None:
                    expected_user_slots.update(canonical_overrides)
                return strategy_candidates_lane._platform_evidence_only(
                    workflow_id,
                    bound_slots,
                    expected_user_slots=expected_user_slots,
                )

            if workflow_id == "strategy_project_context":
                bound = strategy_candidates_lane._strategy_project_context_plan_slots(
                    runtime,
                    task,
                    draft,
                    source_message=source_message,
                )
                return evidence_only(
                    bound,
                    "as_of",
                    "scope",
                    "business_context",
                    "explicit_unavailable",
                    "external_report_filenames",
                    canonical_overrides={"scope": workflow_inputs.get("scope")},
                )
            if workflow_id == "strategy_sample_design":
                if context is None:
                    raise StrategySetupError(
                        "策略样本设计需要确认的活动 DataWorkspace 和二元目标列。"
                    )
                bound = strategy_sample_lane._strategy_sample_design_plan_slots(
                    runtime,
                    task,
                    draft,
                    context=context,
                    drop_nan_labels=drop_nan_labels,
                )
                return evidence_only(
                    bound,
                    *normalized_inputs,
                    canonical_overrides={"drop_nan_labels": bool(drop_nan_labels)},
                )
            if workflow_id == "strategy_sample_design_v2":
                if context is None:
                    raise StrategySetupError(
                        "V2 策略样本设计需要确认的活动 DataWorkspace 和二元目标列。"
                    )
                bound = strategy_sample_lane._strategy_sample_design_v2_plan_slots(
                    runtime,
                    task,
                    draft,
                    context=context,
                    drop_nan_labels=drop_nan_labels,
                )
                return evidence_only(
                    bound,
                    *normalized_inputs,
                    canonical_overrides={"drop_nan_labels": bool(drop_nan_labels)},
                )
            if workflow_id == "strategy_model_evidence_v2":
                return strategy_candidates_lane._strategy_model_evidence_v2_plan_slots(
                    runtime,
                    task,
                    verify_current=True,
                )
            if workflow_id == "strategy_dsl_delivery":
                if context is None:
                    raise StrategySetupError(
                        "策略代码交付需要当前任务内唯一且已认证的数据集。"
                    )
                return strategy_candidates_lane._strategy_dsl_delivery_plan_slots(
                    runtime,
                    task,
                    draft,
                    context=context,
                )
            if workflow_id == "strategy_report_bundle_v2":
                bound = strategy_candidates_lane._strategy_report_bundle_v2_plan_slots(
                    runtime,
                    task,
                    draft,
                    source_message=source_message,
                )
                return evidence_only(bound, "title", "status")
            if workflow_id == "univariate_candidate_analysis":
                return strategy_candidates_lane._bind_univariate_dataset_evidence(
                    runtime,
                    task,
                    normalized_inputs,
                    context=context,
                    drop_nan_labels=bool(drop_nan_labels),
                )
            if workflow_id == "univariate_candidate_refinement":
                source_candidate_id = normalized_inputs.get("source_candidate_id")
                if source_candidate_id is not None:
                    try:
                        return strategy_candidates_lane._bind_candidate_source_artifact_evidence(
                            runtime,
                            task_id=task.id,
                            candidate_id=str(source_candidate_id),
                            workflow_inputs=normalized_inputs,
                        )
                    except StrategySetupError as exc:
                        raise StrategyWorkflowValidationError(
                            str(exc),
                            code="strategy_candidate_source_required",
                        ) from exc
                return strategy_candidates_lane._bind_univariate_dataset_evidence(
                    runtime,
                    task,
                    normalized_inputs,
                    context=context,
                    drop_nan_labels=bool(drop_nan_labels),
                )
            if workflow_id == "candidate_monthly_stability":
                try:
                    return strategy_candidates_lane._bind_candidate_monthly_stability_evidence(
                        runtime,
                        task,
                        normalized_inputs,
                    )
                except StrategySetupError as exc:
                    message = str(exc)
                    code = (
                        "candidate_monthly_stability_month_required"
                        if "月份字段" in message or "month field" in message
                        else "candidate_monthly_stability_binding_required"
                    )
                    raise StrategyWorkflowValidationError(
                        message,
                        code=code,
                    ) from exc
            if workflow_id == "scorecard_model_score_evidence_build":
                return strategy_candidates_lane._bind_scorecard_model_score_evidence(
                    runtime,
                    task,
                )
            if workflow_id == "scorecard_band_build":
                return strategy_candidates_lane._bind_scorecard_band_evidence(
                    runtime, task
                )
            if workflow_id == "scorecard_cutoff_selection":
                return strategy_candidates_lane._bind_scorecard_cutoff_evidence(
                    runtime,
                    task_id=task.id,
                    workflow_inputs=normalized_inputs,
                )
            if workflow_id in {
                "automatic_tree_candidate_build",
                "cross_matrix_analysis",
            }:
                return strategy_candidates_lane._bind_univariate_dataset_evidence(
                    runtime,
                    task,
                    normalized_inputs,
                    context=context,
                    drop_nan_labels=bool(drop_nan_labels),
                )
            if workflow_id == "automatic_tree_apply":
                if context is None:
                    raise StrategySetupError(
                        "自动树全量写回需要当前活动 DataWorkspace。"
                    )
                bound = strategy_candidates_lane._automatic_tree_apply_slots(
                    runtime,
                    task_id=task.id,
                    draft=draft,
                    context=context,
                )
                return evidence_only(
                    bound,
                    "leaf_id_column",
                    "rule_id_column",
                )
            if workflow_id == "automatic_tree_leaf_materialization":
                bound = (
                    strategy_candidates_lane._automatic_tree_leaf_materialization_slots(
                        runtime,
                        task_id=task.id,
                        draft=draft,
                    )
                )
                return evidence_only(bound, "leaf_id", "selection_reason")
            if workflow_id == "interactive_tree_split_search":
                strategy_candidates_lane._interactive_tree_split_search_plan_slots(
                    runtime,
                    task_id=task.id,
                    draft=draft,
                )
                return {}
            if workflow_id == "interactive_tree_auto_continuation":
                strategy_candidates_lane._interactive_tree_auto_continuation_plan_slots(
                    runtime,
                    task_id=task.id,
                    draft=draft,
                )
                return {}
            if workflow_id == "interactive_tree_revision":
                if normalized_inputs.get("operation") in {
                    "adjust_split_threshold",
                    "replace_split_feature",
                }:
                    strategy_candidates_lane._interactive_tree_revision_plan_slots(
                        runtime,
                        task_id=task.id,
                        draft=draft,
                    )
                return {}
            if workflow_id == "voting_candidate_search":
                bound = strategy_candidates_lane._strategy_voting_candidate_search_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, *normalized_inputs)
            if workflow_id == "voting_candidate_build_from_search":
                strategy_candidates_lane._strategy_voting_candidate_build_from_search_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return {}
            if workflow_id == "voting_candidate_build":
                bound = strategy_candidates_lane._strategy_voting_candidate_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, "strategy_type", "n")
            if workflow_id == "cross_matrix_candidate_search":
                bound = strategy_candidates_lane._strategy_cross_candidate_search_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, *normalized_inputs)
            if workflow_id == "cross_matrix_candidate_build_from_search":
                strategy_candidates_lane._strategy_cross_candidate_build_from_search_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return {}
            if workflow_id == "cross_rule_search":
                bound = strategy_candidates_lane._strategy_cross_rule_search_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, *normalized_inputs)
            if workflow_id == "cross_rule_candidate_build_from_search":
                strategy_candidates_lane._strategy_cross_rule_candidate_build_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return {}
            if workflow_id == "cross_matrix_cell_selection":
                bound = strategy_candidates_lane._cross_matrix_cell_selection_slots(
                    runtime,
                    task_id=task.id,
                    draft=draft,
                )
                return evidence_only(bound, "selection_reason")
            if workflow_id in {
                "strategy_pool_add_candidate",
                "strategy_pool_remove_entry",
                "strategy_pool_set_action",
                "strategy_pool_reorder",
                "strategy_pool_compile",
            }:
                bound = strategy_candidates_lane._strategy_pool_plan_slots(
                    runtime, task, draft
                )
                canonical_fields = {
                    "strategy_pool_add_candidate": (
                        "strategy_type",
                        "default_action",
                        "action",
                        "reason",
                    ),
                    "strategy_pool_remove_entry": ("strategy_type", "reason"),
                    "strategy_pool_set_action": (
                        "strategy_type",
                        "action",
                        "reason",
                    ),
                    "strategy_pool_reorder": ("strategy_type", "reason"),
                    "strategy_pool_compile": ("strategy_type",),
                }[workflow_id]
                return evidence_only(bound, *canonical_fields)
            if workflow_id == "strategy_pool_materialize":
                bound = strategy_candidates_lane._strategy_pool_materialize_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, "strategy_type")
            if workflow_id == "strategy_pool_apply":
                bound = strategy_candidates_lane._strategy_pool_apply_plan_slots(
                    runtime, task, draft
                )
                return evidence_only(bound, *normalized_inputs)
            if workflow_id == "strategy_pool_validation":
                bound = strategy_candidates_lane._strategy_pool_validation_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, *normalized_inputs)
            if workflow_id == "strategy_pool_impact":
                if context is None:
                    raise StrategySetupError(
                        "Strategy Pool 影响测算需要活动 DataWorkspace 和确认的目标列。"
                    )
                bound = strategy_candidates_lane._strategy_pool_impact_plan_slots(
                    runtime,
                    task,
                    draft,
                    context=context,
                    drop_nan_labels=drop_nan_labels,
                    expected_pool_binding=expected_pool_binding,
                )
                return evidence_only(
                    bound,
                    "strategy_type",
                    "comparison_mode",
                    "baseline_strategy_id",
                )
            if workflow_id == "strategy_impact_cube":
                bound = strategy_candidates_lane._strategy_impact_cube_plan_slots(
                    runtime,
                    task,
                    draft,
                    expected_sample_binding=(expected_impact_cube_sample_binding),
                )
                return evidence_only(bound, "strategy_type")
            if workflow_id == "strategy_pool_stability":
                bound = strategy_candidates_lane._strategy_pool_stability_plan_slots(
                    runtime,
                    task,
                    draft,
                )
                return evidence_only(bound, "strategy_type")
            raise StrategyWorkflowValidationError(
                f"{workflow_id} 没有声明平台证据绑定适配器。",
                code="strategy_workflow_evidence_binding_unsupported",
            )

        prepared = prepare_strategy_plan(
            draft.workflow,
            workflow_inputs,
            context=StrategyWorkflowPreparationContext(
                dataset_id=None if context is None else context.dataset_id,
                drop_nan_labels=bool(drop_nan_labels),
                bind_sample_design=(None if context is None else bind_sample_design),
                validate_strategy_ref=validate_strategy_ref,
                bind_model_score_comparison=bind_model_score_comparison,
                bind_workflow_evidence=bind_workflow_evidence,
            ),
        )
        start_kwargs = {}
        if prepared.success_criteria:
            start_kwargs["success_criteria"] = [
                dict(criterion) for criterion in prepared.success_criteria
            ]
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id=prepared.template_id,
            slots=prepared.to_runtime_slots(),
            auto_start=auto_start and draft.workflow not in (*DIAGNOSTIC_WORKFLOWS, "bind_business_context"),
            **start_kwargs,
        )

    if (
        isinstance(draft, StrategyRequestDraft)
        and draft.strategy_spec is None
        and draft.operation == "report"
    ):
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id="stored_strategy_report",
            slots={"strategy_id": draft.strategy_id},
            auto_start=auto_start,
        )

    if context is None:
        raise StrategySetupError("当前策略操作需要任务内数据上下文。")

    if strategy_candidates_lane._is_auto_candidate_draft(draft):
        slots = strategy_candidates_lane._candidate_strategy_slots(context, draft)
        slots["sample_design_ref"] = (
            strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=bool(drop_nan_labels),
                allow_native_risk_development=True,
            )
        )
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id="deterministic_strategy_candidate_development",
            slots=strategy_evidence_lane._strategy_slots_with_drop_nan(
                slots,
                drop_nan_labels,
            ),
            auto_start=auto_start,
        )

    if draft.strategy_spec is not None:
        slots = (
            {
                "dataset_id": context.dataset_id,
                "strategy_spec": draft.to_dict()["strategy_spec"],
            }
            if draft.operation == "apply"
            else strategy_candidates_lane._typed_strategy_slots(context, draft)
        )
        template_id = {
            "develop": "typed_strategy_build",
            "apply": "typed_strategy_apply",
            "analyze": "typed_strategy_evaluation",
            "backtest": "typed_strategy_evaluation",
        }[draft.operation]
        if draft.operation in {"analyze", "backtest"}:
            slots["sample_design_ref"] = (
                strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                    runtime,
                    task,
                    context=context,
                    drop_nan_labels=bool(drop_nan_labels),
                    allow_native_risk_development=True,
                )
            )
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id=template_id,
            slots=strategy_evidence_lane._strategy_slots_with_drop_nan(
                slots, drop_nan_labels
            ),
            success_criteria=strategy_evidence_lane._strategy_request_success_criteria(
                draft
            ),
            auto_start=auto_start,
        )

    if draft.operation in typed_ui_lane._STORED_EVALUATION_OPERATIONS:
        slots = strategy_candidates_lane._stored_strategy_slots(context, draft)
        slots["sample_design_ref"] = (
            strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=bool(drop_nan_labels),
                allow_native_risk_development=True,
            )
        )
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id="stored_strategy_evaluation",
            slots=strategy_evidence_lane._strategy_slots_with_drop_nan(
                slots,
                drop_nan_labels,
            ),
            success_criteria=strategy_evidence_lane._strategy_request_success_criteria(
                draft
            ),
            auto_start=auto_start,
        )
    if draft.operation == "apply":
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id="stored_strategy_apply",
            slots={
                "dataset_id": context.dataset_id,
                "strategy_id": draft.strategy_id,
            },
            auto_start=auto_start,
        )
    if draft.operation == "adopt":
        slots = strategy_candidates_lane._stored_strategy_slots(context, draft)
        slots["sample_design_ref"] = (
            strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=bool(drop_nan_labels),
                allow_native_risk_development=True,
            )
        )
        return _start_confirmed_strategy_plan(
            runtime,
            repo,
            task,
            template_id="stored_strategy_adoption",
            slots=strategy_evidence_lane._strategy_slots_with_drop_nan(
                slots,
                drop_nan_labels,
            ),
            success_criteria=strategy_evidence_lane._strategy_request_success_criteria(
                draft
            ),
            auto_start=auto_start,
        )

    if draft.operation == "develop":
        task = repo.update_strategy_input(
            task.id,
            strategy_evidence_lane._strategy_contract_from_draft(draft),
        )
        setup = strategy_turns_lane._run_strategy_setup(
            runtime,
            repo,
            task,
            # D-3: the request's own words may state the score direction.
            request_text or None,
            forced_intent=STRATEGY_INTENT_FULL_DEVELOPMENT,
        )
    elif draft.operation == "mine_rules":
        setup = strategy_turns_lane._run_strategy_setup(
            runtime,
            repo,
            task,
            None,
            forced_intent=STRATEGY_INTENT_RULE_MINING,
        )
    elif draft.operation == "monitor":
        setup = strategy_turns_lane._run_strategy_setup(
            runtime,
            repo,
            task,
            None,
            forced_intent=STRATEGY_INTENT_MONITORING,
        )
    else:  # guarded by _strategy_request_preflight
        raise StrategySetupError(f"strategy operation is not wired: {draft.operation}")
    if isinstance(setup, dict):
        return setup
    template_id, slots, start_kwargs = setup
    if template_id in {"strategy_development", "rule_strategy", "strategy_analysis"}:
        slots = dict(slots)
        slots["sample_design_ref"] = (
            strategy_sample_lane._latest_matching_strategy_sample_design_ref(
                runtime,
                task,
                context=context,
                drop_nan_labels=bool(drop_nan_labels),
                allow_native_risk_development=True,
            )
        )
    if "success_criteria" not in start_kwargs:
        criteria = strategy_evidence_lane._strategy_request_success_criteria(draft)
        if criteria:
            start_kwargs = {**start_kwargs, "success_criteria": criteria}
    return _start_confirmed_strategy_plan(
        runtime,
        repo,
        task,
        template_id=template_id,
        slots=strategy_evidence_lane._strategy_slots_with_drop_nan(
            slots, drop_nan_labels
        ),
        # A direction the data contradicts waits at the plan's start gate.
        auto_start=auto_start and "confirm_direction_conflict" not in slots,
        **start_kwargs,
    )


def _run_confirmed_strategy_request(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    pending: dict,
) -> dict:
    pending_repository = PendingStrategyRequestRepository(runtime.settings.db_path)
    request_id = str(pending.get("request_id") or "")
    payload_sha256 = str(pending.get("payload_sha256") or "")
    pending_record = pending_repository.get(task.id, request_id)
    if (
        pending_record is None
        or pending_record.status != "pending"
        or pending_record.payload_sha256 != payload_sha256
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_stale_confirmation",
            message="这份策略草案已被处理、篡改或失效，请重新描述并确认。",
        )
    persisted_payload = pending_record.validated_draft
    persisted_workflow = (
        persisted_payload.get("workflow")
        if isinstance(persisted_payload, Mapping)
        else None
    )
    persisted_sample_design = persisted_workflow in {
        "strategy_sample_design",
        "strategy_sample_design_v2",
    }
    preview = None
    preview_error = None
    try:
        preview = (
            strategy_sample_lane._strategy_sample_design_dataset_preview(runtime, task)
            if persisted_sample_design
            else strategy_evidence_lane._strategy_dataset_preview(runtime, task)
        )
    except StrategySetupError as exc:
        preview_error = str(exc)
    expected_identity = pending_record.dataset_identity
    if expected_identity is not None and (
        preview is None
        or expected_identity != preview.identity
        or pending_record.target_col != preview.target_col
    ):
        _invalidate_pending_strategy_request(runtime, task, pending)
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_changed",
            message="策略样本或目标列已变化，请重新描述并确认策略请求。",
        )

    compilation = validate_strategy_request(
        pending_record.validated_draft,
        allowed_columns=strategy_evidence_lane._strategy_request_allowed_columns(
            preview
        ),
        target_col=None if preview is None else preview.target_col,
        allow_legacy_replay=True,
    )
    if compilation.draft is None:
        _invalidate_pending_strategy_request(runtime, task, pending)
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_invalidated",
            message=compilation.clarification
            or "已确认的策略草案未通过重新校验，请重新描述。",
        )
    draft = compilation.draft
    preflight = _strategy_request_preflight(runtime, task, draft)
    if preflight is not None:
        _invalidate_pending_strategy_request(runtime, task, pending)
        code, message = preflight
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=code,
            message=message,
        )
    if (
        strategy_evidence_lane._strategy_request_requires_dataset(draft)
        and preview is None
    ):
        _invalidate_pending_strategy_request(runtime, task, pending)
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_required",
            message=preview_error or "当前策略操作需要一个任务内样本。",
        )
    if strategy_evidence_lane._strategy_request_requires_target(draft) and (
        preview is None or not preview.target_col
    ):
        _invalidate_pending_strategy_request(runtime, task, pending)
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_target_context_required",
            message="当前策略操作需要明确的二元目标列，请先在任务中指定 target_col。",
        )

    context = None
    if strategy_evidence_lane._strategy_request_requires_dataset(draft):
        is_sample_design = isinstance(
            draft, StandardWorkflowRequestDraft
        ) and draft.workflow in {"strategy_sample_design", "strategy_sample_design_v2"}
        try:
            context = (
                strategy_sample_lane._strategy_sample_design_dataset_context(
                    runtime, task
                )
                if is_sample_design
                else strategy_evidence_lane._strategy_dataset_context(
                    runtime,
                    task,
                    require_target=strategy_evidence_lane._strategy_request_requires_target(
                        draft
                    ),
                )
            )
        except StrategySetupError as exc:
            _invalidate_pending_strategy_request(runtime, task, pending)
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_dataset_context_required",
                message=str(exc),
            )
        if not strategy_sample_lane._strategy_dataset_binding_matches(
            runtime,
            task,
            preview=preview,
            context=context,
            use_sample_design_workspace=is_sample_design,
        ):
            _invalidate_pending_strategy_request(runtime, task, pending)
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_dataset_context_changed",
                message=(
                    "策略样本在确认与计划创建之间发生变化；历史草案未消费，"
                    "请基于当前数据重新描述。"
                ),
            )
        if strategy_evidence_lane._strategy_request_requires_complete_labels(draft):
            try:
                n_total, n_nan = strategy_evidence_lane._strategy_target_nan_stats(
                    runtime, context
                )
            except StrategySetupError as exc:
                _invalidate_pending_strategy_request(runtime, task, pending)
                return responses_lane._strategy_request_clarification_response(
                    repo,
                    task,
                    code="strategy_target_labels_invalid",
                    message=str(exc),
                    fields=("target_col",),
                )
            confirmed_drop_nan = (
                isinstance(draft, StandardWorkflowRequestDraft)
                and draft.workflow_inputs.get("drop_nan_labels") is True
            )
            if n_nan and not confirmed_drop_nan:
                _invalidate_pending_strategy_request(runtime, task, pending)
                return strategy_sample_lane._strategy_nan_label_clarification_response(
                    runtime,
                    repo,
                    task,
                    draft=draft,
                    context=context,
                    n_total=n_total,
                    n_nan=n_nan,
                )

    existing_plan_ids = frozenset(
        plan.id for plan in runtime.plan_repo.list_plans_for_task(task.id)
    )
    try:
        pending_repository.consume(
            task_id=task.id,
            request_id=request_id,
            expected_payload_sha256=payload_sha256,
        )
    except (
        PendingStrategyRequestConflictError,
        PendingStrategyRequestNotFoundError,
        ValueError,
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_stale_confirmation",
            message="这份策略草案已被其他请求处理或失效，请重新发起。",
        )
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content="已接收确认，正在按已校验口径创建受治理的策略计划。",
        metadata={
            "intent": "strategy_request_claimed",
            "request_id": request_id,
            "payload_sha256": payload_sha256,
            strategy_contracts_lane._STRATEGY_REQUEST_META_KEY: {
                "request_id": request_id,
                "payload_sha256": payload_sha256,
            },
        },
    )

    try:
        confirmed_drop_nan = (
            isinstance(draft, StandardWorkflowRequestDraft)
            and draft.workflow_inputs.get("drop_nan_labels") is True
        )
        return _run_validated_strategy_request(
            runtime,
            repo,
            task,
            draft,
            context=context,
            auto_start=False,
            drop_nan_labels=confirmed_drop_nan,
        )
    except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=exc.code,
            message=str(exc),
        )
    except strategy_contracts_lane._StrategySampleDesignRequiredError as exc:
        try:
            pending_repository.release_after_failed_start(
                task_id=task.id,
                request_id=request_id,
                expected_payload_sha256=payload_sha256,
                existing_plan_ids=existing_plan_ids,
            )
        except (
            PendingStrategyRequestConflictError,
            PendingStrategyRequestNotFoundError,
            ValueError,
        ):
            pass
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_sample_design_required",
            message=str(exc),
        )
    except StrategySetupError as exc:
        return responses_lane.append_join_error(repo, task.id, str(exc))
    except DriverError:
        try:
            pending_repository.release_after_failed_start(
                task_id=task.id,
                request_id=request_id,
                expected_payload_sha256=payload_sha256,
                existing_plan_ids=existing_plan_ids,
            )
        except (
            PendingStrategyRequestConflictError,
            PendingStrategyRequestNotFoundError,
            ValueError,
        ):
            new_plans = [
                plan
                for plan in runtime.plan_repo.list_plans_for_task(task.id)
                if plan.id not in existing_plan_ids
            ]
            if new_plans:
                recovery_plan = new_plans[-1]
                repo.add_agent_message(
                    task.id,
                    role="assistant",
                    stage="chat",
                    content=(
                        "策略计划已经创建，但启动响应未完整返回；已保留现有计划，"
                        "请从该计划继续，旧确认不会重新创建计划。"
                    ),
                    metadata={
                        "intent": "strategy_request_plan_recovery",
                        "plan_id": recovery_plan.id,
                        "plan_status": recovery_plan.status.value,
                    },
                )
                return responses_lane.join_turn_response(repo, task.id)
        raise
    except Exception as exc:
        return responses_lane.append_join_error(
            repo, task.id, f"策略请求执行出错：{exc}"
        )


def _start_confirmed_strategy_plan(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    template_id: str,
    slots: dict,
    success_criteria: list[dict] | None = None,
    auto_start: bool = False,
) -> dict:
    """Start a compiled Workflow, optionally auto-accepting its overview."""

    start_kwargs = {}
    if success_criteria:
        start_kwargs["success_criteria"] = success_criteria
    driver = shared_lane._driver(runtime)
    if template_id == "strategy_bind_business_context":
        from marvis.agent.business_context_setup import validate_business_context_slots
        def revalidate_business_context(conn, turn):
            try:
                validate_business_context_slots(runtime.settings, task.id, slots, conn=conn)
            except BUSINESS_CONTEXT_ERRORS as exc:
                raise DriverError("业务上下文来源在发布审阅前变化，请刷新样本后重新发起。") from exc
        start_kwargs["_persist_start_turn"] = revalidate_business_context
    start = driver.start(
        task_id=task.id,
        template_id=template_id,
        slots=slots,
        tier=runtime.tier,
        **start_kwargs,
    )
    decorate_diagnostic_overview(start, template_id, slots, runtime=runtime)
    if template_id == "strategy_bind_business_context":
        from marvis.agent.presenters.business_context import business_context_tables
        for message in start.messages:
            if message.metadata.get("kind") == "plan_overview":
                message.metadata["tables"] = business_context_tables(slots)
                message.content = "请审阅独立业务声明与准确样本版本；声明不证明真实标签来源或业务效果。\n" + message.content
    from marvis.strategy_workbench.service import register_plan
    register_plan(runtime.settings, start.plan_id, getattr(runtime.local_principal, "id", None))
    shared_lane.append_driver_messages(repo, task, start, runtime=runtime)
    if auto_start:
        resumed = driver.resume(
            plan_id=start.plan_id,
            user_text="开始",
            confirmation_source=CONFIRMATION_SOURCE_AUTO,
        )
        shared_lane.append_driver_messages(repo, task, resumed, runtime=runtime)
    return responses_lane.join_turn_response(repo, task.id)


def _standard_workflow_request_preflight(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    draft: StandardWorkflowRequestDraft,
) -> tuple[str, str] | None:
    if draft.workflow == "bind_business_context":
        try:
            prepare_business_context(runtime.settings, task.id, draft.to_dict()["workflow_inputs"])
        except BUSINESS_CONTEXT_ERRORS:
            return ("business_context_source_invalid", "业务上下文来源或声明未通过核验，请核对本任务样本版本、分区及标签收据。")
        return None
    if draft.workflow == "strategy_project_context":
        # The exact persisted user message is request-local evidence.  It is
        # bound when the validated request starts, not reconstructed here from
        # whichever message happens to be latest during preflight.
        return None
    if draft.workflow == "strategy_sample_design":
        try:
            context = strategy_sample_lane._strategy_sample_design_dataset_context(
                runtime, task
            )
            strategy_sample_lane._strategy_sample_design_plan_slots(
                runtime,
                task,
                draft,
                context=context,
                drop_nan_labels=bool(
                    draft.workflow_inputs.get("drop_nan_labels", False)
                ),
            )
        except StrategySetupError as exc:
            return ("strategy_sample_design_workspace_required", str(exc))
        return None
    if draft.workflow == "strategy_sample_design_v2":
        try:
            context = strategy_sample_lane._strategy_sample_design_dataset_context(
                runtime, task
            )
            strategy_sample_lane._strategy_sample_design_v2_plan_slots(
                runtime,
                task,
                draft,
                context=context,
                drop_nan_labels=bool(
                    draft.workflow_inputs.get("drop_nan_labels", False)
                ),
            )
        except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
            return (exc.code, str(exc))
        except StrategySetupError as exc:
            return ("strategy_sample_design_v2_workspace_required", str(exc))
        return None
    if draft.workflow == "strategy_model_evidence_v2":
        try:
            strategy_candidates_lane._strategy_model_evidence_v2_plan_slots(
                runtime, task
            )
        except strategy_contracts_lane._StrategyV2EvidenceSetupError as exc:
            return (exc.code, str(exc))
        except StrategySetupError as exc:
            return ("strategy_model_evidence_v2_binding_required", str(exc))
        return None
    if draft.workflow == "strategy_report_bundle_v2":
        # Bind exact refs only once, immediately before plan creation. A
        # separate preflight read would open a second selection window where
        # current source/report heads could silently rebind.
        return None
    if draft.workflow == "strategy_pool_validation":
        # Pool and exact mature SampleDesign V2 refs are authenticated together
        # once immediately before plan creation. The Tool repeats the exact-ref
        # checks under its artifact publication lock.
        return None
    if draft.workflow == "strategy_pool_apply":
        # Select and authenticate the exact current nonempty Pool only once,
        # immediately before plan creation. The Tool revalidates the CAS under
        # its writer lock before deriving any dataset.
        return None
    if draft.workflow == "strategy_pool_materialize":
        # Deep Pool/artifact/lineage authentication and all six immutable Tool
        # inputs are selected together once, immediately before plan creation.
        # The Tool repeats those exact-ref checks under its writer lock.
        return None
    if draft.workflow == "strategy_dsl_delivery":
        # Strategy and dataset refs are selected and authenticated together
        # exactly once immediately before plan creation.
        return None
    if draft.workflow == "strategy_impact_cube":
        # SampleDesign, Pool and optional current Strategy are selected and
        # authenticated together exactly once immediately before plan creation.
        return None
    if draft.workflow == "strategy_pool_stability":
        # The exact current Pool and latest complete SampleDesign V2 are bound
        # once during plan creation. The first step publishes the exact
        # ImpactCube and the second consumes only its direct output refs.
        return None
    if draft.workflow == "strategy_pool_impact":
        try:
            context = strategy_sample_lane._strategy_pool_impact_dataset_context(
                runtime, task
            )
            strategy_candidates_lane._strategy_pool_impact_plan_slots(
                runtime,
                task,
                draft,
                context=context,
                drop_nan_labels=bool(
                    draft.workflow_inputs.get("drop_nan_labels", False)
                ),
            )
        except StrategySetupError as exc:
            return ("strategy_pool_impact_binding_required", str(exc))
        return None
    if draft.workflow == "automatic_tree_apply":
        try:
            context = strategy_evidence_lane._strategy_dataset_context(
                runtime, task, require_target=False
            )
            strategy_candidates_lane._automatic_tree_apply_slots(
                runtime,
                task_id=task.id,
                draft=draft,
                context=context,
            )
        except StrategySetupError as exc:
            return ("automatic_tree_apply_binding_required", str(exc))
        return None
    if draft.workflow == "automatic_tree_leaf_materialization":
        try:
            strategy_candidates_lane._automatic_tree_leaf_materialization_slots(
                runtime,
                task_id=task.id,
                draft=draft,
            )
        except StrategySetupError as exc:
            return ("automatic_tree_leaf_source_required", str(exc))
        return None
    if draft.workflow == "interactive_tree_split_search":
        try:
            strategy_candidates_lane._interactive_tree_split_search_plan_slots(
                runtime,
                task_id=task.id,
                draft=draft,
            )
        except StrategySetupError as exc:
            return (
                "interactive_tree_split_search_current_projection_required",
                str(exc),
            )
        return None
    if draft.workflow == "interactive_tree_revision":
        # Threshold edits are exposed by a manual tree projection, so reject a
        # stale/hidden split before a plan is created.  The Tool still repeats
        # full authentication under its writer lock before replay/persistence.
        # Existing prune requests intentionally retain their Tool-owned binding.
        if draft.workflow_inputs.get("operation") in {
            "adjust_split_threshold",
            "replace_split_feature",
        }:
            try:
                strategy_candidates_lane._interactive_tree_revision_plan_slots(
                    runtime,
                    task_id=task.id,
                    draft=draft,
                )
            except StrategySetupError as exc:
                return (
                    "interactive_tree_revision_current_projection_required",
                    str(exc),
                )
        return None
    if draft.workflow == "interactive_tree_auto_continuation":
        try:
            strategy_candidates_lane._interactive_tree_auto_continuation_plan_slots(
                runtime,
                task_id=task.id,
                draft=draft,
            )
        except StrategySetupError as exc:
            return (
                "interactive_tree_auto_continuation_search_required",
                str(exc),
            )
        return None
    if draft.workflow == "cross_matrix_cell_selection":
        try:
            strategy_candidates_lane._cross_matrix_cell_selection_slots(
                runtime,
                task_id=task.id,
                draft=draft,
            )
        except StrategySetupError as exc:
            return ("cross_matrix_cell_source_required", str(exc))
        return None
    if draft.workflow == "voting_candidate_search":
        try:
            strategy_candidates_lane._strategy_voting_candidate_search_plan_slots(
                runtime, task, draft
            )
        except StrategySetupError as exc:
            return ("strategy_voting_search_pool_binding_required", str(exc))
        return None
    if draft.workflow == "cross_matrix_candidate_search":
        try:
            strategy_candidates_lane._strategy_cross_candidate_search_plan_slots(
                runtime, task, draft
            )
        except StrategySetupError as exc:
            return ("strategy_cross_search_source_binding_required", str(exc))
        return None
    if draft.workflow == "cross_matrix_candidate_build_from_search":
        try:
            strategy_candidates_lane._strategy_cross_candidate_build_from_search_plan_slots(
                runtime,
                task,
                draft,
            )
        except StrategySetupError as exc:
            return ("strategy_cross_search_pair_binding_required", str(exc))
        return None
    if draft.workflow == "cross_rule_search":
        try:
            strategy_candidates_lane._strategy_cross_rule_search_plan_slots(
                runtime, task, draft
            )
        except StrategySetupError as exc:
            return ("strategy_cross_rule_source_binding_required", str(exc))
        return None
    if draft.workflow == "cross_rule_candidate_build_from_search":
        try:
            strategy_candidates_lane._strategy_cross_rule_candidate_build_plan_slots(
                runtime,
                task,
                draft,
            )
        except StrategySetupError as exc:
            return ("strategy_cross_rule_binding_required", str(exc))
        return None
    if draft.workflow == "voting_candidate_build_from_search":
        try:
            strategy_candidates_lane._strategy_voting_candidate_build_from_search_plan_slots(
                runtime,
                task,
                draft,
            )
        except StrategySetupError as exc:
            return ("strategy_voting_search_selection_binding_required", str(exc))
        return None
    if draft.workflow == "voting_candidate_build":
        try:
            strategy_candidates_lane._strategy_voting_candidate_plan_slots(
                runtime, task, draft
            )
        except StrategySetupError as exc:
            return ("strategy_voting_pool_binding_required", str(exc))
        return None
    if draft.workflow in strategy_contracts_lane._STRATEGY_POOL_WORKFLOWS:
        try:
            strategy_candidates_lane._strategy_pool_plan_slots(runtime, task, draft)
        except StrategySetupError as exc:
            return ("strategy_pool_binding_required", str(exc))
        return None
    return None


def _stored_strategy_request_preflight(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    draft: StrategyRequestDraft,
) -> tuple[str, str] | None:
    if not draft.strategy_id:
        return (
            "strategy_id_required",
            f"{draft.operation} 已有策略时必须说明 strategy_id。",
        )
    repository = StrategyRepository(runtime.settings.db_path)
    meta = repository.get_strategy_meta(draft.strategy_id)
    if meta is None or meta.get("task_id") != task.id:
        return (
            "strategy_not_owned_by_task",
            "没有在当前任务中找到该策略，不能跨任务读取或执行策略。",
        )
    if meta.get("strategy_type") != draft.strategy_type:
        return (
            "strategy_type_mismatch",
            "请求中的策略类型与已保存策略不一致，请按平台记录重新确认。",
        )

    if draft.baseline_strategy_id:
        baseline = repository.get_strategy_meta(draft.baseline_strategy_id)
        if baseline is None or baseline.get("task_id") != task.id:
            return (
                "strategy_baseline_not_owned_by_task",
                "没有在当前任务中找到基线策略，不能跨任务对比。",
            )
        if baseline.get("strategy_type") != draft.strategy_type:
            return (
                "strategy_baseline_type_mismatch",
                "候选策略与基线策略类型不一致，不能生成同口径对比。",
            )
        if draft.baseline_strategy_id == draft.strategy_id:
            return (
                "strategy_baseline_same_as_candidate",
                "候选策略和基线策略不能是同一个版本。",
            )
    if draft.operation == "compare" and not draft.baseline_strategy_id:
        return (
            "strategy_baseline_required",
            "策略对比必须说明 baseline_strategy_id。",
        )

    if draft.operation == "report":
        if any(
            value is not None
            for value in (
                draft.objective,
                draft.max_bad_rate,
                draft.min_approval_rate,
                draft.baseline_strategy_id,
                draft.adoption_reason,
                draft.profit,
                draft.economics_inputs,
            )
        ):
            return (
                "strategy_report_request_unused_fields",
                "已有策略报告只使用 strategy_id；其他业务字段不会被静默忽略，"
                "请删除后重试。",
            )
        return None

    if draft.operation == "apply":
        if any(
            value is not None
            for value in (
                draft.objective,
                draft.max_bad_rate,
                draft.min_approval_rate,
                draft.baseline_strategy_id,
                draft.adoption_reason,
                draft.profit,
                draft.economics_inputs,
            )
        ):
            return (
                "strategy_apply_request_unused_fields",
                "应用已有策略只使用 strategy_id 和任务内样本；目标、约束、基线、"
                "采纳理由及利润字段不会被静默忽略，请删除后重试。",
            )
        return None

    if draft.operation == "adopt":
        if not draft.adoption_reason:
            return (
                "strategy_adoption_reason_required",
                "采纳策略必须给出明确的人工采纳理由。",
            )
        if meta.get("status") != "draft":
            return (
                "strategy_draft_required",
                "只有 draft 或 validated 资产状态的策略可以进入本地采纳流程。",
            )
        if draft.baseline_strategy_id is not None:
            return (
                "strategy_adoption_unused_baseline",
                "采纳入口不会使用 baseline_strategy_id，请删除后重试。",
            )
        if (
            draft.strategy_type in {"limit", "pricing"}
            and draft.economics_inputs is None
        ):
            return (
                "strategy_adoption_economics_required",
                f"采纳 {draft.strategy_type} 策略需要完整 economics_inputs，"
                "以生成可审计的经济证据和类型化监控基线。",
            )
    elif draft.adoption_reason is not None:
        return (
            "strategy_request_unused_adoption_reason",
            "当前请求不是采纳操作，采纳理由不会被静默忽略。",
        )

    if draft.strategy_type not in {"approval", "reject"} and any(
        value is not None
        for value in (
            draft.objective,
            draft.max_bad_rate,
            draft.min_approval_rate,
            draft.profit,
        )
    ):
        return (
            "strategy_typed_business_contract_not_wired",
            f"{draft.strategy_type} 的目标、约束和经济参数需要类型专属 contract；"
            "当前不会忽略或套用审批口径。",
        )
    return None


def _latest_strategy_request_pending(conversation: list[dict]) -> dict | None:
    last_assistant = next(
        (
            message
            for message in reversed(conversation)
            if message.get("role") == "assistant"
        ),
        None,
    )
    if last_assistant is None:
        return None
    pending = (last_assistant.get("metadata") or {}).get(
        strategy_contracts_lane._STRATEGY_REQUEST_META_KEY
    )
    return pending if isinstance(pending, dict) else None


def _invalidate_pending_strategy_request(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    pending: dict,
) -> None:
    """Best-effort terminal transition for an obsolete opaque request ref."""

    try:
        PendingStrategyRequestRepository(runtime.settings.db_path).invalidate(
            task_id=task.id,
            request_id=str(pending.get("request_id") or ""),
            expected_payload_sha256=str(pending.get("payload_sha256") or ""),
        )
    except (
        PendingStrategyRequestConflictError,
        PendingStrategyRequestNotFoundError,
        ValueError,
    ):
        # The clarification path must remain safe under a concurrent confirm or
        # cancel. The winning transition is already audited by the repository.
        return


def _resume_strategy_after_nan_label_confirmation(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    state: dict,
) -> dict:
    if (
        shared_lane._active_plan(runtime.plan_repo, task.id) is not None
        or shared_lane.latest_open_gate(repo.list_agent_messages(task.id)) is not None
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_stale_confirmation",
            message="任务状态已变化，空标签处理确认已失效；请完成当前计划后重新发起。",
        )
    payload = state.get("draft")
    if not isinstance(payload, dict):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_invalidated",
            message="空标签确认缺少已校验策略口径，请重新描述策略请求。",
        )
    is_pool_impact = (
        payload.get("workflow")
        in strategy_contracts_lane._STRATEGY_POOL_MEASUREMENT_WORKFLOWS
    )
    is_sample_design = payload.get("workflow") in {
        "strategy_sample_design",
        "strategy_sample_design_v2",
    }
    expected_pool_binding = None
    if is_pool_impact:
        expected_pool_binding = state.get("pool_binding")
        if not isinstance(expected_pool_binding, Mapping):
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_pool_context_changed",
                message=(
                    "旧的空标签确认没有绑定 Strategy Pool revision/hash；"
                    "为避免误用当前 Pool，请重新发起影响测算。"
                ),
            )
        try:
            _pool, current_pool_binding = (
                strategy_evidence_lane._strategy_pool_impact_pool_binding(
                    runtime,
                    task,
                    str(expected_pool_binding.get("strategy_type") or ""),
                )
            )
        except StrategySetupError as exc:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_pool_context_changed",
                message=str(exc),
            )
        if dict(expected_pool_binding) != current_pool_binding:
            return responses_lane._strategy_request_clarification_response(
                repo,
                task,
                code="strategy_pool_context_changed",
                message=(
                    "Strategy Pool 在等待空标签确认期间已变化；旧确认未执行，"
                    "请基于当前 Pool 重新发起影响测算。"
                ),
            )
    try:
        preview = (
            strategy_sample_lane._strategy_pool_impact_dataset_preview(runtime, task)
            if is_pool_impact
            else (
                strategy_sample_lane._strategy_sample_design_dataset_preview(
                    runtime, task
                )
                if is_sample_design
                else strategy_evidence_lane._strategy_dataset_preview(runtime, task)
            )
        )
    except StrategySetupError as exc:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_required",
            message=str(exc),
        )
    expected_identity = state.get("dataset_identity")
    if (
        not isinstance(expected_identity, dict)
        or preview.identity != expected_identity
        or preview.dataset_id != state.get("dataset_id")
        or preview.target_col != state.get("target_col")
    ):
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_dataset_context_changed",
            message="策略样本或目标列已变化；空标签确认未执行，请重新描述策略请求。",
        )
    compilation = validate_strategy_request(
        payload,
        allowed_columns=strategy_evidence_lane._strategy_request_allowed_columns(
            preview
        ),
        target_col=preview.target_col,
        allow_legacy_replay=True,
    )
    if compilation.draft is None:
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code="strategy_request_invalidated",
            message=compilation.clarification or "策略口径重新校验失败，请重新描述。",
        )
    preflight = _strategy_request_preflight(runtime, task, compilation.draft)
    if preflight is not None:
        code, message = preflight
        return responses_lane._strategy_request_clarification_response(
            repo,
            task,
            code=code,
            message=message,
        )
    return _prepare_and_run_validated_strategy_request(
        runtime,
        repo,
        task,
        compilation.draft,
        preview=preview,
        auto_start=True,
        drop_nan_labels=True,
        expected_pool_binding=expected_pool_binding,
    )


def _strategy_request_preflight(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    draft: CompiledStrategyRequestDraft,
) -> tuple[str, str] | None:
    """Reject any compiled request whose trusted Workflow is not wired yet."""

    if isinstance(draft, StandardWorkflowRequestDraft):
        return _standard_workflow_request_preflight(runtime, task, draft)

    if draft.candidate_design is not None:
        if draft.operation != "develop" or draft.strategy_type not in {
            "limit",
            "pricing",
            "segmentation",
        }:
            return (
                "candidate_strategy_request_invalid",
                "确定性候选输入只允许用于额度、定价或分群策略开发。",
            )
        if any(
            value is not None
            for value in (
                draft.objective,
                draft.max_bad_rate,
                draft.min_approval_rate,
                draft.strategy_id,
                draft.adoption_reason,
                draft.profit,
            )
        ):
            return (
                "candidate_strategy_unused_fields",
                "候选开发只使用候选搜索空间、类型专属经济口径和可选同类型基线；"
                "目标、审批约束、策略 ID、预先采纳理由或审批利润口径不会被静默忽略。",
            )
        if draft.baseline_strategy_id:
            baseline = StrategyRepository(runtime.settings.db_path).get_strategy_meta(
                draft.baseline_strategy_id
            )
            if baseline is None or baseline.get("task_id") != task.id:
                return (
                    "strategy_baseline_not_owned_by_task",
                    "没有在当前任务中找到基线策略，不能跨任务对比。",
                )
            if baseline.get("strategy_type") != draft.strategy_type:
                return (
                    "strategy_baseline_type_mismatch",
                    "候选策略与基线策略类型不一致，不能生成同口径对比。",
                )
        return None

    if draft.strategy_spec is not None:
        if draft.strategy_id is not None:
            return (
                "strategy_request_conflicting_identity",
                "请求同时给了 strategy_spec 和 strategy_id；一个表示新规则草案、"
                "一个表示已有策略，请明确选择其一。",
            )
        if draft.adoption_reason is not None:
            return (
                "strategy_request_unused_adoption_reason",
                "当前请求不是采纳操作，采纳理由不会被静默忽略；请删除后重新确认。",
            )
        if draft.operation in {"develop", "apply"}:
            if any(
                value is not None
                for value in (
                    draft.objective,
                    draft.max_bad_rate,
                    draft.min_approval_rate,
                    draft.baseline_strategy_id,
                    draft.profit,
                    draft.economics_inputs,
                )
            ):
                operation_label = "构造" if draft.operation == "develop" else "应用"
                return (
                    "strategy_typed_operation_unused_fields",
                    f"直接{operation_label}类型化规则只使用 strategy_spec；目标、约束、"
                    "基线和经济参数不会被静默忽略，请删除这些字段或改为分析/回测。",
                )
            return None
        if draft.operation in typed_ui_lane._TYPED_EVALUATION_OPERATIONS:
            if draft.objective is not None:
                return (
                    "strategy_typed_evaluation_unused_objective",
                    "已有明确规则的分析/回测不会重新优化 objective；请删除 objective，"
                    "保留要检验的明确约束和经济参数。",
                )
            if draft.strategy_type not in {"approval", "reject"} and any(
                value is not None
                for value in (
                    draft.max_bad_rate,
                    draft.min_approval_rate,
                    draft.profit,
                )
            ):
                return (
                    "strategy_typed_business_contract_not_wired",
                    f"{draft.strategy_type} 不能套用审批通过率/坏率/利润约束；"
                    "请保留类型专属规则和经济参数。",
                )
            if draft.baseline_strategy_id:
                baseline = StrategyRepository(
                    runtime.settings.db_path
                ).get_strategy_meta(draft.baseline_strategy_id)
                if baseline is None or baseline.get("task_id") != task.id:
                    return (
                        "strategy_baseline_not_owned_by_task",
                        "没有在当前任务中找到基线策略，不能跨任务对比。",
                    )
                if baseline.get("strategy_type") != draft.strategy_type:
                    return (
                        "strategy_baseline_type_mismatch",
                        "新规则草案与基线策略类型不一致，不能生成同口径对比。",
                    )
            return None
        return (
            "strategy_operation_not_wired",
            f"已识别 {draft.operation} 请求，但该操作不能用类型化评估流程代替；"
            "当前不会静默执行成回测。",
        )
    if draft.operation in {
        *typed_ui_lane._STORED_EVALUATION_OPERATIONS,
        "apply",
        "report",
        "adopt",
    }:
        return _stored_strategy_request_preflight(runtime, task, draft)
    if draft.operation == "develop":
        if draft.strategy_id is not None or draft.adoption_reason is not None:
            return (
                "strategy_request_unused_fields",
                "新策略开发不会使用已有 strategy_id 或预先写入采纳理由，请删除这些字段。",
            )
        if draft.strategy_type not in {"approval", "reject"}:
            return (
                "strategy_typed_spec_required",
                f"{draft.strategy_type} 策略开发需要明确的类型化规则草案；"
                "请补充各规则的条件、动作和值。",
            )
        if draft.objective not in {"max_approval", "max_profit"}:
            return (
                "strategy_objective_required",
                "审批/拒绝策略开发还需要明确目标：在约束内尽量提高通过率，"
                "还是尽量提高收益。",
            )
        if draft.max_bad_rate is None and draft.min_approval_rate is None:
            return (
                "strategy_constraint_required",
                "请至少说明通过客群坏账率上限或通过率下限，平台不会代填经营约束。",
            )
        if draft.objective == "max_profit" and draft.profit is None:
            return (
                "strategy_profit_contract_required",
                "以收益为目标还需要完整的收益口径：EAD 列、PD 列，以及年利率、"
                "资金成本、损失率（LGD）、单笔运营成本和期限。",
            )
        return None
    if draft.operation == "mine_rules":
        if any(
            value is not None
            for value in (
                draft.objective,
                draft.max_bad_rate,
                draft.min_approval_rate,
                draft.baseline_strategy_id,
                draft.strategy_id,
                draft.adoption_reason,
                draft.profit,
                draft.economics_inputs,
            )
        ):
            return (
                "strategy_rule_request_unused_fields",
                "规则挖掘入口当前不会使用目标、约束、策略 ID 或利润字段；"
                "请删除这些字段，避免口径被静默忽略。",
            )
        if draft.strategy_type != "reject":
            return (
                "strategy_rule_type_required",
                "当前规则挖掘生成拒绝规则，请把策略类型明确为 reject。",
            )
        return None
    if draft.operation == "monitor":
        if any(
            value is not None
            for value in (
                draft.objective,
                draft.max_bad_rate,
                draft.min_approval_rate,
                draft.baseline_strategy_id,
                draft.adoption_reason,
                draft.profit,
                draft.economics_inputs,
            )
        ):
            return (
                "strategy_monitor_request_unused_fields",
                "监控入口只接受监控对象；目标、约束、基线、采纳理由和利润字段"
                "不会被静默忽略，请删除后重试。",
            )
        adopted = [
            meta
            for meta in StrategyRepository(runtime.settings.db_path).list_meta_for_task(
                task.id
            )
            if meta.get("asset_status") == ASSET_STATUS_ADOPTED_LOCAL
        ]
        if not adopted:
            return (
                "strategy_adopted_version_required",
                "当前任务没有本地已采纳策略，请先完成回测和人工采纳再启动监控。"
                "本地已采纳，不代表生产上线。",
            )
        selected = adopted[-1]
        if draft.strategy_id and draft.strategy_id != selected.get("id"):
            return (
                "strategy_monitor_target_mismatch",
                "当前监控入口只会执行任务内最新的本地已采纳策略；"
                "请求中的策略 ID 与其不一致。",
            )
        if draft.strategy_type != selected.get("strategy_type"):
            return (
                "strategy_monitor_type_mismatch",
                "请求中的策略类型与任务内最新的本地已采纳策略不一致，"
                "请重新确认监控对象。",
            )
        return None
    return (
        "strategy_operation_not_wired",
        f"已识别 {draft.operation} 请求，但对应受信任 Workflow 尚未接线；"
        "当前不会把它降级成其他策略操作。",
    )
