"""Preserve the independent human decision gate for business declarations."""
from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef

BUSINESS_CONTEXT_TEMPLATE = WorkflowTemplate(
    id="strategy_bind_business_context", title="绑定业务上下文", goal_patterns=(),
    slots=(SlotSpec("sample_design_ref", True, "task_context", "准确样本版本"),
           SlotSpec("declaration", True, "user", "独立业务声明"),
           SlotSpec("labeling_evidence_ref", False, "user", "可选标签生产收据")),
    steps=(StepTemplate(title="绑定独立业务声明", tool_ref=ToolRef("strategy", "bind_business_context"),
        inputs_template={key: "{slot:" + key + "}" for key in ("sample_design_ref", "declaration", "labeling_evidence_ref")},
        depends_on_titles=(), post_checks=(), needs_confirmation=True),),
    default_autonomy=1, source="builtin",
)
