"""Reviewed servicing assessments publish task-owned, account-level evidence."""

from marvis.orchestrator.contracts import PostCheck
from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


def _assessment(identifier, title):
    return WorkflowTemplate(
        id=identifier, title=title, goal_patterns=(),
        slots=(SlotSpec("post_loan_review", True, "task_context", "已审阅的来源、数据版本与测算口径"),),
        steps=(StepTemplate(
            title=title, tool_ref=ToolRef("strategy", identifier),
            inputs_template={"post_loan_review": "{slot:post_loan_review}"},
            depends_on_titles=(), needs_confirmation=True,
            post_checks=(PostCheck("nonempty", {"field": "artifact_id"}),),
        ),),
        default_autonomy=1, source="builtin",
    )


POST_LOAN_TEMPLATES = (
    _assessment("post_loan_early_warning", "贷后预警"),
    _assessment("post_loan_limit_adjustment", "额度调整测算"),
    _assessment("post_loan_collection_scorecard", "催收评分卡"),
)
