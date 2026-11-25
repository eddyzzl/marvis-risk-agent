"""An explicit, confirmed reject-inference derivation; never an automatic label change."""

from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


FIELDS = ("dataset_id", "target_col", "decision_col", "method", "reject_bad_rate", "reject_weight",
          "score_col", "score_direction", "reject_inference_review")
REJECT_INFERENCE_TEMPLATE = WorkflowTemplate(
    id="reviewed_reject_inference", title="拒绝推断", goal_patterns=(),
    slots=tuple(SlotSpec(name, name not in {"score_col", "score_direction"},
                         "task_context" if name == "reject_inference_review" else "user", name) for name in FIELDS),
    steps=(StepTemplate(title="按已审阅假设生成训练推断样本", tool_ref=ToolRef("modeling", "reject_inference"),
                        inputs_template={name: "{slot:" + name + "}" for name in FIELDS},
                        depends_on_titles=(), post_checks=(), needs_confirmation=True),),
    default_autonomy=1, source="builtin",
)
