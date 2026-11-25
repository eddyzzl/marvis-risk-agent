"""Source-bound suggestion only; adopting a label remains a separate workflow."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


BAD_DEFINITION_TEMPLATE = WorkflowTemplate(
    id="reviewed_bad_definition", title="坏定义建议", goal_patterns=(),
    slots=(SlotSpec("suggestion_review", True, "task_context", "已核验的滚动率来源与账龄口径"),),
    steps=(StepTemplate(title="生成供审阅的坏定义候选", tool_ref=ToolRef("labeling", "suggest_bad_definition"),
                        inputs_template={"suggestion_review": "{slot:suggestion_review}"},
                        depends_on_titles=(), post_checks=(), needs_confirmation=True),),
    default_autonomy=1, source="builtin",
)
