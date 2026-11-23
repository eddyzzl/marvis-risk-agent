"""Fixed, single-tool, read-only strategy diagnostics."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


def _template(tool, title, required, optional):
    fields = (*required, *optional, "diagnostic_binding")
    return WorkflowTemplate(
        id=f"strategy_{tool}",
        title=title,
        goal_patterns=(),  # Enter only through the validated domain request.
        slots=tuple(SlotSpec(field, field in required or field == "diagnostic_binding",
                             "task_context" if field == "diagnostic_binding" else "user", field)
                    for field in fields),
        steps=(StepTemplate(
            title=title, tool_ref=ToolRef("strategy", tool),
            inputs_template={field: f"{{slot:{field}}}" for field in fields},
            depends_on_titles=(), post_checks=(), decision_point=True,
        ),),
        default_autonomy=1, source="builtin",
    )


STRATEGY_DIAGNOSTIC_TEMPLATES = (
    _template("diagnose_time_leakage", "特征观测时间诊断",
              ("dataset_id", "feature_cols"),
              ("feature_time_cols", "observation_time_col", "label_window_start_col",
               "label_window_end_col", "label_window_start", "label_window_end")),
    _template("diagnose_selection_bias", "两总体选择差异诊断",
              ("approval_dataset_id", "risk_dataset_id", "columns", "target", "target_bad_value"), ()),
    _template("segment_disparity_evidence", "分群差异证据",
              ("dataset_id", "segment_col", "action_col", "target_col"), ("reason_code_col",)),
)
