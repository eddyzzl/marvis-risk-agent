"""Explicit, evidence-only diagnostic requests; no inference of business meaning."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial
import re
from typing import Any

from .contracts import (
    PreparedStrategyPlan,
    StrategyWorkflowPreparationContext,
    StrategyWorkflowRequirements,
    StrategyWorkflowResolutionContext,
    StrategyWorkflowSpec,
    StrategyWorkflowValidationError,
    deep_freeze,
    deep_thaw,
)


DIAGNOSTIC_WORKFLOWS = (
    "diagnose_time_leakage",
    "diagnose_selection_bias",
    "segment_disparity_evidence",
)
DIAGNOSTIC_TITLES = {
    "diagnose_time_leakage": "特征观测时间诊断",
    "diagnose_selection_bias": "两总体选择差异诊断",
    "segment_disparity_evidence": "分群差异证据",
}
DIAGNOSTIC_LABELS = {
    "dataset_id": "数据表", "approval_dataset_id": "审批总体数据", "risk_dataset_id": "风险总体数据",
    "feature_cols": "特征字段", "columns": "比较字段", "feature_time_cols": "逐特征观测时间",
    "observation_time_col": "统一观测时间列", "label_window_start": "窗口开始", "label_window_end": "窗口结束",
    "label_window_start_col": "窗口开始列", "label_window_end_col": "窗口结束列",
    "target": "标签列", "target_col": "标签列", "target_bad_value": "坏标签值",
    "segment_col": "分群字段", "action_col": "动作列", "reason_code_col": "原因码列",
    "feature_observation": "特征观测口径", "label_window": "窗口口径",
    "approval_population": "审批总体", "risk_population": "风险总体", "selection_stage": "筛选阶段",
    "label_definition": "标签口径", "maturity_note": "成熟度说明", "population": "总体口径",
    "action_definition": "动作口径",
}
DIAGNOSTIC_FIELDS = {
    "diagnose_time_leakage": (
        {"dataset_id", "feature_cols"},
        {"feature_time_cols", "observation_time_col", "label_window_start_col",
         "label_window_end_col", "label_window_start", "label_window_end"},
        {"feature_observation", "label_window"},
    ),
    "diagnose_selection_bias": (
        {"approval_dataset_id", "risk_dataset_id", "columns", "target", "target_bad_value"},
        set(),
        {"approval_population", "risk_population", "selection_stage", "label_definition", "maturity_note"},
    ),
    "segment_disparity_evidence": (
        {"dataset_id", "segment_col", "action_col", "target_col"},
        {"reason_code_col"},
        {"population", "action_definition", "label_definition", "maturity_note"},
    ),
}


def _invalid(message: str, *fields: str) -> None:
    raise StrategyWorkflowValidationError(
        message, code="strategy_diagnostic_inputs_required", fields=tuple(fields)
    )


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        _invalid(f"请明确填写 {field}，不从数据或模型推断业务含义。", field)
    return value.strip()


def _columns(value: object, field: str) -> list[str]:
    if (not isinstance(value, Sequence) or isinstance(value, str | bytes)
            or not 1 <= len(value) <= 100):
        _invalid(f"{field} 必须明确列出 1 到 100 个字段。", field)
    values = [_text(item, field) for item in value]
    if len(values) != len(set(values)):
        _invalid(f"{field} 不得重复。", field)
    return values


def _encoding_statement(value: str, column: str, first: str, second: str) -> bool:
    separator = r"\s*(?:[,，、/]|和|与)?\s*"
    prefix = rf"(?:{re.escape(column)}\s*(?:列|字段)?\s*(?:编码)?\s*(?:是|为|[:：])?\s*)?"
    return re.fullmatch(
        prefix + rf"(?:{first}{separator}{second}|{second}{separator}{first})[。.]?", value,
    ) is not None


def validate_diagnostic_inputs(
    workflow: str,
    inputs: Mapping[str, Any],
    context: StrategyWorkflowResolutionContext,
) -> dict[str, Any]:
    # Column existence is checked against each authenticated dataset, not the
    # legacy single-dataset preview. Two-population requests need both schemas.
    required, optional, declaration_fields = DIAGNOSTIC_FIELDS[workflow]
    missing = (required | {"declarations"}) - inputs.keys()
    extra = inputs.keys() - required - optional - {"declarations"}
    if missing or extra:
        _invalid("诊断输入缺少或包含未开放字段：" + "、".join(sorted(missing | extra)),
                 *sorted(missing | extra))
    declarations = inputs["declarations"]
    if not isinstance(declarations, Mapping) or set(declarations) != declaration_fields:
        _invalid("请明确声明诊断口径：" + "、".join(sorted(declaration_fields)), "declarations")
    normalized = {
        "declarations": {key: _text(declarations[key], key) for key in sorted(declaration_fields)}
    }
    if workflow in {"diagnose_selection_bias", "segment_disparity_evidence"}:
        definition = normalized["declarations"]["label_definition"]
        operator = r"\s*(?:=|为|是|表示|代表)?\s*"
        target = _text(inputs.get("target") or inputs.get("target_col"), "标签列")
        if not _encoding_statement(definition, target,
                                   "1" + operator + r"(?:坏(?:样本)?|bad)",
                                   "0" + operator + r"(?:好(?:样本)?|good)"):
            _invalid(f"标签字段 {target} 按 1 为坏、0 为好计算，请明确标签口径；"
                     "若原编码不同，请先在数据工作区明确整理后重新发起诊断，不会自动翻转或改表。",
                     "label_definition")
        if workflow == "segment_disparity_evidence":
            definition = normalized["declarations"]["action_definition"]
            action = _text(inputs["action_col"], "动作列")
            if not _encoding_statement(definition, action, "approval" + operator + "通过", "reject" + operator + "拒绝"):
                _invalid(f"动作字段 {inputs['action_col']} 使用 approval 表示通过、reject 表示拒绝，请明确动作口径；"
                         "若原编码不同，请先在数据工作区明确整理后重新发起诊断，不会自动映射或改表。",
                         "action_definition")
    for field, value in inputs.items():
        if field == "declarations":
            continue
        if field in {"feature_cols", "columns"}:
            normalized[field] = _columns(value, field)
        elif field == "feature_time_cols":
            if not isinstance(value, Mapping) or set(value) != set(inputs["feature_cols"]):
                _invalid("feature_time_cols 必须与 feature_cols 逐项对应。", field)
            normalized[field] = {_text(key, field): _text(item, field) for key, item in value.items()}
        elif field == "target_bad_value":
            if isinstance(value, bool) or not isinstance(value, int | str):
                _invalid("请明确坏标签值 target_bad_value。", field)
            normalized[field] = value
        elif field in {"label_window_start", "label_window_end"}:
            if isinstance(value, bool) or not isinstance(value, str | int):
                _invalid(f"请明确 {field}。", field)
            normalized[field] = value
        else:
            normalized[field] = _text(value, field)
    if workflow == "diagnose_time_leakage":
        if ("feature_time_cols" in inputs) == ("observation_time_col" in inputs):
            _invalid("逐特征观测时间映射与统一观测时间列须明确选择一种。", "feature_time_cols", "observation_time_col")
        scalar = {"label_window_start", "label_window_end"}
        columns = {"label_window_start_col", "label_window_end_col"}
        supplied = inputs.keys() & (scalar | columns)
        if supplied not in (scalar, columns):
            _invalid("标签表现窗口须明确提供起止常量或起止字段，不能混用。", "label_window_start", "label_window_end")
    if workflow == "diagnose_selection_bias" and inputs["approval_dataset_id"] == inputs["risk_dataset_id"]:
        _invalid("两总体比较需要分别明确两个数据集，不将同一全集当作两个总体。", "approval_dataset_id", "risk_dataset_id")
    return normalized


def diagnostic_confirmation(workflow: str, inputs: Mapping[str, Any]) -> str:
    import json
    return (
        f"〔{DIAGNOSTIC_TITLES[workflow]}〕请审阅字段、数据和声明口径："
        + json.dumps(deep_thaw(inputs), ensure_ascii=False, sort_keys=True)
        + "。声明仅用于解释，尚未证明标签来源或历史成熟度；结果只提供数量、率和分布证据，"
        "不作无泄漏、已纠偏、公平或合规结论。确认后执行只读诊断。"
    )


def prepare_diagnostic(
    workflow: str,
    inputs: Mapping[str, Any],
    context: StrategyWorkflowPreparationContext,
) -> PreparedStrategyPlan:
    if context.bind_workflow_evidence is None:
        _invalid("诊断缺少任务内数据与目标绑定。")
    slots = context.bind_workflow_evidence(workflow, inputs)
    return PreparedStrategyPlan(
        workflow_id=workflow,
        template_id=f"strategy_{workflow}",
        slots=deep_freeze(slots),
    )


DIAGNOSTIC_WORKFLOW_SPECS = tuple(
    StrategyWorkflowSpec(
        workflow_id=workflow,
        fresh=True,
        replayable=True,
        manual=True,
        requirements=StrategyWorkflowRequirements(dataset=False, target=False, complete_labels=False),
        template_ids=(f"strategy_{workflow}",),
        validator=partial(validate_diagnostic_inputs, workflow),
        confirmation=partial(diagnostic_confirmation, workflow),
        preparer=partial(prepare_diagnostic, workflow),
    )
    for workflow in DIAGNOSTIC_WORKFLOWS
)
