"""Strategy evidence for governed Agent turns."""

from __future__ import annotations

from marvis.packs.strategy.report_source_selection import (
    _strategy_report_read_runtime as _strategy_report_read_runtime,
    _strategy_report_artifact_window as _strategy_report_artifact_window,
    _strategy_report_current_pool_binding as _strategy_report_current_pool_binding,
    _strategy_report_latest_sample_binding as _strategy_report_latest_sample_binding,
    _strategy_report_sample_ref as _strategy_report_sample_ref,
    _strategy_report_latest_candidate_stability_binding as _strategy_report_latest_candidate_stability_binding,
    _strategy_report_latest_voting_search_binding as _strategy_report_latest_voting_search_binding,
    _strategy_report_voting_search_matches as _strategy_report_voting_search_matches,
    _strategy_report_latest_cross_search_binding as _strategy_report_latest_cross_search_binding,
    _strategy_report_cross_search_matches as _strategy_report_cross_search_matches,
    _strategy_report_latest_cross_rule_search_binding as _strategy_report_latest_cross_rule_search_binding,
    _strategy_report_latest_impact_cube_binding as _strategy_report_latest_impact_cube_binding,
    _strategy_report_latest_pool_stability_binding as _strategy_report_latest_pool_stability_binding,
    _strategy_report_latest_pool_impact_binding as _strategy_report_latest_pool_impact_binding,
    _strategy_report_optional_model_evidence as _strategy_report_optional_model_evidence,
    _strategy_report_optional_training_evidence as _strategy_report_optional_training_evidence,
    _strategy_report_training_ref as _strategy_report_training_ref,
    _strategy_report_sample_ref_from_registry as _strategy_report_sample_ref_from_registry,
    _strategy_report_optional_score_evidence as _strategy_report_optional_score_evidence,
    _strategy_report_identity as _strategy_report_identity,
)

from collections.abc import Mapping
from collections.abc import Sequence
from marvis.agent.strategy_request_compiler import CompiledStrategyRequestDraft
from marvis.agent.strategy_request_compiler import StandardWorkflowRequestDraft
from marvis.agent.strategy_request_compiler import StrategyRequestDraft
from marvis.agent.strategy_setup import StrategySetupError
from marvis.agent.strategy_setup import build_strategy_dataset_context
from marvis.agent.strategy_setup import preview_strategy_dataset_context
from marvis.agent.strategy_workflows import migrated_workflow_requirements
from marvis.data.labels import nan_label_mask
from marvis.domain import StrategyProfitInput
from marvis.domain import StrategyTaskInput
from marvis.domain import TaskRecord
from marvis.packs.strategy.dsl import strategy_spec_hash
from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.model_evidence_tools import (
    strategy_model_evidence_registry_snapshot_token,
)
from marvis.packs.strategy.sample_design_v2_tools import (
    SAMPLE_DESIGN_V2_BUNDLE_ARTIFACT_KIND,
)
from marvis.packs.strategy.sample_design_v2_tools import (
    SAMPLE_DESIGN_V2_MEMBERSHIP_ARTIFACT_KIND,
)
from marvis.repositories.strategy import StrategyRepository
from marvis.repositories.strategy_pool import StrategyCandidatePoolRepository
from marvis.repositories.strategy_pool import strategy_pool_snapshot_hash
from marvis.repositories.task_artifacts import TaskArtifactRepository
from types import SimpleNamespace
import hashlib
import json
import re
from . import contracts as contracts_lane
from . import data_context as data_context_lane
from . import strategy_contracts as strategy_contracts_lane


def _strategy_pool_impact_pool_binding(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    strategy_type: str,
) -> tuple[Mapping, dict[str, object]]:
    """Load one non-empty Pool and return its exact confirmation binding."""

    if strategy_type not in {"approval", "reject"}:
        raise StrategySetupError(
            "Strategy Pool 影响测算首个 V2 纵切只支持 approval/reject；"
            "其他策略类型需要后续类型专属口径。"
        )
    try:
        pool = StrategyCandidatePoolRepository(runtime.settings.db_path).get_current(
            task.id, strategy_type
        )
    except Exception as exc:
        raise StrategySetupError(
            "当前 Strategy Pool 状态无法通过完整性校验，不能执行影响测算。"
        ) from exc
    if pool is None:
        raise StrategySetupError(
            f"当前任务没有 {strategy_type} Strategy Pool，无法测算影响。"
        )
    if not _strategy_pool_entries(pool):
        raise StrategySetupError(
            f"当前 {strategy_type} Strategy Pool 为空；请先加入候选规则再测算影响。"
        )
    try:
        binding = {
            "strategy_type": strategy_type,
            "expected_pool_revision": int(pool["revision"]),
            "expected_pool_snapshot_hash": strategy_pool_snapshot_hash(pool),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise StrategySetupError(
            "当前 Strategy Pool revision/hash 绑定不完整，不能执行影响测算。"
        ) from exc
    return pool, binding


def _strategy_dsl_delivery_strategy_ref(
    snapshot: object,
    *,
    task_id: str,
) -> dict[str, object]:
    if not isinstance(snapshot, Mapping):
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_dsl_delivery_strategy_invalid",
            "策略缺少可认证的原子 snapshot，或不属于当前任务。",
        )
    try:
        strategy = snapshot["strategy"]
        metadata = snapshot["metadata"]
        spec_hash = snapshot["strategy_spec_hash"]
        strategy_id = str(metadata["id"])
        strategy_type = str(metadata["strategy_type"])
        version = metadata["version"]
        canonical_spec_hash = (
            strategy_spec_hash(strategy.spec)
            if getattr(strategy, "spec", None) is not None
            else None
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_dsl_delivery_strategy_invalid",
            "策略 snapshot 的 identity、type、version 或 spec hash 不完整。",
        ) from exc
    if (
        metadata.get("task_id") != task_id
        or getattr(strategy, "id", None) != strategy_id
        or getattr(strategy, "strategy_type", None) != strategy_type
        or strategy_type
        not in {"approval", "reject", "limit", "pricing", "segmentation"}
        or isinstance(version, bool)
        or not isinstance(version, int)
        or version < 1
        or not isinstance(spec_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", spec_hash) is None
        or canonical_spec_hash != spec_hash
    ):
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_dsl_delivery_strategy_invalid",
            "strategy_id 必须属于当前任务，并带有一致的五类 type、正版本和"
            " canonical Strategy DSL/spec hash；历史兼容行需先迁移。",
        )
    return {
        "strategy_id": strategy_id,
        "expected_strategy_type": strategy_type,
        "expected_version": version,
        "expected_spec_hash": spec_hash,
    }


def _strategy_impact_cube_partitions(
    inputs: Mapping,
    *,
    sample,
) -> list[str]:
    order = ("development", "validation", "oot")
    try:
        counts = sample.membership["header"]["counts"]
        approval_counts = counts["approval"]
        risk_counts = counts["risk"]
    except (KeyError, TypeError) as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_sample_invalid",
            "StrategySampleDesign V2 缺少 approval/risk 分区计数。",
        ) from exc
    for population_counts in (approval_counts, risk_counts):
        if not isinstance(population_counts, Mapping) or any(
            isinstance(population_counts.get(partition), bool)
            or not isinstance(population_counts.get(partition), int)
            or population_counts[partition] < 0
            for partition in order
        ):
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_sample_invalid",
                "StrategySampleDesign V2 的分区计数无效。",
            )

    requested = inputs.get("partitions")
    if requested is None:
        selected = [
            partition
            for partition in order
            if approval_counts[partition] > 0 and risk_counts[partition] > 0
        ]
    else:
        if not isinstance(requested, Sequence) or isinstance(
            requested, str | bytes | bytearray
        ):
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_partitions_invalid",
                "ImpactCube partitions 必须是明确的分区列表。",
            )
        requested_set = set(requested)
        if (
            not requested_set
            or len(requested_set) != len(requested)
            or not requested_set.issubset(order)
        ):
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_partitions_invalid",
                "ImpactCube 只接受不重复的 development、validation、oot 分区。",
            )
        selected = [partition for partition in order if partition in requested_set]
    empty = [
        partition
        for partition in selected
        if approval_counts[partition] == 0 or risk_counts[partition] == 0
    ]
    if not selected or empty:
        detail = "、".join(empty) if empty else "全部"
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_partition_empty",
            f"所选分区 {detail} 没有同时具备 approval 与 risk 总体；"
            "请调整样本设计或选择非空分区。",
        )
    return selected


def _strategy_impact_cube_dimensions(
    inputs: Mapping,
    *,
    sample,
) -> dict[str, str | None]:
    columns = tuple(sample.source_binding.columns)
    roles = dict(sample.source_binding.semantic_field_roles)
    provenance_request = sample.provenance.get("request")
    field_bindings = (
        provenance_request.get("field_bindings")
        if isinstance(provenance_request, Mapping)
        else None
    )
    if not isinstance(field_bindings, Mapping):
        field_bindings = {}

    def unique_role(role: str) -> str | None:
        matches = sorted(
            column
            for column, assigned in roles.items()
            if assigned == role and column in columns
        )
        if len(matches) > 1:
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_dimension_ambiguous",
                f"当前样本有多个 `{role}` 语义字段：{'、'.join(matches)}；"
                "请在请求中明确列名。",
            )
        return matches[0] if matches else None

    defaults = {
        "month_col": field_bindings.get("month_field") or unique_role("month"),
        "group_col": field_bindings.get("group_field"),
        "segment_col": unique_role("segment"),
    }
    result: dict[str, str | None] = {}
    used: set[str] = set()
    for field in ("month_col", "group_col", "segment_col"):
        explicit = inputs.get(field)
        selected = explicit if explicit is not None else defaults[field]
        if selected is not None and (
            not isinstance(selected, str) or selected not in columns
        ):
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_dimension_invalid",
                f"ImpactCube 维度 {field} 不在最新样本绑定的数据列中。",
            )
        if selected is not None and roles.get(selected) in {"id", "target"}:
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_dimension_sensitive",
                f"字段 `{selected}` 的语义角色是 {roles[selected]}，"
                "不能作为 ImpactCube 聚合维度。",
            )
        if selected is not None and selected in used:
            if explicit is not None:
                raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                    "strategy_impact_cube_dimension_duplicate",
                    "月份、分组和分群维度必须使用不同字段。",
                )
            selected = None
        result[field] = selected
        if selected is not None:
            used.add(selected)
    return result


def _strategy_impact_cube_economics(
    value: object,
    *,
    sample,
) -> dict[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_economics_invalid",
            "ImpactCube economics_inputs 必须是 typed column/scalar 映射。",
        )
    columns = set(sample.source_binding.columns)
    roles = dict(sample.source_binding.semantic_field_roles)
    result: dict[str, object] = {}
    for component, raw_binding in sorted(value.items()):
        if not isinstance(component, str) or not isinstance(raw_binding, Mapping):
            raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                "strategy_impact_cube_economics_invalid",
                "ImpactCube economics_inputs 组件或绑定结构无效。",
            )
        binding = dict(raw_binding)
        if binding.get("kind") == "column":
            column = binding.get("column")
            if (
                not isinstance(column, str)
                or column not in columns
                or roles.get(column) in {"id", "target"}
            ):
                raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
                    "strategy_impact_cube_economics_column_invalid",
                    f"经济参数 {component} 未绑定到当前样本中的非敏感业务列。",
                )
        result[component] = binding
    return result


def _strategy_impact_cube_current_strategy_ref(
    runtime: contracts_lane.DriverTurnRuntime,
    *,
    task_id: str,
    strategy_type: str,
    requested_id: object,
) -> dict[str, str] | None:
    if requested_id is None:
        return None
    if not isinstance(requested_id, str) or not requested_id:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_current_strategy_invalid",
            "当前策略比较需要完整 strategy_id。",
        )
    repository = StrategyRepository(runtime.settings.db_path)
    try:
        snapshot = repository.get_strategy_snapshot(requested_id)
    except Exception as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_current_strategy_invalid",
            "当前策略的 canonical StrategySpec 无法通过完整性校验。",
        ) from exc
    if snapshot is None:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_current_strategy_invalid",
            "current_strategy_id 必须属于当前任务、类型一致并带有完整 canonical "
            "StrategySpec；平台不会跨任务或跨类型比较。",
        )
    meta = snapshot["metadata"]
    strategy = snapshot["strategy"]
    spec_hash = snapshot["strategy_spec_hash"]
    if (
        strategy.spec is None
        or meta.get("task_id") != task_id
        or meta.get("strategy_type") != strategy_type
        or strategy.strategy_type != strategy_type
        or not isinstance(spec_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", spec_hash) is None
    ):
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_impact_cube_current_strategy_invalid",
            "current_strategy_id 必须属于当前任务、类型一致并带有完整 canonical "
            "StrategySpec；平台不会跨任务或跨类型比较。",
        )
    return {
        "strategy_id": requested_id,
        "expected_strategy_spec_hash": spec_hash,
    }


def _strategy_impact_cube_registry_token(
    artifacts: Sequence[Mapping],
    *,
    selected_artifact_ids: set[str],
) -> str:
    relevant = [
        {
            "id": item.get("id"),
            "kind": item.get("kind"),
            "content_hash": item.get("content_hash"),
            "origin_tool": item.get("origin_tool"),
            "provenance": item.get("provenance"),
        }
        for item in artifacts
        if item.get("id") in selected_artifact_ids
        or item.get("kind")
        in {
            SAMPLE_DESIGN_V2_MEMBERSHIP_ARTIFACT_KIND,
            SAMPLE_DESIGN_V2_BUNDLE_ARTIFACT_KIND,
        }
    ]
    return hashlib.sha256(
        json.dumps(
            relevant,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _strategy_v2_read_runtime(
    runtime: contracts_lane.DriverTurnRuntime,
) -> SimpleNamespace:
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    return SimpleNamespace(
        settings=runtime.settings,
        backend=backend,
        registry=registry,
        task_artifacts=TaskArtifactRepository(runtime.settings.db_path),
    )


def _strategy_v2_artifact_snapshot(
    read_runtime: SimpleNamespace,
    *,
    task_id: str,
) -> tuple[dict, ...]:
    """Read one deterministic registry snapshot or expose a governed error."""

    try:
        return tuple(read_runtime.task_artifacts.list_for_task(task_id))
    except strategy_contracts_lane._STRATEGY_V2_ARTIFACT_ERRORS as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_model_evidence_v2_registry_unavailable",
            "无法读取当前任务的 StrategySampleDesign V2 artifact registry。",
        ) from exc


def _strategy_v2_registry_token(artifacts: Sequence[Mapping]) -> str:
    """CAS token for evidence rows relevant to one ModelEvidence V2 plan."""

    try:
        return strategy_model_evidence_registry_snapshot_token(artifacts)
    except StrategyError as exc:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_model_evidence_v2_registry_unavailable",
            "Strategy ModelEvidence V2 registry snapshot 无法规范化。",
        ) from exc






def _strategy_report_requested_pool_type(
    source_message: Mapping | None,
) -> str | None:
    text = (
        str(source_message.get("content") or "")
        if isinstance(source_message, Mapping)
        else ""
    )
    masked = list(text)
    for match in strategy_contracts_lane._STRATEGY_REPORT_POOL_TITLE_RE.finditer(text):
        masked[match.start() : match.end()] = " " * (match.end() - match.start())
    command_text = "".join(masked)
    actions = tuple(
        strategy_contracts_lane._STRATEGY_REPORT_POOL_COMMAND_RE.finditer(command_text)
    )
    selected: list[str] = []
    negated: list[str] = []
    for (
        strategy_type,
        pattern,
    ) in strategy_contracts_lane._STRATEGY_REPORT_POOL_TYPE_PATTERNS.items():
        for match in pattern.finditer(command_text):
            prefix = command_text[max(0, match.start() - 40) : match.start()]
            if strategy_contracts_lane._STRATEGY_REPORT_POOL_TYPE_NEGATION_RE.search(
                prefix
            ):
                if strategy_type not in negated:
                    negated.append(strategy_type)
                continue
            clause_start = max(
                command_text.rfind(separator, 0, match.start())
                for separator in (
                    "，",
                    ",",
                    "；",
                    ";",
                    "。",
                    ".",
                    "！",
                    "!",
                    "？",
                    "?",
                    "\n",
                )
            )
            clause_end_candidates = [
                position
                for separator in (
                    "，",
                    ",",
                    "；",
                    ";",
                    "。",
                    ".",
                    "！",
                    "!",
                    "？",
                    "?",
                    "\n",
                )
                if (position := command_text.find(separator, match.end())) >= 0
            ]
            clause_end = (
                min(clause_end_candidates)
                if clause_end_candidates
                else len(command_text)
            )
            local_clause = command_text[clause_start + 1 : clause_end]
            if strategy_contracts_lane._STRATEGY_REPORT_POOL_HISTORY_RE.search(
                local_clause
            ):
                continue

            inside_creation = any(
                action.start() <= match.start() and match.end() <= action.end()
                for action in actions
            )
            explicitly_selected = (
                strategy_contracts_lane._STRATEGY_REPORT_POOL_SELECTOR_RE.search(prefix)
                is not None
                and _strategy_report_pool_selector_shares_command(
                    command_text,
                    mention_start=match.start(),
                    mention_end=match.end(),
                    actions=actions,
                )
            )
            if inside_creation or explicitly_selected:
                if strategy_type not in selected:
                    selected.append(strategy_type)
                break
    if len(selected) > 1:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_pool_type_ambiguous",
            "同一报告请求同时点名多个 Strategy Pool 类型；请只选择一种策略类型。",
        )
    if not selected and negated:
        raise strategy_contracts_lane._StrategyV2EvidenceSetupError(
            "strategy_report_bundle_v2_pool_type_required",
            "报告请求只排除了 Pool 类型，没有明确肯定选择要使用的"
            "审批/准入、拒绝、额度、定价或分群 Pool；平台不会绑定"
            "被否定的 Pool。",
        )
    return selected[0] if selected else None


def _strategy_report_pool_selector_shares_command(
    utterance: str,
    *,
    mention_start: int,
    mention_end: int,
    actions: Sequence[re.Match[str]],
) -> bool:
    sentence_start = max(
        utterance.rfind(separator, 0, mention_start)
        for separator in ("。", ".", "！", "!", "？", "?", "；", ";", "\n")
    )
    sentence_end_candidates = [
        position
        for separator in ("。", ".", "！", "!", "？", "?", "；", ";", "\n")
        if (position := utterance.find(separator, mention_end)) >= 0
    ]
    sentence_end = (
        min(sentence_end_candidates) if sentence_end_candidates else len(utterance)
    )
    return any(
        sentence_start < action.start() and action.end() <= sentence_end
        for action in actions
    )






































def _strategy_pool_impact_column(
    inputs: Mapping,
    *,
    field: str,
    role: str,
    columns: tuple[str, ...],
    field_roles: Mapping,
) -> str | None:
    """Prefer an explicit validated column, else require a unique semantic role."""

    explicit = inputs.get(field)
    if explicit is not None:
        if not isinstance(explicit, str) or explicit not in columns:
            raise StrategySetupError(f"影响测算显式字段 {field} 不在当前活动数据集中。")
        return explicit
    matches = [
        column
        for column, assigned_role in field_roles.items()
        if assigned_role == role and column in columns
    ]
    if len(matches) > 1:
        raise StrategySetupError(
            f"DataWorkspace 有多个 `{role}` 语义字段：{'、'.join(sorted(matches))}；"
            f"请在请求中明确指定 {field}，平台不会任意选择。"
        )
    return matches[0] if matches else None


def _strategy_pool_entries(pool: Mapping) -> list[Mapping]:
    entries = pool.get("entries")
    if not isinstance(entries, Sequence) or isinstance(
        entries, str | bytes | bytearray
    ):
        raise StrategySetupError("当前 Strategy Pool entries 无效。")
    if any(not isinstance(entry, Mapping) for entry in entries):
        raise StrategySetupError("当前 Strategy Pool entry 结构无效。")
    return list(entries)


def _strategy_pool_rule_id(pool: Mapping, identifier: str) -> str:
    matches = [
        entry
        for entry in _strategy_pool_entries(pool)
        if identifier in {str(entry.get("entry_id")), str(entry.get("rule_id"))}
    ]
    if len(matches) != 1:
        raise StrategySetupError(
            f"当前 Strategy Pool 中没有唯一匹配的 rule_id/entry_id：{identifier}。"
        )
    rule_id = matches[0].get("rule_id")
    if not isinstance(rule_id, str) or not rule_id:
        raise StrategySetupError("当前 Strategy Pool entry 缺少完整 rule_id。")
    return rule_id


def _strategy_pool_complete_rule_order(
    pool: Mapping,
    ordered_ids: object,
) -> list[str]:
    entries = _strategy_pool_entries(pool)
    if not isinstance(ordered_ids, Sequence) or isinstance(
        ordered_ids, str | bytes | bytearray
    ):
        raise StrategySetupError("Strategy Pool reorder 必须提供完整 ID 列表。")
    resolved = [_strategy_pool_rule_id(pool, str(item)) for item in ordered_ids]
    current_rule_ids = [str(entry.get("rule_id") or "") for entry in entries]
    if (
        len(resolved) != len(current_rule_ids)
        or len(set(resolved)) != len(resolved)
        or set(resolved) != set(current_rule_ids)
    ):
        raise StrategySetupError(
            "Strategy Pool reorder 必须提供当前全部 rule_id/entry_id 的完整、无重复排列；"
            "遗漏 ID 不会被解释为删除。"
        )
    return resolved


def _strategy_dataset_context(
    runtime: contracts_lane.DriverTurnRuntime,
    task: TaskRecord,
    *,
    require_target: bool = True,
):
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    return build_strategy_dataset_context(
        registry,
        backend,
        task.id,
        task.source_dir,
        target_col=getattr(task, "target_col", "") or None,
        require_target=require_target,
    )


def _strategy_dataset_preview(
    runtime: contracts_lane.DriverTurnRuntime, task: TaskRecord
):
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    return preview_strategy_dataset_context(
        registry,
        backend,
        task.id,
        task.source_dir,
        target_col=getattr(task, "target_col", "") or None,
    )


def _strategy_target_nan_stats(
    runtime: contracts_lane.DriverTurnRuntime, context
) -> tuple[int, int]:
    backend, registry = data_context_lane._modeling_data_runtime(runtime.settings)
    target_col = str(context.target_col or "").strip()
    if not target_col:
        raise StrategySetupError("当前策略操作需要明确的二元目标列。")
    path = registry.resolve_path(context.dataset_id)
    try:
        frame = backend.read_frame(path, columns=[target_col])
        mask = nan_label_mask(frame, target_col)
    except Exception as exc:
        raise StrategySetupError(
            f"目标列 `{target_col}` 必须只包含 0/1 和可显式处理的空标签。"
        ) from exc
    return int(len(frame)), int(mask.sum())


def _strategy_request_allowed_columns(preview) -> tuple[str, ...]:
    if preview is None:
        return ()
    # The observed target is evidence, never a deployable strategy feature or
    # an input to an LLM-authored profit contract.
    return tuple(column for column in preview.columns if column != preview.target_col)


def _strategy_request_requires_dataset(
    draft: CompiledStrategyRequestDraft,
) -> bool:
    if isinstance(draft, StandardWorkflowRequestDraft):
        migrated = migrated_workflow_requirements(
            draft.workflow,
            draft.workflow_inputs,
        )
        if migrated is not None:
            return migrated[0]
        if draft.workflow in {
            *strategy_contracts_lane._STRATEGY_POOL_WORKFLOWS,
            "strategy_project_context",
            "strategy_model_evidence_v2",
            "strategy_report_bundle_v2",
            "strategy_impact_cube",
            "strategy_pool_stability",
            "strategy_pool_apply",
            "strategy_pool_materialize",
            "strategy_pool_validation",
            "automatic_tree_leaf_materialization",
            "interactive_tree_split_search",
            "interactive_tree_auto_continuation",
            "interactive_tree_revision",
            "cross_matrix_cell_selection",
            "voting_candidate_search",
            "voting_candidate_build_from_search",
            "voting_candidate_build",
            "cross_matrix_candidate_search",
            "cross_matrix_candidate_build_from_search",
            "cross_rule_search",
            "cross_rule_candidate_build_from_search",
        }:
            return False
        return True
    return not (draft.strategy_spec is None and draft.operation == "report")


def _strategy_request_requires_target(
    draft: CompiledStrategyRequestDraft,
) -> bool:
    if isinstance(draft, StandardWorkflowRequestDraft):
        migrated = migrated_workflow_requirements(
            draft.workflow,
            draft.workflow_inputs,
        )
        if migrated is not None:
            return migrated[1]
        if draft.workflow == "strategy_project_context":
            return False
        return draft.workflow in {
            "strategy_sample_design",
            "strategy_sample_design_v2",
            "automatic_tree_candidate_build",
            "cross_matrix_analysis",
            "strategy_pool_impact",
        }
    if draft.operation in {"apply", "report", "monitor"}:
        return False
    if draft.operation == "develop" and draft.strategy_spec is not None:
        return False
    return True


def _strategy_request_requires_complete_labels(
    draft: CompiledStrategyRequestDraft,
) -> bool:
    """Whether execution would otherwise exclude missing supervision rows."""

    if isinstance(draft, StandardWorkflowRequestDraft):
        migrated = migrated_workflow_requirements(
            draft.workflow,
            draft.workflow_inputs,
        )
        if migrated is not None:
            return migrated[2]
        if draft.workflow == "strategy_project_context":
            return False
        return draft.workflow in {
            "strategy_sample_design",
            "strategy_sample_design_v2",
            "automatic_tree_candidate_build",
            "cross_matrix_analysis",
            "strategy_pool_impact",
        }
    if draft.operation in {"apply", "report", "monitor"}:
        return False
    if draft.operation == "develop" and draft.strategy_spec is not None:
        return False
    return True


def _strategy_slots_with_drop_nan(slots: dict, confirmed: bool) -> dict:
    if not confirmed:
        return slots
    return {**slots, "drop_nan_labels": True}


def _strategy_contract_from_draft(draft: StrategyRequestDraft) -> StrategyTaskInput:
    profit = None
    if draft.profit is not None:
        profit = StrategyProfitInput(**dict(draft.profit))
    return StrategyTaskInput(
        strategy_type=draft.strategy_type,
        objective=draft.objective or "",
        max_bad_rate=draft.max_bad_rate,
        min_approval_rate=draft.min_approval_rate,
        baseline_strategy_id=draft.baseline_strategy_id,
        profit=profit,
    )


def _strategy_request_success_criteria(
    draft: StrategyRequestDraft,
) -> list[dict] | None:
    if draft.strategy_type not in {"approval", "reject"}:
        return None
    criteria: list[dict] = []
    if draft.max_bad_rate is not None:
        criteria.append({"metric": "approved_bad_rate", "max": draft.max_bad_rate})
    if draft.min_approval_rate is not None:
        criteria.append({"metric": "approval_rate", "min": draft.min_approval_rate})
    return criteria or None
