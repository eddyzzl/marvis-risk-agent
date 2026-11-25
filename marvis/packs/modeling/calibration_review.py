"""Bind calibration fit/evaluation membership and mutable model identity."""

from dataclasses import asdict

from marvis.data.inferred_labels import inferred_label_mask
from marvis.data.preprocessing_evidence import load_preprocessing_state
from marvis.data.preprocessing_validation import _step_dependencies
from marvis.packs.modeling.calibration_contracts import CalibrationRequest
from marvis.packs.modeling.diagnostic_binding import _digest, _feature_space, _membership_sha256, _model, _source
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.monitor_binding import _registry
from marvis.packs.modeling.producer_receipts import canonical
from marvis.packs.strategy.diagnostic_binding import diagnostic_workspace_digest
from marvis.repositories.data_workspace import DataWorkspaceRepository


SCHEMA = "reviewed-model-calibration.v1"


def calibration_members(frame, request):
    required = {request.target_col, request.split_col}
    if required - set(frame.columns):
        raise ModelingError("校准数据缺少已声明的标签或分区字段。")
    if frame[request.split_col].isna().any():
        raise ModelingError("校准分区存在缺失，不能推断成员归属。")
    values = frame[request.split_col].astype(str)
    declared = set(request.fit_values + request.evaluation_values)
    if declared - set(values):
        raise ModelingError("声明的校准拟合或评估分区不存在。")
    fitting = values.isin(request.fit_values).to_numpy()
    evaluation = (values.isin(request.evaluation_values).to_numpy()
                  if request.evaluation_mode == "separate" else fitting.copy())
    selected = fitting | evaluation
    if inferred_label_mask(frame.loc[selected]).any():
        raise ModelingError("校准拟合与评估须使用观察标签，不能使用已标识推断标签。")
    labels = frame[request.target_col]
    if not labels.loc[selected].dropna().isin([0, 1]).all():
        raise ModelingError("校准标签须明确编码为 1 坏、0 好，不能静默排除其他编码。")
    if request.missing_label_policy == "reject" and labels.loc[selected].isna().any():
        raise ModelingError("校准标签有缺失；请核对来源或明确声明排除缺失标签。")
    observed = labels.notna().to_numpy()
    counts, masks = {}, {}
    for name, mask in (("fit", fitting), ("evaluation", evaluation)):
        valid = mask & observed
        sample_labels = labels.loc[valid]
        if int(valid.sum()) < request.min_samples or sample_labels.nunique() != 2:
            raise ModelingError("校准拟合和评估各自须达到已声明最小样本量，且均包含好、坏两类；不会回退其他分区。")
        counts[name] = {"selected_rows": int(mask.sum()), "used_rows": int(valid.sum()),
                        "excluded_missing_labels": int((mask & ~observed).sum()),
                        "positive_count": int(sample_labels.eq(1).sum()), "negative_count": int(sample_labels.eq(0).sum()),
                        "membership_sha256": _membership_sha256(valid)}
        masks[name] = valid
    counts["unselected_rows"] = int((~selected).sum())
    return masks, counts


def capture_calibration_review(settings, task_id, request):
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise ModelingError("校准工作区版本已变化，请刷新后重新审阅。")
    workspace_hash = diagnostic_workspace_digest(settings.db_path, task_id)
    repo, experiment, artifact, receipt, _ = _model(settings, task_id, request.experiment_id)
    if artifact.score_direction != "higher_is_riskier":
        raise ModelingError("校准需要有明确高概率高坏风险语义的模型，不能推断或反转分数方向。")
    registry = _registry(settings)
    original, original_identity = _source(registry, task_id, experiment.config.dataset_id)
    bound, identity = _source(registry, task_id, request.dataset_id)
    if bound.content_hash != request.content_hash:
        raise ModelingError("校准数据内容版本已变化，请重新审阅。")
    frozen = artifact.params.get("preprocessing_steps") or []
    state = load_preprocessing_state(registry, request.dataset_id)
    if request.input_space == "raw_replay":
        if state.steps:
            raise ModelingError("原始输入回放不能使用已处理的数据，以免重复应用预处理参数。")
        space = {"mode": "replay_frozen_parameters", "preprocessing_sha256": _digest(frozen)}
    elif frozen:
        space = _feature_space(registry, request.dataset_id, experiment, artifact)
    elif state.steps:
        raise ModelingError("模型没有对应冻结预处理，不能把已变换数据声明为模型输入。")
    else:
        space = {"mode": "identity_no_preprocessing", "preprocessing_sha256": _digest([])}
    frame = registry.read_authenticated_binding_snapshot(bound)
    available = set(frame.columns)
    if request.input_space == "raw_replay":
        for step in frozen:
            dependencies = _step_dependencies(step)
            if any(inputs - available for inputs in dependencies.values()):
                raise ModelingError("原始数据缺少冻结预处理所需字段，不能跳过参数回放。")
            available.update(dependencies)
    if set(artifact.feature_list) - available:
        raise ModelingError("校准数据缺少模型所需特征。")
    _, members = calibration_members(frame, request)
    if (_digest(asdict(repo.get_experiment(experiment.id))) != _digest(asdict(experiment))
            or _digest(asdict(repo.get_model_artifact(artifact.id))) != _digest(asdict(artifact))
            or diagnostic_workspace_digest(settings.db_path, task_id) != workspace_hash):
        raise ModelingError("校准来源在准备期间变化，请重新发起。")
    for binding, identity_row in ((original, original_identity), (bound, identity)):
        registry.resolve_verified_path(binding.dataset_id)
        registry.verify_authenticated_binding_snapshot(binding)
        if _digest(asdict(registry.get(binding.dataset_id))) != identity_row["identity_sha256"]:
            raise ModelingError("校准数据登记在准备期间变化，请重新审阅。")
    return {
        "schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(),
        "experiment_sha256": _digest(asdict(experiment)), "artifact_id": artifact.id,
        "artifact_sha256": _digest(asdict(artifact)), "producer_receipt_id": receipt["id"],
        "files": receipt["provenance"]["files"], "original_dataset": original_identity,
        "dataset": identity, "feature_space": space, "members": members,
        "workspace_sha256": workspace_hash,
        "previous_calibration": ({"sha256": _digest(artifact.params["calibration"]),
                                  "method": artifact.params["calibration"].get("method"),
                                  "path": artifact.params["calibration"].get("path")}
                                 if artifact.params.get("calibration") else None),
        "base_model_independence": "not_established", "label_declaration_status": "unverified",
        "label_maturity": "unknown", "acceptance": "evidence_only",
        "evaluation_scope": "calibrator_disjoint_rows" if request.evaluation_mode == "separate" else "fit_sample(in-sample)",
    }


def prepare_calibration(settings, task_id, request):
    review = capture_calibration_review(settings, task_id, request)
    return {"template_id": "reviewed_model_calibration", "slots": {
        "artifact_id": review["artifact_id"], "dataset_id": request.dataset_id, "method": request.method,
        "min_samples": request.min_samples, "n_bins": request.n_bins, "calibration_review": review,
    }}


def validate_calibration_review(settings, task_id, inputs):
    expected = inputs.get("calibration_review")
    if not isinstance(expected, dict) or expected.get("schema_version") != SCHEMA:
        raise ModelingError("模型校准缺少有效的审阅绑定。")
    request = CalibrationRequest.model_validate(expected.get("request"))
    current = prepare_calibration(settings, task_id, request)
    if canonical(inputs) != canonical(current["slots"]):
        raise ModelingError("模型、数据、工作区或校准口径在审阅后变化，请重新审阅。")
    return request, current["slots"]["calibration_review"]
