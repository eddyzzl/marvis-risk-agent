"""Bounded intake for the two reviewed model-diagnostic templates."""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from marvis.packs.modeling.diagnostic_binding import capture_model_diagnostic_binding
from marvis.packs.modeling.errors import ModelingError
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.modeling import ModelingRepository


class DiagnosticThresholds(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warn: float = Field(ge=0, allow_inf_nan=False)
    fail: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered(self):
        if self.warn >= self.fail:
            raise ValueError("CSI 技术阈值必须满足 0 <= warn < fail。")
        return self


class ModelDiagnosticSetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["feature_csi_trend", "segment_value_evaluation"]
    experiment_id: str = Field(min_length=1, max_length=160)
    workspace_revision: int = Field(ge=0)
    analysis_generation: int = Field(ge=0)
    dataset_id: str | None = Field(default=None, min_length=1, max_length=160)
    dataset_ids: list[str] | None = Field(default=None, min_length=1, max_length=120)
    month_col: str | None = Field(default=None, min_length=1, max_length=256)
    months: list[str] | None = Field(default=None, min_length=1, max_length=120)
    feature_cols: list[str] | None = Field(default=None, min_length=1, max_length=500)
    thresholds: DiagnosticThresholds | None = None
    source_declaration: str | None = Field(default=None, min_length=1, max_length=1000)
    segment_col: str | None = Field(default=None, min_length=1, max_length=256)
    split: Literal["test", "oot"] | None = None
    min_group_rows: int = Field(default=500, ge=2, le=10000000)
    max_segments: int = Field(default=50, ge=1, le=500)
    missing_segment_policy: Literal["separate", "exclude"] = "separate"
    label_encoding: Literal["1=bad,0=good"] | None = None
    label_source: str | None = Field(default=None, min_length=1, max_length=1000)
    missing_label_policy: Literal["exclude"] | None = None

    @model_validator(mode="after")
    def bounded_operation(self):
        if self.operation == "feature_csi_trend":
            if not self.feature_cols or not self.source_declaration:
                raise ValueError("CSI 诊断需明确特征和数据来源/月份口径声明。")
            if bool(self.dataset_id) == bool(self.dataset_ids):
                raise ValueError("CSI 单表与多表输入必须二选一。")
            if self.dataset_id and (not self.month_col or self.months is not None):
                raise ValueError("CSI 单表需月份列，不能同时提供月份数组。")
            if self.dataset_ids and (not self.months or len(self.dataset_ids) != len(self.months)):
                raise ValueError("CSI 多表与月份必须一一对应。")
            if any(getattr(self, key) is not None for key in (
                "segment_col", "split", "label_encoding", "label_source", "missing_label_policy",
            )) or self.model_fields_set & {"min_group_rows", "max_segments", "missing_segment_policy"}:
                raise ValueError("CSI 请求不能混入分群评估口径。")
        else:
            if not all((self.segment_col, self.split, self.label_encoding, self.label_source, self.missing_label_policy)):
                raise ValueError("分群诊断需明确分群字段、test/OOT、1坏0好、标签来源和缺失标签排除。")
            if any(getattr(self, key) is not None for key in (
                "dataset_ids", "month_col", "months", "feature_cols", "thresholds", "source_declaration",
            )):
                raise ValueError("分群诊断不能混入 CSI 月份或阈值口径。")
        return self


def prepare_model_diagnostic(settings, task_id, request, *, expected_workspace=None):
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision or workspace.analysis_generation != request.analysis_generation:
        raise ModelingError("诊断工作区版本已变化，请刷新后重新发起。")
    experiment = ModelingRepository(settings.db_path).get_experiment(request.experiment_id)
    if experiment is None or experiment.task_id != task_id or not experiment.artifact_id:
        raise ModelingError("请选择当前任务已有训练产物的实验。")
    inputs = {"experiment_id": experiment.id}
    if request.operation == "feature_csi_trend":
        inputs.update({key: value for key, value in request.model_dump(exclude_none=True).items()
                       if key in {"dataset_id", "dataset_ids", "month_col", "months", "feature_cols", "thresholds"}})
        inputs["thresholds"] = inputs.get("thresholds") or {"warn": 0.1, "fail": 0.25}
        declarations = {"source_declaration": request.source_declaration}
    else:
        config = experiment.config
        inputs.update({
            "artifact_id": experiment.artifact_id, "dataset_id": request.dataset_id or config.dataset_id,
            "target_col": config.target_col, "split_col": config.split_col,
            "split": request.split, "split_value": config.split_values.get(request.split),
            "segment_col": request.segment_col, "min_group_rows": request.min_group_rows,
            "max_segments": request.max_segments, "missing_segment_policy": request.missing_segment_policy,
        })
        declarations = {"label_encoding": request.label_encoding, "label_source": request.label_source,
                        "missing_label_policy": request.missing_label_policy}
    binding = capture_model_diagnostic_binding(
        settings, task_id, request.operation, inputs, declarations, expected_workspace=expected_workspace,
    )
    return {"template_id": "model_diagnostic_" + request.operation,
            "slots": {**inputs, "diagnostic_binding": binding}}


_SUBJECTS = {"特征CSI趋势": "feature_csi_trend", "特征CSI": "feature_csi_trend",
             "特征稳定性趋势": "feature_csi_trend", "模型分群表现": "segment_value_evaluation",
             "单模型分群表现": "segment_value_evaluation"}
_COMMAND = re.compile(r"(?:请)?(?:帮我)?(?:发起|执行|运行|做|诊断|分析|检查)\s*(?:特征\s*CSI(?:\s*趋势)?|特征稳定性趋势|(?:单)?模型分群表现)(?:诊断|分析|检查)?", re.I)
_FIELDS = {"实验": "experiment_id", "模型实验": "experiment_id", "数据": "dataset_id",
           "数据表": "dataset_id", "逐月数据": "dataset_ids", "月份": "months", "月份列": "month_col",
           "特征": "feature_cols", "特征列": "feature_cols", "数据口径": "source_declaration",
           "来源声明": "source_declaration", "分群字段": "segment_col", "分群列": "segment_col",
           "评估分区": "split", "评估集": "split", "标签编码": "label_encoding",
           "标签来源": "label_source", "缺失标签": "missing_label_policy",
           "最小分群样本": "min_group_rows", "最多分群": "max_segments",
           "缺失分群": "missing_segment_policy", "预警阈值": "warn", "失败阈值": "fail"}


def is_model_diagnostic_text(text):
    compact = re.sub(r"\s+", "", str(text)).upper()
    return any(subject.upper() in compact for subject in _SUBJECTS)


def is_model_diagnostic_start(text):
    first = re.split(r"[；;\n]", str(text or ""))[0].strip().rstrip("。")
    return bool(_COMMAND.fullmatch(first))


def compile_model_diagnostic_request(settings, task_id, text):
    """Resolve exact task-owned names after a whole-utterance command check."""
    from marvis.packs.modeling.monitor_binding import _registry

    clauses = [part.strip() for part in re.split(r"[；;。\n]", text) if part.strip()]
    if (not clauses or not _COMMAND.fullmatch(clauses[0])
            or re.search(r"[?？]|假如|比如|例如|只(?:想|要)?(?:了解|解释|讨论)", text)):
        raise ModelingError("请直接发起一项模型诊断；否定、问题、引用和假设不会创建计划。")
    subject = re.sub(r"\s+", "", clauses[0]).upper()
    operation = "feature_csi_trend" if "CSI" in subject or "特征稳定性趋势" in subject else "segment_value_evaluation"
    values = {"operation": operation}
    for clause in clauses[1:]:
        match = re.fullmatch(r"([^：:=]+)\s*[：:=]\s*(.+)", clause)
        key = _FIELDS.get(match[1].strip()) if match else None
        if not key or key in values:
            raise ModelingError("诊断口径有未识别内容或重复字段，请逐项给出唯一明确的值。")
        values[key] = match[2].strip().strip('“”「」`"')
    registry = _registry(settings)
    experiments = ModelingRepository(settings.db_path).list_experiments(task_id)
    named = values.get("experiment_id")
    matches = [item for item in experiments if named in {item.id, item.recipe_id} and item.artifact_id]
    if len(matches) != 1:
        raise ModelingError("请明确当前任务中的实验标识；同名算法有多个实验时不能自动挑选。")
    values["experiment_id"] = matches[0].id
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    datasets = registry.list_for_task(task_id)

    def resolve(name):
        if name == "当前数据":
            if workspace.active_dataset_id is None:
                raise ModelingError("当前任务尚无活动数据，请明确已登记数据。")
            return workspace.active_dataset_id
        hits = [item.id for item in datasets if name in {
            item.id, (registry.source_identity(item.id) or {}).get("original_name"),
        }]
        if len(hits) != 1:
            raise ModelingError("数据名称不唯一或不属于当前任务，请明确登记的数据表。")
        return hits[0]

    if "dataset_id" in values:
        values["dataset_id"] = resolve(values["dataset_id"])
    for key in ("dataset_ids", "months", "feature_cols"):
        if key in values:
            values[key] = [part.strip() for part in re.split(r"[,，、]", values[key]) if part.strip()]
            if key == "dataset_ids":
                values[key] = [resolve(name) for name in values[key]]
    for key in ("min_group_rows", "max_segments"):
        if key in values:
            if not re.fullmatch(r"[0-9]+", values[key]):
                raise ModelingError("分群样本/数量门槛必须为正整数。")
            values[key] = int(values[key])
    if "warn" in values or "fail" in values:
        if "warn" not in values or "fail" not in values:
            raise ModelingError("覆盖 CSI 技术阈值时必须同时声明预警和失败阈值。")
        try:
            thresholds = {key: float(values.pop(key)) for key in ("warn", "fail")}
        except ValueError as exc:
            raise ModelingError("CSI 技术阈值必须是有限数值。") from exc
        if not all(math.isfinite(value) for value in thresholds.values()):
            raise ModelingError("CSI 技术阈值必须是有限数值。")
        values["thresholds"] = thresholds
    if "label_encoding" in values:
        if not re.fullmatch(r"1\s*(?:为|是|=)?\s*坏\s*[,，、]?\s*0\s*(?:为|是|=)?\s*好", values["label_encoding"]):
            raise ModelingError("请明确标签编码为 1 坏、0 好；不推断或反转标签。")
        values["label_encoding"] = "1=bad,0=good"
    if "missing_label_policy" in values:
        values["missing_label_policy"] = {"排除": "exclude", "排除缺失": "exclude"}.get(values["missing_label_policy"], values["missing_label_policy"])
    if "missing_segment_policy" in values:
        values["missing_segment_policy"] = {"单列": "separate", "单独一组": "separate", "排除": "exclude"}.get(values["missing_segment_policy"], values["missing_segment_policy"])
    values.update(workspace_revision=workspace.revision, analysis_generation=workspace.analysis_generation)
    return ModelDiagnosticSetupRequest.model_validate(values)
