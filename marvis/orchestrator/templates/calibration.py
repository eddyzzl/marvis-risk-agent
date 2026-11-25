"""One reviewed, independently confirmed model calibration update."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


FIELDS = ("artifact_id", "dataset_id", "method", "min_samples", "n_bins", "calibration_review")
CALIBRATION_TEMPLATE = WorkflowTemplate(
    id="reviewed_model_calibration", title="模型校准", goal_patterns=(),
    slots=tuple(SlotSpec(name, True, "task_context" if name == "calibration_review" else "user", name) for name in FIELDS),
    steps=(StepTemplate(title="按已审阅口径更新模型校准", tool_ref=ToolRef("modeling", "calibrate_model"),
                        inputs_template={name: "{slot:" + name + "}" for name in FIELDS},
                        depends_on_titles=(), post_checks=(), needs_confirmation=True),),
    default_autonomy=1, source="builtin",
)
