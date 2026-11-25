"""Human-authored declarations, never model-inferred business semantics."""
import json

from marvis.agent.business_context_setup import BusinessContextRequest
from .contracts import (
    PreparedStrategyPlan, StrategyWorkflowSpec, StrategyWorkflowRequirements,
    StrategyWorkflowValidationError, deep_freeze, deep_thaw,
)


def validate(inputs, context):
    try:
        value = BusinessContextRequest.model_validate(deep_thaw(inputs))
        if "declared_label_origin" not in value.declaration.model_fields_set:
            raise ValueError("label origin must be explicit")
        return value.model_dump(exclude_none=True)
    except (ValueError, TypeError) as exc:
        raise StrategyWorkflowValidationError("请完整填写独立业务声明、样本版本与用途确认。", code="business_context_inputs_required") from exc


def confirmation(inputs):
    return ("请审阅业务上下文绑定：" + json.dumps(deep_thaw(inputs), ensure_ascii=False, sort_keys=True)
            + "。声明不证明真实观察标签、历史成熟度、因果效果或生产结果；绑定后仍不自动采纳模型或策略。")


def prepare(inputs, context):
    if context.bind_workflow_evidence is None:
        raise StrategyWorkflowValidationError("缺少业务声明证据绑定。", code="business_context_binding_required")
    return PreparedStrategyPlan(workflow_id="bind_business_context", template_id="strategy_bind_business_context",
        slots=deep_freeze(context.bind_workflow_evidence("bind_business_context", inputs)))


BUSINESS_CONTEXT_WORKFLOW_SPEC = StrategyWorkflowSpec(
    workflow_id="bind_business_context", fresh=True, replayable=True, manual=True,
    requirements=StrategyWorkflowRequirements(dataset=False, target=False, complete_labels=False),
    template_ids=("strategy_bind_business_context",), validator=validate, confirmation=confirmation, preparer=prepare,
)
