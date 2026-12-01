"""Semantic for governed Agent turns."""

from __future__ import annotations

from dataclasses import asdict
from marvis.agent.risk_analysis_setup import (
    PROFITABILITY,
    STANDARD_VINTAGE,
    VTG_TERMINAL,
    latest_risk_analysis_intake,
)
from marvis.agent.semantic_diagnostics import sanitize_diagnostics
from marvis.agent.semantic_intent import INTENT_ADHOC_CONFIRM
from marvis.agent.semantic_intent import INTENT_ADHOC_QUERY
from marvis.agent.semantic_intent import INTENT_ADHOC_REJECT
from marvis.agent.semantic_intent import INTENT_ADHOC_REVISE
from marvis.agent.semantic_intent import INTENT_CURRENT_WORKFLOW
from marvis.agent.semantic_intent import INTENT_DATASET_ANALYSIS
from marvis.agent.semantic_intent import INTENT_DATASET_EXPORT
from marvis.agent.semantic_intent import INTENT_DATASET_JOIN
from marvis.agent.semantic_intent import INTENT_DATASET_TRANSFORM
from marvis.agent.semantic_intent import INTENT_NONE
from marvis.agent.semantic_intent import INTENT_RISK_PROFITABILITY
from marvis.agent.semantic_intent import INTENT_RISK_STANDARD_VINTAGE
from marvis.agent.semantic_intent import INTENT_RISK_VTG_TERMINAL
from marvis.agent.semantic_intent import INTENT_STRATEGY_SAMPLE_BINDING
from marvis.agent.semantic_intent import INTENT_STRATEGY_WORKFLOW
from marvis.agent.semantic_intent import INTENT_MONITORING_SCHEDULE
from marvis.agent.semantic_intent import INTENT_MODEL_DIAGNOSTIC
from marvis.agent.semantic_intent import INTENT_FEATURE_FACTORY
from marvis.agent.semantic_intent import INTENT_FEATURE_PREPROCESSING
from marvis.agent.semantic_intent import INTENT_POST_LOAN, INTENT_FEATURE_DIAGNOSTIC
from marvis.agent.semantic_intent import INTENT_REJECT_INFERENCE, INTENT_CALIBRATION
from marvis.agent.semantic_intent import INTENT_BAD_DEFINITION
from marvis.agent.semantic_intent import INTENT_SQL_QUERY
from marvis.agent.strategy_setup import preview_strategy_dataset_context
from marvis.data.workspace import data_semantic_mapping_hash
from marvis.domain import TASK_TYPE_DATA_JOIN
from marvis.domain import TASK_TYPE_FEATURE_ANALYSIS
from marvis.domain import TASK_TYPE_MODELING
from marvis.domain import TASK_TYPE_STRATEGY
from marvis.domain import TASK_TYPE_VINTAGE
from marvis.domain import TaskRecord
from marvis.files import scan_data_workflow_dir
from marvis.orchestrator.contracts import plan_fingerprint
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.tasks import TaskRepository
from pathlib import Path
import hashlib
import json
import logging
import re
from . import adhoc as adhoc_lane
from . import c1_state as c1_state_lane
from . import contracts as contracts_lane
from . import data_context as data_context_lane
from . import shared as shared_lane

logger = logging.getLogger(__name__)


def _semantic_intent_clarification_response(
    repo: TaskRepository,
    task: TaskRecord,
    *,
    user_text: str,
    reason: str,
    pending_adhoc: dict | None = None,
    diagnostics: dict | None = None,
    about_results: bool = False,
) -> dict:
    """Persist a fail-closed Agent turn without changing workflow state.

    ``about_results`` marks a question on a task whose plan already finished;
    the reply then says where the answer lives and how to ask for new
    analysis instead of listing workflow names.  The router's own rationale
    stays in metadata only.
    """

    safe_diagnostics = sanitize_diagnostics(diagnostics)
    repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=user_text,
        metadata={"intent": "semantic_intent"},
    )
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content=(
            (
                "我还不能安全确定你是要执行、取消还是修改这份问数口径，"
                "因此没有执行工具，原口径仍等待确认。请直接说明要执行、取消，"
                "或给出新的分组、指标和筛选条件。"
            )
            if pending_adhoc is not None
            else (
                "这是对已有结果的提问，我没有创建计划，也没有重新计算。"
                "已算出的指标都在上方的结果卡里；这个问题我没法只凭这些结果直接回答。"
                "如果需要新的分析，请直接说要做什么（例如“按产品拆开再算一次”），"
                "我会先给出计划，再请你确认。"
            )
            if about_results
            else "请先单独发送要切换到的分析，再说明参数修改或其他操作。"
            if (safe_diagnostics or {}).get("failure_code") == "semantic_intent_switch_with_changes"
            else (
                "我还不能安全确定这句话要进入哪条流程，因此没有创建计划、"
                "执行工具或改变当前状态。请直接说明要继续当前步骤，还是要做风险收益、"
                "Vintage/VTG、策略、数据处理、导出或问数。"
            )
        ),
        metadata={
            "intent": "semantic_intent",
            "kind": "clarification",
            "code": "semantic_intent_clarification",
            "reason": reason,
            **({"semantic_diagnostics": safe_diagnostics} if safe_diagnostics else {}),
            **(
                {adhoc_lane._ADHOC_SPEC_META_KEY: dict(pending_adhoc)}
                if pending_adhoc is not None
                else {}
            ),
        },
    )
    return {
        "task_id": task.id,
        "status": "clarification_required",
        "code": "semantic_intent_clarification",
        "messages": repo.list_agent_messages(task.id),
    }


_RESULT_QUESTION_RE = re.compile(
    r"[?？]|哪个|哪一|哪批|哪些|什么|为什么|为何|多少|第几|几期|是否|是不是|吗|呢|怎么样|如何"
)
_VINTAGE_RESULT_TOPIC_RE = re.compile(
    r"最差|最好|最高|最低|最坏|最大|最小|质量|坏账|坏率|参考\s*MOB|MOB|mob|账龄|趋势|恶化|变差|改善|变好|批次|cohort|放款",
)
_VINTAGE_TREND_WORDS = {
    "deteriorating": "在变差：最新一批在参考 MOB 的坏账率高于最早一批",
    "improving": "在变好：最新一批在参考 MOB 的坏账率低于最早一批",
    "stable": "基本持平：最新一批与最早一批在参考 MOB 的坏账率相同",
}


def _looks_like_question(text: str | None) -> bool:
    return bool(_RESULT_QUESTION_RE.search(str(text or "")))


def _latest_finished_plan(runtime: contracts_lane.DriverTurnRuntime, task: TaskRecord):
    """The task's latest plan when it finished and nothing newer is running."""

    plans = list(runtime.plan_repo.list_plans_for_task(task.id))
    if not plans:
        return None
    latest = plans[-1]
    status = getattr(latest.status, "value", latest.status)
    return latest if status == "done" else None


def _task_has_finished_results(
    runtime: contracts_lane.DriverTurnRuntime, task: TaskRecord
) -> bool:
    try:
        return _latest_finished_plan(runtime, task) is not None
    except Exception:  # noqa: BLE001 - a copy hint must never break the turn
        return False


def _maybe_answer_result_question(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
    *,
    text: str,
    conversation: list[dict],
) -> dict | None:
    """Answer a question about finished results from platform outputs only.

    Read-only: no plan, no Tool, no LLM.  Every number is copied from the
    stored step output; anything the output cannot answer falls through to
    normal routing.
    """

    raw = str(text or "").strip()
    if not raw or not _looks_like_question(raw):
        return None
    if (
        shared_lane._active_plan(runtime.plan_repo, task.id) is not None
        or shared_lane.latest_open_gate(conversation) is not None
        or adhoc_lane._latest_adhoc_pending(conversation) is not None
    ):
        return None
    try:
        plan = _latest_finished_plan(runtime, task)
    except Exception as exc:  # unreadable history is not an answer
        logger.debug("finished_plan_lookup_failed error_type=%s", type(exc).__name__)
        return None
    if plan is None:
        return None
    answer = None
    for step in plan.steps:
        tool = getattr(getattr(step, "tool_ref", None), "tool", None)
        if tool != "vintage_curve" or not _VINTAGE_RESULT_TOPIC_RE.search(raw):
            continue
        try:
            output = runtime.plan_repo.load_bound_step_output(step.id)
        except Exception as exc:  # no bound output, no answer
            logger.debug("bound_history_output_unavailable error_type=%s", type(exc).__name__)
            continue
        answer = _vintage_result_answer(output, step.inputs or {})
        if answer is not None:
            source_step_id = step.id
            break
    if answer is None:
        return None
    repo.add_agent_message(
        task.id,
        role="user",
        stage="chat",
        content=raw,
        metadata={"intent": "result_question"},
    )
    repo.add_agent_message(
        task.id,
        role="assistant",
        stage="chat",
        content=answer,
        metadata={
            "intent": "result_answer",
            "kind": "result_answer",
            "read_only": True,
            "plan_id": plan.id,
            "source_step_id": source_step_id,
        },
    )
    return {
        "task_id": task.id,
        "status": "ok",
        "messages": repo.list_agent_messages(task.id),
    }


def _vintage_result_answer(output: object, inputs: dict) -> str | None:
    if not isinstance(output, dict):
        return None
    summary = output.get("summary") if isinstance(output.get("summary"), dict) else {}
    at_ref = summary.get("at_ref") if isinstance(summary.get("at_ref"), dict) else {}
    rates = {
        str(cohort): float(value)
        for cohort, value in at_ref.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    if not rates:
        return None
    try:
        ref_mob = int(inputs.get("ref_mob") or 6)
    except (TypeError, ValueError):
        return None
    mob_axis = [
        int(item)
        for item in output.get("mob_axis") or []
        if isinstance(item, (int, float)) and not isinstance(item, bool)
    ]
    snapshot = output.get("label_semantics") == "snapshot"
    measure = "坏账率" if snapshot else "累计坏账率"
    worst_rate = max(rates.values())
    best_rate = min(rates.values())
    worst = [cohort for cohort, rate in rates.items() if rate == worst_rate]
    best = [cohort for cohort, rate in rates.items() if rate == best_rate]
    numbering = "（数据里 MOB 从 0 开始编号）" if mob_axis and min(mob_axis) == 0 else ""
    lines = [
        "按平台已算出的 Vintage 结果回答（只读取已有结果，没有重新计算）：",
        f"- 参考 MOB 是 MOB{ref_mob}{numbering}：各批次都取账龄 MOB{ref_mob} 时的{measure}"
        "来比，避免把表现期还短的新批次误看成更好。",
        f"- 资产质量最差：{'、'.join(worst)}，MOB{ref_mob} {measure} {_pct(worst_rate)}；"
        f"最好：{'、'.join(best)}，{_pct(best_rate)}。",
        "- 各批次 MOB"
        + str(ref_mob)
        + "："
        + "、".join(f"{cohort} {_pct(rate)}" for cohort, rate in rates.items())
        + "。",
    ]
    cohorts = [str(item) for item in output.get("cohorts") or []]
    immature = [cohort for cohort in cohorts if cohort not in rates]
    if immature:
        lines.append(
            f"- 还没到 MOB{ref_mob} 的批次没有参与比较：{'、'.join(immature)}。"
        )
    trend = _VINTAGE_TREND_WORDS.get(str(summary.get("trend") or ""))
    if trend and len(rates) >= 2:
        lines.append(f"- 整体趋势{trend}。")
    return "\n".join(lines)


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _semantic_intent_state_snapshot(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
) -> str:
    """Hash every mutable identity that can change a top-level route's target.

    Agent messages and the active plan describe the conversational state, but
    current-data routes also depend on the live task row, DataWorkspace CAS
    revision, registered dataset identities, and pre-C1 source materials.
    Keeping all five surfaces in one digest makes an LLM decision disposable
    when any of them changes while the two independent semantic passes are in
    flight.

    ``DataWorkspaceRepository.get_or_default`` authenticates the active dataset
    owner/content hash against the dataset row before returning.  Dataset rows
    are included as well so a role, target, source identity, profile, or hash
    change that does not advance the workspace revision still invalidates the
    route.
    """

    conversation = repo.list_agent_messages(task.id)
    active = shared_lane._active_plan(runtime.plan_repo, task.id)
    live_task = repo.get_task(task.id)
    workspace = DataWorkspaceRepository(runtime.settings.db_path).get_or_default(
        task.id
    )
    datasets = DatasetRepository(runtime.settings.db_path).list_datasets(task.id)
    payload = {
        "task": asdict(live_task),
        "messages": [
            {
                "id": message.get("id"),
                "role": message.get("role"),
                "stage": message.get("stage"),
                "metadata": message.get("metadata") or {},
            }
            for message in conversation
        ],
        "active_plan": (
            None
            if active is None
            else {
                "id": active.id,
                "status": getattr(active.status, "value", active.status),
                "fingerprint": plan_fingerprint(active),
            }
        ),
        "data_workspace": {
            "schema_version": workspace.schema_version,
            "revision": workspace.revision,
            "active_dataset_id": workspace.active_dataset_id,
            "active_dataset_content_hash": workspace.active_dataset_content_hash,
            "analysis_generation": workspace.analysis_generation,
            "page": workspace.page,
            "selected_field": workspace.selected_field,
            "semantic_mapping_hash": data_semantic_mapping_hash(
                workspace.semantic_mapping
            ),
            "updated_at": workspace.updated_at,
        },
        "datasets": [
            asdict(dataset) for dataset in sorted(datasets, key=lambda item: item.id)
        ],
        "source_materials": _semantic_workflow_source_materials(live_task),
        "model_diagnostic_sources": _semantic_model_diagnostic_sources(runtime, live_task),
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _semantic_model_diagnostic_sources(runtime, task):
    if task.task_type != TASK_TYPE_MODELING:
        return []
    from marvis.repositories.modeling import ModelingRepository
    repo = ModelingRepository(runtime.settings.db_path)
    return [{"experiment": asdict(experiment),
             "artifact": asdict(artifact) if (artifact := repo.get_model_artifact(experiment.artifact_id)) else None}
            for experiment in repo.list_experiments(task.id) if experiment.artifact_id]


def _semantic_workflow_source_materials(task: TaskRecord) -> list[dict[str, object]]:
    """Describe unregistered workflow inputs for TOCTOU invalidation.

    Before C1/setup, JOIN, Feature, and Modeling source tables are not dataset
    rows yet.  A text decision must be discarded if those materials change while
    the LLM is in flight.  Small inputs carry their content hash from
    ``scan_data_workflow_dir``; larger inputs retain path, size, and filesystem
    timestamps and are authenticated by the workflow setup before any plan runs.
    """

    if (
        task.task_type
        not in {
            TASK_TYPE_DATA_JOIN,
            TASK_TYPE_FEATURE_ANALYSIS,
            TASK_TYPE_MODELING,
            TASK_TYPE_STRATEGY,
        }
        or not str(task.source_dir or "").strip()
    ):
        return []
    source_dir = Path(task.source_dir).resolve()
    materials: list[dict[str, object]] = []
    for artifact in scan_data_workflow_dir(source_dir):
        path = Path(artifact.path).resolve()
        relative_path = path.relative_to(source_dir).as_posix()
        stat = path.stat()
        materials.append(
            {
                "relative_path": relative_path,
                "suffix": path.suffix.lower(),
                "size_bytes": int(stat.st_size),
                "sha256": artifact.sha256,
                "mtime_ns": int(stat.st_mtime_ns),
                "ctime_ns": int(stat.st_ctime_ns),
            }
        )
    return materials


def _semantic_join_material_context(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
) -> dict[str, object]:
    source_materials = _semantic_workflow_source_materials(task)
    source_names = [str(item["relative_path"]) for item in source_materials]
    registered = [
        dataset
        for dataset in DatasetRepository(runtime.settings.db_path).list_datasets(
            task.id
        )
        if str(dataset.role) in {"sample", "feature"}
    ]
    registered_names = [Path(dataset.source_path).name for dataset in registered]
    # Source names are the clearest initial context.  Once C1 has registered
    # more authenticated tables than remain in the source folder, those rows
    # are the available materials and must keep a continued JOIN route open.
    names = (
        registered_names if len(registered_names) > len(source_names) else source_names
    )
    return {
        "current_workflow": INTENT_DATASET_JOIN,
        "required_join_table_count": 2,
        "available_join_table_count": len(names),
        "available_join_tables": names,
    }


def _semantic_strategy_sample_binding_context(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
) -> dict[str, object]:
    """Expose one read-only, deterministic strategy binding candidate.

    The LLM decides whether the utterance authorizes this bounded operation.
    File and target identity remain platform facts: the route is unavailable
    unless the task has exactly one material and the read-only strategy setup
    can resolve exactly one target candidate without using the task's possibly
    stale ``target_col`` default.
    """

    source_materials = _semantic_workflow_source_materials(task)
    source_names = [str(item["relative_path"]) for item in source_materials]
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    registered = [
        dataset
        for dataset in registry.list_for_task(task.id)
        if str(dataset.task_id) == task.id
        and dataset.role in {"sample", "strategy_sample"}
    ]
    registered_names: list[str] = []
    for dataset in registered:
        identity = registry.source_identity(dataset.id)
        registered_names.append(
            str((identity or {}).get("original_name") or Path(dataset.source_path).name)
        )
    names = source_names if source_names else registered_names
    workspace = DataWorkspaceRepository(runtime.settings.db_path).get_or_default(
        task.id
    )
    target_candidate: str | None = None
    preview_name: str | None = None
    if len(names) == 1 and workspace.active_dataset_id is None:
        preview = preview_strategy_dataset_context(
            registry,
            backend,
            task.id,
            task.source_dir,
            target_col=None,
        )
        preview_name = str(preview.dataset_name)
        target_candidate = str(preview.target_col or "").strip() or None
    preview_matches_unique_material = (
        len(names) == 1
        and preview_name is not None
        and (preview_name == names[0] or preview_name == Path(names[0]).name)
    )
    available = (
        len(names) == 1
        and preview_matches_unique_material
        and target_candidate is not None
        and workspace.active_dataset_id is None
    )
    return {
        "current_workflow": "strategy",
        "strategy_sample_binding_scope": (
            "authenticated_data_workspace_only_no_strategy_plan"
        ),
        "available_strategy_samples": names,
        "available_strategy_sample_count": len(names),
        "strategy_sample_target_candidate": (target_candidate if available else None),
        "strategy_sample_binding_available": available,
    }


def _semantic_intent_route_contract(
    runtime: contracts_lane.DriverTurnRuntime,
    repo: TaskRepository,
    task: TaskRecord,
) -> tuple[dict[str, object], tuple[str, ...], dict | None]:
    conversation = repo.list_agent_messages(task.id)
    pending_adhoc = adhoc_lane._latest_adhoc_pending(conversation)
    if pending_adhoc is not None:
        return (
            {"pending": "adhoc_query"},
            (
                INTENT_ADHOC_CONFIRM,
                INTENT_ADHOC_REJECT,
                INTENT_ADHOC_REVISE,
                INTENT_NONE,
            ),
            pending_adhoc,
        )

    risk_state = (
        latest_risk_analysis_intake(conversation)
        if task.task_type == TASK_TYPE_VINTAGE
        else None
    )
    risk_phase = str((risk_state or {}).get("phase") or "")
    if task.task_type == TASK_TYPE_VINTAGE and risk_phase != "ready":
        context = {"risk_setup_phase": risk_phase or "ask_goal"}
        analysis_kind = (risk_state or {}).get("analysis_kind")
        if risk_phase in {"request_materials", "await_materials"} and (
            isinstance(analysis_kind, str)
            and analysis_kind in {VTG_TERMINAL, PROFITABILITY, STANDARD_VINTAGE}
        ):
            context["analysis_kind"] = analysis_kind
            context["pending_question"] = (
                "平台正在等待用户确认材料已上传，并补充样本范围和字段口径；"
                "回答用于检查材料并准备已选分析。后续执行仍受原流程校验与确认门约束。"
            )
            semantics = (risk_state or {}).get("label_semantics")
            if analysis_kind == STANDARD_VINTAGE and semantics in (
                "incremental",
                "snapshot",
            ):
                context["label_semantics"] = semantics
        return (
            context,
            (
                INTENT_RISK_PROFITABILITY,
                INTENT_RISK_VTG_TERMINAL,
                INTENT_RISK_STANDARD_VINTAGE,
                INTENT_CURRENT_WORKFLOW,
                INTENT_FEATURE_FACTORY,
                INTENT_NONE,
            ),
            None,
        )

    allowed = [
        INTENT_ADHOC_QUERY,
        INTENT_DATASET_TRANSFORM,
        INTENT_DATASET_EXPORT,
        INTENT_DATASET_ANALYSIS,
        INTENT_CURRENT_WORKFLOW,
    ]
    context = {
        "risk_setup_phase": risk_phase,
        "has_ready_dataset": adhoc_lane._has_adhoc_dataset(
            runtime.settings,
            task.id,
        ),
    }
    if task.task_type == TASK_TYPE_DATA_JOIN:
        join_context = _semantic_join_material_context(runtime, task)
        join_context["join_exploration_phase"] = (
            "role_target_confirmation"
            if c1_state_lane._latest_c1_state(conversation) is not None
            else "role_discovery"
        )
        context.update(join_context)
        if int(join_context["available_join_table_count"]) >= int(
            join_context["required_join_table_count"]
        ):
            allowed.append(INTENT_DATASET_JOIN)
    if task.task_type == TASK_TYPE_STRATEGY:
        strategy_binding_context = _semantic_strategy_sample_binding_context(
            runtime,
            task,
        )
        context.update(strategy_binding_context)
        if bool(strategy_binding_context["strategy_sample_binding_available"]):
            allowed.append(INTENT_STRATEGY_SAMPLE_BINDING)
        allowed.append(INTENT_STRATEGY_WORKFLOW)
    if task.task_type == TASK_TYPE_MODELING:
        from marvis.repositories.modeling import ModelingRepository
        experiments = ModelingRepository(runtime.settings.db_path).list_experiments(task.id)
        context["available_model_diagnostic_experiment_count"] = sum(
            bool(item.artifact_id) for item in experiments
        )
        if context["available_model_diagnostic_experiment_count"]:
            allowed.append(INTENT_MODEL_DIAGNOSTIC)
    if task.task_type == TASK_TYPE_VINTAGE:
        allowed.extend(
            (
                INTENT_RISK_PROFITABILITY,
                INTENT_RISK_VTG_TERMINAL,
                INTENT_RISK_STANDARD_VINTAGE,
            )
        )
    if task.task_type == TASK_TYPE_STRATEGY:
        allowed.append(INTENT_POST_LOAN)
    allowed.extend(_conversation_action_intents(runtime, task))
    from marvis.agent.bad_definition_setup import BAD_DEFINITION_TASK_TYPES
    if task.task_type in BAD_DEFINITION_TASK_TYPES:
        allowed.append(INTENT_BAD_DEFINITION)
    if task.task_type == TASK_TYPE_MODELING:
        allowed.append(INTENT_REJECT_INFERENCE)
        allowed.append(INTENT_CALIBRATION)
    from marvis.agent.feature_factory_setup import FEATURE_FACTORY_TASK_TYPES
    from marvis.agent.feature_preprocessing_setup import PREPROCESSING_TASK_TYPES
    from marvis.agent.feature_diagnostic_setup import FEATURE_DIAGNOSTIC_TASK_TYPES
    if task.task_type in PREPROCESSING_TASK_TYPES:
        allowed.append(INTENT_FEATURE_PREPROCESSING)
    if task.task_type in FEATURE_DIAGNOSTIC_TASK_TYPES:
        allowed.append(INTENT_FEATURE_DIAGNOSTIC)
    if task.task_type in FEATURE_FACTORY_TASK_TYPES:
        # Missing sources/roles are an intake clarification, never inferred
        # facts or permission to execute. The two-pass intent check still owns
        # the natural-language route and the signed proposal owns execution.
        allowed.append(INTENT_FEATURE_FACTORY)
    allowed.append(INTENT_NONE)
    return (context, tuple(allowed), None)


def _conversation_action_intents(runtime, task: TaskRecord) -> tuple[str, ...]:
    """D-6/D-8: draft-only intents, offered only when their inputs exist."""
    from marvis.agent.conversation_sql import ready_sql_sources
    from marvis.operations.conversation_schedule import schedule_form_options

    if getattr(runtime, "settings", None) is None:
        return ()
    intents = []
    principal = getattr(getattr(runtime, "local_principal", None), "id", None)
    if principal and ready_sql_sources(runtime.settings, str(principal)):
        intents.append(INTENT_SQL_QUERY)
    try:
        options = schedule_form_options(runtime.settings, task.id)
    except Exception:  # noqa: BLE001 - unreadable choices offer no schedule form
        options = {"targets": [], "datasets": []}
    if options["targets"] and options["datasets"]:
        intents.append(INTENT_MONITORING_SCHEDULE)
    return tuple(intents)
