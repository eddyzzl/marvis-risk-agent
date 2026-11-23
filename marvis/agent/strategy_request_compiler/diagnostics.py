"""Ground diagnostic controls in the current request, never model defaults."""

from __future__ import annotations

import json
import re

from marvis.agent.strategy_workflows._diagnostics import DIAGNOSTIC_WORKFLOWS
from . import contracts


_SUBJECTS = {
    "diagnose_time_leakage": re.compile(r"diagnose_time_leakage|时间泄漏|特征观测时间诊断", re.I),
    "diagnose_selection_bias": re.compile(r"diagnose_selection_bias|选择偏差|两总体选择差异", re.I),
    "segment_disparity_evidence": re.compile(r"segment_disparity_evidence|分群差异", re.I),
}
_NON_EXECUTION = re.compile(
    r"不要|不用|先不|暂不|取消|假设|如果|示例|演示|教程|解释|如何|怎么|以后|稍后|"
    r"\b(?:don't|do\s+not|cancel|example|demo|explain|if|later|hypothetical)\b", re.I,
)
_CHAINED = re.compile(r"采纳|部署|上线|调策略|调整策略|写回|入池|训练|\b(?:adopt|deploy|train)\b", re.I)
_ACTION = re.compile(r"执行|运行|诊断|检查|比较|计算|生成|\b(?:run|diagnose|check|compare|compute)\b", re.I)


def diagnostic_intent(text: str) -> bool:
    return any(pattern.search(text) for pattern in _SUBJECTS.values())


def _explicit_inputs(text: str, expected: dict) -> tuple[dict | None, str]:
    """Read labelled controls only; key/value association is part of grounding."""
    decoder = json.JSONDecoder()
    container = re.search(r"workflow_inputs\s*[:=：]\s*", text)
    if container:
        try:
            value, end = decoder.raw_decode(text[container.end():])
        except ValueError:
            return None, text
        command = text[:container.start()] + text[container.end() + end:]
        return (value if isinstance(value, dict) else None), command
    values = {}
    spans = []

    def leaves(items, prefix=""):
        for key, value in items.items():
            name = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                yield from leaves(value, name)
            else:
                yield name, value

    for key, expected_value in leaves(expected):
        matches = list(re.finditer(rf"(?<![\w.]){re.escape(key)}\s*[:=：]\s*", text))
        if len(matches) != 1:
            return None, text
        tail = text[matches[0].end():]
        try:
            value, end = decoder.raw_decode(tail)
        except ValueError:
            identifier = re.match(r"[A-Za-z_][A-Za-z_0-9.:-]*(?:[,|、][A-Za-z_][A-Za-z_0-9.:-]*)*", tail)
            if not identifier:
                return None, text
            value = identifier[0]
            end = identifier.end()
        if isinstance(expected_value, list) and isinstance(value, str):
            value = re.split(r"[,|、]", value)
        current = values
        components = key.split(".")
        for component in components[:-1]:
            current = current.setdefault(component, {})
        current[components[-1]] = value
        spans.append((matches[0].start(), matches[0].end() + end))
    command = text
    for start, end in sorted(spans, reverse=True):
        command = command[:start] + command[end:]
    # Unconsumed labelled controls could contradict the reviewed values. Do
    # not let a model silently omit them from its proposed request.
    if re.search(r"\b[A-Za-z_][A-Za-z_0-9.]*\s*[:=：]", command):
        return None, text
    return values, command


def ground_diagnostic_request(text: str, result):
    draft = result.draft
    targets = [key for key, pattern in _SUBJECTS.items() if pattern.search(text)]
    is_diagnostic = isinstance(draft, contracts.StandardWorkflowRequestDraft) and draft.workflow in DIAGNOSTIC_WORKFLOWS
    if not targets and not is_diagnostic:
        return None
    expected = draft.to_dict()["workflow_inputs"] if is_diagnostic else {}
    # Remove explicit data values before checking the surrounding command, so a
    # declaration can state a negative fact but a trailing deployment cannot hide.
    supplied, command = _explicit_inputs(text, expected)
    command_clauses = [part.strip() for part in re.split(r"[；;。\n]", command) if part.strip()]
    if (len(targets) != 1 or not is_diagnostic or draft.workflow != targets[0]
            or len(command_clauses) != 1 or not _NATURAL_COMMAND.fullmatch(command_clauses[0])
            or not _ACTION.search(command) or _NON_EXECUTION.search(command)
            or _CHAINED.search(command)):
        return contracts._clarification(
            "请明确发起一项只读诊断，不将讨论、假设或诊断与策略变更合并为执行授权。",
            code="strategy_diagnostic_execution_not_authorized", fields=("workflow",),
        )
    if supplied != expected:
        return contracts._clarification(
            "请在当前请求用字段名明确给出数据引用、观测/窗口或总体、目标口径；"
            "可逐项标注 dataset_id=…、feature_cols=字段1,字段2、declarations.population=\"总体说明\"。"
            "模型不能补填、交换或改写这些含义。",
            code="strategy_diagnostic_inputs_not_grounded", fields=("workflow_inputs",),
        )
    return result


DIAGNOSTIC_PROMPT_CONTRACT = (
    "新增三种只读 standard_workflow：diagnose_time_leakage、diagnose_selection_bias、"
    "segment_disparity_evidence。只抄录当前请求显式标注的控制项为 workflow_inputs，不能补默认值或"
    "从数据/字段名推断时点、总体、标签来源或成熟度。每种必须有 declarations 对象："
    "时间诊断为 feature_observation,label_window；两总体为 approval_population,risk_population,"
    "selection_stage,label_definition,maturity_note；分群为 population,action_definition,"
    "label_definition,maturity_note。声明只作为用户原话，未验证事实。"
    "时间诊断需 dataset_id,feature_cols，以及 feature_time_cols 或 observation_time_col 二选一；"
    "label_window_start/end 或 label_window_start_col/end_col 二选一。"
    "两总体需 approval_dataset_id,risk_dataset_id,columns,target,target_bad_value=1。"
    "分群需 dataset_id,segment_col,action_col,target_col，可选 reason_code_col。"
    "对话用字段名=值逐项标注；列表用 feature_cols=字段1,字段2，映射用 feature_time_cols.字段=时间列，"
    "声明用 declarations.口径名=\"声明原话\"，不要要求用户在普通对话粘贴 JSON 正文。"
    "这三种允许逐字引用用户给出的任务内数据 ID 和字段，由平台逐表认证；旧单数据集白名单"
    "为空不代表可以猜字段。拒绝额外绑定/hash、指标、已公平/合规/无泄漏等结论，缺口返回 clarification。"
)


# These aliases label explicit user controls, not keywords from which business
# facts are inferred. Unrecognized or repeated roles fail closed.
_NATURAL_CONTROLS = {
    "dataset_id": ("数据", "数据集", "数据表", "样本表"),
    "approval_dataset_id": ("审批总体数据", "审批数据"),
    "risk_dataset_id": ("风险总体数据", "风险数据"),
    "feature_cols": ("特征", "特征列", "特征字段"),
    "columns": ("比较字段", "比较列"),
    "observation_time_col": ("观测时间列", "统一观测时间列"),
    "label_window_start": ("窗口开始", "窗口起点", "表现窗口开始"),
    "label_window_end": ("窗口结束", "窗口终点", "表现窗口结束"),
    "label_window_start_col": ("窗口开始列", "窗口起点列"),
    "label_window_end_col": ("窗口结束列", "窗口终点列"),
    "target": ("目标列", "标签列"),
    "target_bad_value": ("坏标签值", "坏样本值"),
    "segment_col": ("分群列", "分群字段"),
    "action_col": ("动作列", "决策列"),
    "reason_code_col": ("原因码列", "拒绝原因列"),
}
_NATURAL_DECLARATIONS = {
    "feature_observation": ("特征观测口径", "观测口径"),
    "label_window": ("窗口口径", "表现窗口口径"),
    "approval_population": ("审批总体", "审批总体口径"),
    "risk_population": ("风险总体", "风险总体口径"),
    "selection_stage": ("选择阶段", "筛选阶段"),
    "label_definition": ("标签口径", "标签定义"),
    "maturity_note": ("成熟度", "成熟度说明"),
    "population": ("总体", "总体口径"),
    "action_definition": ("动作口径", "决策口径"),
}
_NATURAL_ASSIGNMENT = r"\s*(?:是|为|用|使用|采用|[:：=])\s*(.+)"
_NATURAL_COMMAND = re.compile(
    r"(?:请(?:帮我)?|帮我)?(?:检查|诊断|比较|执行|运行|生成|计算)\s*(?:一下\s*)?(?:只读\s*)?"
    r"(?:时间泄漏(?:诊断)?|特征观测时间诊断|选择偏差(?:诊断)?|两总体选择差异(?:诊断)?|"
    r"分群差异(?:证据|诊断)?|diagnose_time_leakage|diagnose_selection_bias|segment_disparity_evidence)"
)


def chinese_diagnostic_request(
    text, *, datasets, dataset_names=None, current_dataset_id=None, target_col=None,
):
    """Compile a complete Chinese request locally with no model-supplied facts.

    Explicit role clauses may use everyday labels and registered filenames. The
    caller provides only the current task's catalogue; this function never scans
    files or chooses a dataset when the user did not identify one.
    """
    from .core import validate_strategy_request

    targets = [key for key, pattern in _SUBJECTS.items() if pattern.search(text)]
    if not targets:
        return None
    # Keep the existing outbound/compiler contract for technical control syntax.
    if re.search(r"\b(?:workflow_inputs|dataset_id|approval_dataset_id)\s*[:=：]", text):
        return None

    def clarify(message, *fields):
        return contracts._clarification(message, code="strategy_diagnostic_inputs_not_grounded", fields=fields)

    clauses = [part.strip() for part in re.split(r"[；;。\n]", text) if part.strip()]
    if (len(targets) != 1 or not clauses or not _NATURAL_COMMAND.fullmatch(clauses[0])
            or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)|仅(?:解释|讨论)", text)):
        return clarify("请直接发起一项只读诊断；问题、引用、假设或解释请求不会创建执行计划。", "workflow")
    workflow = targets[0]
    inputs, declarations = {}, {}
    unparsed = []
    for clause in clauses[1:]:
        matched = False
        for collection, values in ((_NATURAL_CONTROLS, inputs), (_NATURAL_DECLARATIONS, declarations)):
            for key, labels in collection.items():
                pattern = "(?:" + "|".join(sorted(map(re.escape, labels), key=len, reverse=True)) + ")"
                found = re.fullmatch(pattern + _NATURAL_ASSIGNMENT, clause)
                if found:
                    if key in values:
                        return clarify("同一诊断口径出现多次，请保留唯一明确的值。", key)
                    value = found[1].strip().strip('“”「」`"')
                    values[key] = value
                    matched = True
                    break
            if matched:
                break
        if not matched:
            # Natural role syntax still binds the field exactly.
            group = re.fullmatch(r"按\s*(\S+)\s*分群", clause)
            if group and "segment_col" not in inputs:
                inputs["segment_col"] = group[1].strip('“”「」`"')
            else:
                unparsed.append(clause)
    command = clauses[0] + "；" + "；".join(unparsed)
    if _NON_EXECUTION.search(command) or _CHAINED.search(command) or unparsed:
        return clarify("诊断请求含未明确的操作或口径，请逐项说明数据、字段及业务口径；讨论或策略变更不作为执行授权。", "workflow")
    # Negations inside a declaration are preserved as user statements. All other
    # command text has been checked; none can hide in a silently ignored clause.
    if workflow == "segment_disparity_evidence" and "target" in inputs:
        inputs["target_col"] = inputs.pop("target")
    for key in ("feature_cols", "columns"):
        if key in inputs:
            inputs[key] = [value.strip(' “”“「」`"') for value in re.split(r"[,，、]", inputs[key])]
    if "target_bad_value" in inputs:
        if inputs["target_bad_value"] != "1":
            return clarify("请明确坏标签值为 1，与任务已确认的 0/1 标签口径一致。", "target_bad_value")
        inputs["target_bad_value"] = 1
    for key in ("target", "target_col"):
        if inputs.get(key) in {"任务已确认标签", "任务标签"}:
            if not target_col:
                return clarify("任务尚未确认标签列，请先确认目标口径。", key)
            inputs[key] = target_col
    catalog = {dataset.id: dataset for dataset in datasets}
    for key in ("dataset_id", "approval_dataset_id", "risk_dataset_id"):
        if key not in inputs:
            continue
        name = inputs[key]
        if name in {"当前数据", "当前数据集", "当前样本"}:
            matches = ([catalog[current_dataset_id]] if current_dataset_id in catalog
                       else list(catalog.values()) if current_dataset_id is None and len(catalog) == 1 else [])
        else:
            matches = [dataset for dataset in datasets
                       if name in {dataset.id, (dataset_names or {}).get(dataset.id)}]
        if len(matches) != 1:
            return clarify("数据名称无法在当前任务唯一定位，请明确指定已登记数据表；同名版本或多个数据不会自动选择。", key)
        inputs[key] = matches[0].id
    inputs["declarations"] = declarations
    from marvis.agent.strategy_workflows._diagnostics import DIAGNOSTIC_FIELDS
    required, _optional, declared = DIAGNOSTIC_FIELDS[workflow]
    missing = sorted(required - inputs.keys())
    missing_declarations = sorted(declared - declarations.keys())
    if missing or missing_declarations:
        names = [_NATURAL_CONTROLS.get(key, ("目标列",))[0] for key in missing]
        names.extend(_NATURAL_DECLARATIONS[key][0] for key in missing_declarations)
        return clarify("请补充" + "、".join(names) + "；不能从文件名、字段或模型推断这些事实。", *missing, *missing_declarations)
    return validate_strategy_request(
        {"request_kind": "standard_workflow", "workflow": workflow, "workflow_inputs": inputs},
        allowed_columns=(), target_col=target_col,
    )
