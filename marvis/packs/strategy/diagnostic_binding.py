"""Task, byte and target binding for reviewed diagnostic workflows."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json

from marvis.data.workspace import data_semantic_mapping_to_dict
from marvis.packs.strategy.errors import StrategyError
from marvis.repositories.tasks import TaskRepository
from marvis.repositories.data_workspace import DataWorkspaceRepository


DIAGNOSTIC_BINDING_SCHEMA_VERSION = "strategy-diagnostic-binding.v1"


def diagnostic_input_digest(inputs: Mapping) -> str:
    payload = {key: value for key, value in inputs.items() if key != "diagnostic_binding"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def diagnostic_workspace_digest(db_path, task_id: str) -> str:
    snapshot = DataWorkspaceRepository(db_path).get_or_default(task_id)
    return diagnostic_input_digest({
        "active_dataset_id": snapshot.active_dataset_id,
        "active_dataset_content_hash": snapshot.active_dataset_content_hash,
        "analysis_generation": snapshot.analysis_generation,
        "semantic_mapping": data_semantic_mapping_to_dict(snapshot.semantic_mapping),
    })


def diagnostic_dataset_columns(workflow: str, inputs: Mapping) -> dict[str, list[str]]:
    if workflow == "diagnose_time_leakage":
        columns = [*inputs["feature_cols"], *dict(inputs.get("feature_time_cols") or {}).values(),
                   inputs.get("observation_time_col"), inputs.get("label_window_start_col"),
                   inputs.get("label_window_end_col")]
        datasets = [inputs["dataset_id"]]
    elif workflow == "diagnose_selection_bias":
        columns = [*inputs["columns"], inputs["target"]]
        datasets = [inputs["approval_dataset_id"], inputs["risk_dataset_id"]]
    elif workflow == "segment_disparity_evidence":
        columns = [inputs["segment_col"], inputs["action_col"], inputs["target_col"],
                   inputs.get("reason_code_col")]
        datasets = [inputs["dataset_id"]]
    else:
        raise StrategyError("unsupported diagnostic workflow")
    return {str(dataset_id): list(dict.fromkeys(value for value in columns if value))
            for dataset_id in datasets}


def prepare_diagnostic_binding(
    registry, task, workflow: str, inputs: dict, declarations: dict, *, workspace_sha256: str,
) -> dict:
    """Resolve only exact task-owned registered references; never pick a table."""
    requested_target = inputs.get("target") or inputs.get("target_col")
    task_target = str(task.target_col or "").strip() or None
    if requested_target and requested_target != task_target:
        raise StrategyError("诊断目标列与任务已确认 target_col 不一致，请先确认任务目标列。")
    if workflow == "diagnose_selection_bias" and inputs["target_bad_value"] != 1:
        raise StrategyError("当前标准诊断使用任务 0/1 标签口径，请明确 target_bad_value=1。")
    datasets = []
    for dataset_id, columns in diagnostic_dataset_columns(workflow, inputs).items():
        dataset = registry.get(dataset_id)
        if dataset.task_id != task.id:
            raise StrategyError("诊断数据不属于当前任务，不能读取。")
        bound = registry.authenticate_dataset_binding(
            dataset_id, expected_task_id=task.id, expected_content_hash=dataset.content_hash,
        )
        missing = set(columns) - set(registry.authenticated_binding_column_names(bound))
        if missing:
            raise StrategyError("诊断数据缺少字段：" + "、".join(sorted(missing)))
        if requested_target:
            value_columns = [requested_target]
            if workflow == "segment_disparity_evidence":
                value_columns.append(inputs["action_col"])
            frame = registry.read_authenticated_binding_snapshot(bound, columns=value_columns)
            validate_bound_target(frame, requested_target, bound=True)
            if workflow == "segment_disparity_evidence":
                validate_bound_actions(frame, inputs["action_col"])
        datasets.append({"dataset_id": dataset_id, "content_hash": bound.content_hash})
    return {
        "schema_version": DIAGNOSTIC_BINDING_SCHEMA_VERSION,
        "task_id": task.id,
        "workflow": workflow,
        "datasets": datasets,
        "target_col": task_target,
        "tool_inputs_sha256": diagnostic_input_digest(inputs),
        "workspace_sha256": workspace_sha256,
        "declarations": declarations,
    }


def verify_diagnostic_binding(inputs: dict, ctx, runtime, workflow: str) -> dict:
    """Authenticate the reviewed inputs and return immutable dataset bindings."""
    expected = inputs.get("diagnostic_binding")
    if expected is None:
        return {}  # Historical direct Tool callers retain their explicit contract.
    if (expected.get("schema_version") != DIAGNOSTIC_BINDING_SCHEMA_VERSION
            or expected.get("task_id") != str(ctx.task_id)
            or expected.get("workflow") != workflow
            or expected.get("tool_inputs_sha256") != diagnostic_input_digest(inputs)):
        raise StrategyError("诊断审阅绑定已变化，请重新发起并确认。")
    task = TaskRepository(runtime.settings.db_path).get_task(str(ctx.task_id))
    if (str(task.target_col or "").strip() or None) != expected.get("target_col"):
        raise StrategyError("诊断目标口径在审阅后发生变化，请重新确认。")
    if diagnostic_workspace_digest(runtime.settings.db_path, task.id) != expected.get("workspace_sha256"):
        raise StrategyError("诊断活动数据或字段语义在审阅后发生变化，请重新确认。")
    rows = expected.get("datasets") or []
    expected_ids = set(diagnostic_dataset_columns(workflow, inputs))
    if len(rows) != len(expected_ids) or {row["dataset_id"] for row in rows} != expected_ids:
        raise StrategyError("诊断数据绑定与请求不一致。")
    return {
        row["dataset_id"]: runtime.registry.authenticate_dataset_binding(
            row["dataset_id"], expected_task_id=str(ctx.task_id),
            expected_content_hash=row["content_hash"],
        ) for row in rows
    }


def diagnostic_context(inputs: dict) -> dict:
    expected = inputs.get("diagnostic_binding")
    if expected is None:
        return {}
    return {"diagnostic_context": {
        "declarations": dict(expected["declarations"]),
        "declaration_status": "unverified",
        "label_maturity": "unknown",
        "sources": [dict(row) for row in expected["datasets"]],
        "target_col": expected["target_col"],
    }}


def validate_bound_target(frame, target: str, *, bound: bool) -> None:
    if bound and not frame[target].dropna().isin([0, 1]).all():
        raise StrategyError(
            f"标签字段 {target} 需要 1 为坏、0 为好或真实空值；未知值不能当作好样本。"
            "请先在数据工作区明确整理该字段编码，再重新发起诊断；不会自动改表。"
        )


def validate_bound_actions(frame, action: str) -> None:
    if not frame[action].dropna().isin(["approval", "reject"]).all():
        raise StrategyError(
            f"动作字段 {action} 需要 approval 表示通过、reject 表示拒绝或真实空值。"
            "请先在数据工作区明确整理该字段编码，再重新发起诊断；不会自动改表。"
        )
