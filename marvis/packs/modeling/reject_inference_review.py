"""Freeze source and hypotheses; infer only training rows and preserve holdouts."""

from dataclasses import asdict

import numpy as np
import pandas as pd

from marvis.data.backend import DataBackend
from marvis.data.inferred_labels import IS_INFERRED_COL, inferred_label_mask
from marvis.data.preprocessing_evidence import _digest, fitting_evidence, load_preprocessing_state, training_preprocessing_state
from marvis.data.registry import DatasetRegistry
from marvis.data.workspace import data_workspace_snapshot_to_dict
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.reject_inference import (
    INFERRED_TARGET_COL, METHOD_COL, SAMPLE_WEIGHT_COL, SOURCE_COL, RejectInferenceResult, reject_inference,
)
from marvis.packs.modeling.reject_inference_contracts import RejectInferenceRequest
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository


SCHEMA = "reviewed-reject-inference.v1"
SOURCE_ROW_COL = "__reject_inference_source_row__"
DECISION_COL = "__reviewed_accepted__"


def _masks(frame, request):
    if frame[[request.decision_col, request.fit.split_col]].isna().any().any():
        raise ModelingError("决策或分区取值缺失，请先补充明确来源。")
    decisions = frame[request.decision_col].astype(str)
    accepted = decisions.isin(request.accepted_values)
    rejected = decisions.isin(request.rejected_values)
    splits = frame[request.fit.split_col].astype(str)
    train = splits.isin(request.fit.train_values)
    holdout = splits.isin(request.fit.holdout_values)
    if not (accepted | rejected).all() or not (train | holdout).all():
        raise ModelingError("请完整声明每个决策取值和分区取值，缺失或未知取值不能静默丢弃。")
    if not (train & accepted).any() or not (train & rejected).any():
        raise ModelingError("训练分区须同时包含已通过观察样本和拒绝样本。")
    labels = frame.loc[accepted, request.target_col]
    if labels.isna().any() or not labels.isin([0, 1]).all():
        raise ModelingError("已通过样本须具有完整的 0/1 观察标签，不能静默排除。")
    if frame.loc[train & accepted, request.target_col].nunique() != 2:
        raise ModelingError("训练分区的观察标签须同时包含好、坏两类。")
    if frame.loc[rejected, request.target_col].notna().any():
        raise ModelingError("拒绝样本已有标签，请先核对观察来源，不能覆盖已有标签进行推断。")
    if request.score_col:
        scores = pd.to_numeric(frame.loc[train, request.score_col], errors="coerce")
        if not np.isfinite(scores.to_numpy(dtype=float)).all():
            raise ModelingError("训练分区评分须完整且有限；不能按未知分数推断标签。")
    return accepted, rejected, train, holdout


def capture_reject_inference_review(settings, task_id, request):
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise ModelingError("拒绝推断工作区版本已变化，请刷新后重新审阅。")
    dataset = registry.get(request.dataset_id)
    if dataset.task_id != task_id or dataset.content_hash != request.content_hash:
        raise ModelingError("拒绝推断数据不属于当前任务或内容版本已变化。")
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    required = {request.target_col, request.decision_col, request.fit.split_col}
    if request.score_col:
        required.add(request.score_col)
    if required - set(frame.columns):
        raise ModelingError("拒绝推断字段不存在。")
    if inferred_label_mask(frame).any():
        raise ModelingError("拒绝推断须从原始观察样本开始，不能把已有推断标签重新声明为观察标签。")
    if set(frame.columns) & {INFERRED_TARGET_COL, SAMPLE_WEIGHT_COL, SOURCE_COL, METHOD_COL, SOURCE_ROW_COL, DECISION_COL}:
        raise ModelingError("拒绝推断生成字段与已有字段冲突，请先明确重命名。")
    accepted, rejected, train, holdout = _masks(frame, request)
    fit = fitting_evidence(frame, request.fit.model_dump(exclude_none=True), tool="reject_inference", dataset_id=dataset.id)
    parent = load_preprocessing_state(registry, dataset.id)
    if parent.steps:
        if parent.assurance not in {"training_only", "row_local"}:
            raise ModelingError("上游拟合参数未经认证或使用过全量样本，请从训练专用数据重新发起。")
        parent = training_preprocessing_state(registry, dataset.id, split_col=request.fit.split_col,
                                              train_values=request.fit.train_values)
    current_workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if (_digest(asdict(dataset)) != _digest(asdict(registry.get(dataset.id)))
            or _digest(data_workspace_snapshot_to_dict(workspace)) != _digest(data_workspace_snapshot_to_dict(current_workspace))):
        raise ModelingError("拒绝推断来源在准备期间变化，请重新发起。")
    return {
        "schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(exclude_none=True),
        "dataset_sha256": _digest(asdict(dataset)), "workspace_sha256": _digest(data_workspace_snapshot_to_dict(workspace)),
        "parent_preprocessing_sha256": _digest(asdict(parent)), "parent_preprocessing_assurance": parent.assurance,
        "counts": {"source_rows": len(frame), "accepted_training_rows": int((accepted & train).sum()),
                   "rejected_training_rows": int((rejected & train).sum()),
                   "observed_holdout_rows": int((accepted & holdout).sum()),
                   "excluded_unobserved_holdout_rows": int((rejected & holdout).sum())},
        "training_membership_sha256": _digest(np.flatnonzero(train).tolist()),
        "fit": fit,
        "label_declaration_status": "unverified", "decision_declaration_status": "unverified",
        "historical_availability": "not_established", "evidence_only": True,
    }


def prepare_reject_inference(settings, task_id, request):
    review = capture_reject_inference_review(settings, task_id, request)
    return {"template_id": "reviewed_reject_inference",
            "slots": {**request.tool_inputs(), "reject_inference_review": review}}


def validate_reject_inference_review(settings, task_id, inputs, expected):
    if not isinstance(expected, dict) or expected.get("schema_version") != SCHEMA:
        raise ModelingError("拒绝推断审阅绑定无效。")
    request = RejectInferenceRequest.model_validate(expected.get("request"))
    if _digest(request.tool_inputs()) != _digest(inputs):
        raise ModelingError("拒绝推断参数与审阅定义不一致。")
    current = capture_reject_inference_review(settings, task_id, request)
    if _digest(current) != _digest(expected):
        raise ModelingError("拒绝推断来源、成员或参数在审阅后变化。")
    return request, current


def infer_reviewed_frame(frame, request):
    """The kernel sees only training labels; holdout rejected rows are excluded explicitly."""
    accepted, rejected, train, holdout = _masks(frame, request)
    source = frame.copy()
    source[SOURCE_ROW_COL] = np.arange(len(source), dtype=np.int64)
    fitting = source.loc[train].copy()
    # Canonicalize only the private kernel input, never the user's decision column.
    fitting[DECISION_COL] = accepted.loc[train].astype(int)
    result = reject_inference(fitting, target_col=request.target_col, decision_col=DECISION_COL,
                              method=request.method, score_col=request.score_col,
                              reject_bad_rate=request.reject_bad_rate, reject_weight=request.reject_weight,
                              score_direction=request.score_direction)
    inferred = result.frame.drop(columns=DECISION_COL)
    evaluation = source.loc[holdout & accepted].copy()
    evaluation[INFERRED_TARGET_COL] = evaluation[request.target_col].astype(int)
    evaluation[SAMPLE_WEIGHT_COL] = 1.0
    evaluation[SOURCE_COL] = "accepted_observed"
    evaluation[METHOD_COL] = "not_inferred"
    evaluation[IS_INFERRED_COL] = False
    output = pd.concat([inferred, evaluation], ignore_index=True)
    diagnostics = {**result.diagnostics, "output_rows": len(output),
                   "observed_holdout_rows": len(evaluation),
                   "excluded_unobserved_holdout_rows": int((holdout & rejected).sum()),
                   "fit_scope": "training_only", "declarations": "unverified",
                   "effective_inferred_bad_rate": float(
                       np.average(inferred.loc[inferred[IS_INFERRED_COL], INFERRED_TARGET_COL],
                                  weights=inferred.loc[inferred[IS_INFERRED_COL], SAMPLE_WEIGHT_COL])),
                   "requested_reject_bad_rate": request.reject_bad_rate,
                   "note": "分箱缩放、截断或整数取整可能使实际加权推断坏率不同于输入假设；推断标签不是观察结果。"}
    return RejectInferenceResult(output, diagnostics, INFERRED_TARGET_COL, SAMPLE_WEIGHT_COL)
