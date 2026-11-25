"""One reviewed native request; no model-generated paths or aggregation SQL."""

from marvis.orchestrator.contracts import PostCheck
from marvis.orchestrator.templates import SlotSpec, StepTemplate, WorkflowTemplate
from marvis.plugins.manifest import ToolRef


DETAIL_FEATURE_FACTORY = WorkflowTemplate(
    id="detail_feature_factory",
    title="明细特征工厂",
    goal_patterns=("明细特征工厂", "detail feature factory"),
    slots=(
        SlotSpec("feature_request_id", True, "task_context", "Server-issued detail-feature request ID"),
        SlotSpec("feature_proposal_hash", True, "task_context", "Hash of the reviewed sources and calculation contract"),
    ),
    steps=(StepTemplate(
        title="按观察时点生成明细特征",
        tool_ref=ToolRef("feature", "build_detail_features"),
        inputs_template={"request_id": "{slot:feature_request_id}", "proposal_hash": "{slot:feature_proposal_hash}"},
        depends_on_titles=(),
        post_checks=(PostCheck("nonempty", {"field": "dataset_id"}), PostCheck("nonempty", {"field": "evidence_artifact_id"})),
        needs_confirmation=True,
    ),),
    default_autonomy=1,
)
