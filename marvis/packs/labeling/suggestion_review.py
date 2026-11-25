"""Authenticate saved roll-rate results before deriving an exact MOB suggestion."""

from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from marvis.files import sha256_file
from marvis.orchestrator.evidence import payload_hash
from marvis.packs.modeling.diagnostic_binding import _source
from marvis.packs.modeling.monitor_binding import _registry, monitoring_binding_hash
from marvis.packs.strategy.diagnostic_binding import diagnostic_workspace_digest
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.plans import PlanRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.packs.labeling.suggestion_contracts import BadDefinitionRequest
from marvis.packs.labeling.suggestion_measurement import measure_bad_definition


SCHEMA = "reviewed-bad-definition.v1"


def _saved_source(settings, task_id, request):
    plans = PlanRepository(settings.db_path)
    plan = plans.load_plan(request.source_plan_id)
    if plan.task_id != task_id:
        raise ValueError("滚动率来源不属于当前任务。")
    step = next((s for s in plan.steps if s.id == request.source_step_id), None)
    if step is None or step.tool_ref.plugin != "strategy" or step.tool_ref.tool != "roll_rate_matrix":
        raise ValueError("来源必须是当前任务已完成的滚动率矩阵步骤。")
    binding = plans.load_step_presentation_binding(request.source_step_id, request.source_output_ref)
    if binding["task_id"] != task_id or binding["plan_id"] != request.source_plan_id:
        raise ValueError("滚动率执行来源不一致。")
    output, inputs = binding["output"], binding["inputs"]
    expected = {name: inputs[name] for name in ("dataset_id", "id_col", "time_col", "status_col", "states")}
    expected.update(balance_col=inputs.get("balance_col") or None, period="month",
                    observation_semantics=inputs.get("observation_semantics") or "adjacent_observation")
    if (output["assumptions"] != expected or output["states"] != expected["states"]
            or output["observation_semantics"] != "adjacent_observation"):
        raise ValueError("滚动率输出与执行口径不一致。")
    return binding, expected


def _artifacts(settings, task_id, output, assumptions, source_hash):
    repo, identities = TaskArtifactRepository(settings.db_path), []
    files = output["artifacts"]
    if len(files) != 2 or {f["kind"] for f in files} != {"roll_rate_csv", "roll_rate_markdown"}:
        raise ValueError("滚动率来源缺少完整产物。")
    for item in files:
        record = repo.get_for_task(task_id, item["artifact_id"])
        if record is None:
            raise ValueError("滚动率产物不属于当前任务。")
        path = Path(record["path"])
        if not path.resolve().is_relative_to((Path(settings.tasks_dir) / task_id).resolve()):
            raise ValueError("滚动率产物路径越过任务边界。")
        provenance = record["provenance"]
        # The existing producer uses an unprefixed SHA256 for its assumptions.
        expected_hash = hashlib.sha256(json.dumps(assumptions, ensure_ascii=False, sort_keys=True,
                                                   separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        if (record["kind"] != item["kind"] or record["origin_tool"] != "strategy.roll_rate_matrix"
                or record["content_hash"] != item["content_hash"] or path.name != item["filename"]
                or sha256_file(path) != record["content_hash"]
                or provenance.get("analysis_kind") != "roll_rate"
                or provenance.get("source_dataset_id") != assumptions["dataset_id"]
                or provenance.get("source_dataset_content_hash") != source_hash
                or provenance.get("assumptions") != assumptions
                or provenance.get("assumptions_hash") != expected_hash):
            raise ValueError("滚动率产物内容或来源已变化。")
        identities.append({"artifact_id": item["artifact_id"], "identity_sha256": payload_hash(record)})
    return identities


def capture_bad_definition_review(settings, task_id, request):
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise ValueError("工作区版本已变化，请刷新后重新发起。")
    workspace_hash = diagnostic_workspace_digest(settings.db_path, task_id)
    binding, assumptions = _saved_source(settings, task_id, request)
    registry = _registry(settings)
    bound, identity = _source(registry, task_id, assumptions["dataset_id"])
    evidence = binding["output"]["source_evidence"]
    if (evidence["dataset_id"] != bound.dataset_id
            or evidence["dataset_content_hash"] != bound.content_hash
            or evidence["registered_content_hash"] != bound.content_hash
            or evidence["registered_row_count"] != bound.row_count):
        raise ValueError("滚动率原数据内容或登记已变化。")
    artifacts = _artifacts(settings, task_id, binding["output"], assumptions, bound.content_hash)
    frame = registry.read_authenticated_binding_snapshot(bound)
    measurement = measure_bad_definition(frame, assumptions, request)
    registry.resolve_verified_path(bound.dataset_id)
    registry.verify_authenticated_binding_snapshot(bound)
    if (monitoring_binding_hash(asdict(registry.get(bound.dataset_id))) != identity["identity_sha256"]
            or payload_hash(_saved_source(settings, task_id, request)[0]) != payload_hash(binding)
            or _artifacts(settings, task_id, binding["output"], assumptions, bound.content_hash) != artifacts
            or DataWorkspaceRepository(settings.db_path).get_or_default(task_id).revision != request.workspace_revision
            or diagnostic_workspace_digest(settings.db_path, task_id) != workspace_hash):
        raise ValueError("滚动率来源在准备期间变化，请重新发起。")
    return {"schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(),
            "source_binding_sha256": payload_hash(binding), "source_dataset": identity,
            "source_artifacts": artifacts, "source_assumptions": assumptions,
            "workspace_sha256": workspace_hash, "measurement": measurement,
            "declaration_status": "unverified", "adoption": "not_applied"}


def prepare_bad_definition(settings, task_id, request):
    review = capture_bad_definition_review(settings, task_id, request)
    return {"template_id": "reviewed_bad_definition", "slots": {"suggestion_review": review}}


def validate_bad_definition_review(settings, task_id, inputs):
    expected = inputs.get("suggestion_review")
    if set(inputs) != {"suggestion_review"} or not isinstance(expected, dict) or expected.get("schema_version") != SCHEMA:
        raise ValueError("坏定义建议缺少有效审阅，或混入未经认证的矩阵。")
    request = BadDefinitionRequest.model_validate(expected.get("request"))
    current = capture_bad_definition_review(settings, task_id, request)
    if payload_hash(current) != payload_hash(expected):
        raise ValueError("坏定义建议来源或口径在审阅后变化，请重新审阅。")
    return current


def tool_reviewed_bad_definition(inputs, ctx):
    from marvis.packs.labeling.tools import _runtime

    runtime = _runtime(ctx)
    review = validate_bad_definition_review(runtime.settings, str(ctx.task_id), inputs)
    result = review["measurement"]
    candidate = result["suggestion"]
    message = (f"MOB {result['from_mob']} → {result['to_mob']} 的观测窗口中，"
               + (f"最轻的合格候选为 {candidate['state']}，回滚比例 {candidate['roll_back_rate']:.2%}。" if candidate
                  else "没有同时满足分母、最小样本量和回滚阈值的逾期桶候选。")
               + "仅供审阅，未采用定坏口径；该单月窗口不证明标签成熟或永久不再回好。")
    # Return only a result whose source still authenticates after measurement.
    validate_bad_definition_review(runtime.settings, str(ctx.task_id), inputs)
    return {"suggestion": candidate, "message": message, "suggestion_context": review}
