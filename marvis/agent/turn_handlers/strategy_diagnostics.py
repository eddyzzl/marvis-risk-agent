"""Platform-owned bindings for the three explicit diagnostic requests."""

from marvis.agent.strategy_workflows.contracts import (
    StrategyWorkflowValidationError,
    deep_thaw,
)
from marvis.packs.strategy.diagnostic_binding import (
    diagnostic_workspace_digest,
    prepare_diagnostic_binding,
)
from .data_context import _modeling_data_runtime


def compile_chinese_diagnostic(runtime, task, text):
    from marvis.agent.strategy_request_compiler import validate_strategy_request
    from marvis.agent.strategy_request_compiler.diagnostics import chinese_diagnostic_request
    from marvis.repositories.data_workspace import DataWorkspaceRepository

    _backend, registry = _modeling_data_runtime(runtime.settings)
    snapshot = DataWorkspaceRepository(runtime.settings.db_path).get_or_default(task.id)
    datasets = registry.list_for_task(task.id)
    return chinese_diagnostic_request(
        text, datasets=datasets, validate_request=validate_strategy_request,
        dataset_names={dataset.id: (registry.source_identity(dataset.id) or {}).get("original_name")
                       for dataset in datasets},
        current_dataset_id=snapshot.active_dataset_id, target_col=task.target_col,
    )


def diagnostic_plan_slots(runtime, task, workflow, normalized_inputs, *, expected_workspace_sha256=None):
    inputs = deep_thaw(normalized_inputs)
    declarations = inputs.pop("declarations")
    _backend, registry = _modeling_data_runtime(runtime.settings)
    try:
        workspace_sha256 = diagnostic_workspace_digest(runtime.settings.db_path, task.id)
        if expected_workspace_sha256 is not None and workspace_sha256 != expected_workspace_sha256:
            raise ValueError("活动数据或字段语义在解析请求期间发生变化，请重新发起诊断。")
        binding = prepare_diagnostic_binding(
            registry, task, workflow, inputs, declarations,
            workspace_sha256=workspace_sha256,
        )
    except (KeyError, OSError, ValueError) as exc:
        raise StrategyWorkflowValidationError(
            "诊断数据、字段或目标绑定未通过校验：" + str(exc),
            code="strategy_diagnostic_source_invalid",
        ) from exc
    return {**inputs, "diagnostic_binding": binding}


def decorate_diagnostic_overview(turn, template_id, slots, *, runtime):
    from marvis.agent.strategy_workflows._diagnostics import DIAGNOSTIC_LABELS, DIAGNOSTIC_WORKFLOWS
    if template_id not in {f"strategy_{workflow}" for workflow in DIAGNOSTIC_WORKFLOWS}:
        return
    binding = slots["diagnostic_binding"]
    _backend, registry = _modeling_data_runtime(runtime.settings)
    names = {row["dataset_id"]: (registry.source_identity(row["dataset_id"]) or {}).get("original_name")
             or row["dataset_id"] for row in binding["datasets"]}
    controls = {key: value for key, value in slots.items() if key != "diagnostic_binding"}
    tables = [
        {"title": "诊断输入审阅", "columns": ["字段", "值"],
         "rows": [[DIAGNOSTIC_LABELS.get(key, key), names.get(value, value) if isinstance(value, str) else value]
                  for key, value in controls.items()]},
        {"title": "诊断口径声明（未核实）", "columns": ["口径", "声明"],
         "rows": [[DIAGNOSTIC_LABELS.get(key, key), value] for key, value in binding["declarations"].items()]},
        {"title": "数据版本绑定", "columns": ["数据表", "登记标识", "内容哈希"],
         "rows": [[names[row["dataset_id"]], row["dataset_id"], row["content_hash"]] for row in binding["datasets"]]},
    ]
    for message in turn.messages:
        if message.metadata.get("kind") == "plan_overview":
            message.content += (
                "\n请核对以下输入与声明。声明不能证明真实观察标签或历史成熟度；"
                "缺证据与小样本保留，只提供诊断证据，不作公平或合规结论。"
            )
            message.metadata["tables"] = tables
