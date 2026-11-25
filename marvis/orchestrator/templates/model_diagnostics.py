"""Fixed read-only model diagnostic templates, entered through reviewed intake."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


def _diagnostic(plugin, tool, title, required, optional=()):
    fields = (*required, *optional, "diagnostic_binding")
    return WorkflowTemplate(
        id="model_diagnostic_" + tool, title=title, goal_patterns=(),
        slots=tuple(SlotSpec(name, name in required or name == "diagnostic_binding",
                             "task_context" if name == "diagnostic_binding" else "user", name)
                    for name in fields),
        steps=(StepTemplate(
            title=title, tool_ref=ToolRef(plugin, tool),
            inputs_template={name: "{slot:" + name + "}" for name in fields},
            depends_on_titles=(), post_checks=(), decision_point=False,
        ),), default_autonomy=1, source="builtin",
    )


MODEL_DIAGNOSTIC_TEMPLATES = (
    _diagnostic("analysis", "feature_csi_trend", "特征 CSI 趋势诊断",
                ("experiment_id", "feature_cols", "thresholds"),
                ("dataset_id", "dataset_ids", "month_col", "months")),
    _diagnostic("modeling", "segment_value_evaluation", "单模型分群表现诊断",
                ("experiment_id", "artifact_id", "dataset_id", "target_col", "split_col", "split",
                 "split_value", "segment_col", "min_group_rows", "max_segments", "missing_segment_policy")),
)
