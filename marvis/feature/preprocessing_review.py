"""Freeze reviewed preprocessing inputs and recheck them at artifact commit.

This binds a user declaration; it does not verify external label provenance or
historical availability. Existing unreviewed library calls retain their contract.
"""

from contextvars import ContextVar
from dataclasses import asdict
from functools import wraps

from marvis.data.backend import DataBackend
from marvis.data.inferred_labels import inferred_label_mask
from marvis.data.preprocessing_evidence import (
    _digest, fitting_evidence, load_preprocessing_state, training_preprocessing_state,
)
from marvis.data.registry import DatasetRegistry
from marvis.data.workspace import data_workspace_snapshot_to_dict
from marvis.feature.errors import FeatureError
from marvis.feature.fit_scope import fit_membership
from marvis.feature.preprocessing_contracts import PreprocessingRequest
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository
from marvis.settings import build_settings


_ACTIVE_REVIEW = ContextVar("preprocessing_review", default=None)
SCHEMA = "reviewed-preprocessing.v1"


def capture_preprocessing_review(settings, task_id, request):
    """Read exact task-owned bytes, parent parameter receipts and fit members."""
    registry = DatasetRegistry(DatasetRepository(settings.db_path),
                               DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise FeatureError("预处理工作区版本已变化，请刷新后重新审阅。")
    dataset = registry.get(request.dataset_id)
    if dataset.task_id != task_id or dataset.content_hash != request.content_hash:
        raise FeatureError("预处理数据不属于当前任务或内容版本已变化。")
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    operation, inputs = request.tool_inputs()
    if operation == "derive_date_features":
        return _capture_dates(settings, task_id, request, registry, workspace, dataset, frame, inputs)
    required = [*request.columns, *([request.fit.split_col] if request.fit.split_col else []),
                *([request.labels.target_col] if request.labels else [])]
    if set(required) - set(frame.columns):
        raise FeatureError("预处理字段不存在，请明确数据、特征、标签及分区字段。")
    mask, _scope = fit_membership(frame, inputs, tool=operation, dataset_id=dataset.id)
    if request.fit.scope == "training" and not frame[request.fit.split_col].astype(str).isin(
        [*request.fit.train_values, *request.fit.holdout_values]
    ).all():
        raise FeatureError("请明确列出数据中的全部训练及评估分区取值。")
    generated = []
    retained = set(frame.columns)
    if operation in {"woe_encode", "woe_encode_categorical"}:
        generated = [column + "_woe" for column in request.columns]
    elif operation == "onehot_encode":
        retained -= set(request.columns)
        for column in request.columns:
            categories = frame.loc[mask, column].dropna().unique()
            if len(categories) > request.transform.max_categories:
                raise FeatureError("训练分区类别数超过用户声明上限。")
            generated.extend(f"{column}_{category}" for category in categories)
    if len(set(generated)) != len(generated) or retained.intersection(generated):
        raise FeatureError("预处理生成的列名与已有字段冲突，请先明确重命名。")
    if request.labels:
        if inferred_label_mask(frame.loc[mask]).any():
            raise FeatureError("WOE 观察标签声明与已记录的推断来源冲突。")
        labels = frame.loc[mask, request.labels.target_col]
        if (labels.isna().any() and request.labels.missing_policy == "reject") or not labels.dropna().isin([0, 1]).all():
            raise FeatureError("WOE 拟合标签须为 0/1，缺失标签必须明确排除或先修复。")
        if labels.dropna().nunique() != 2:
            raise FeatureError("WOE 拟合成员须同时包含好、坏两类观察标签。")
    parent = load_preprocessing_state(registry, dataset.id)
    if request.fit.scope == "training" and parent.steps:
        if parent.assurance not in {"training_only", "row_local"}:
            raise FeatureError("上游预处理包含全量探索或未认证参数，请从原始数据按训练分区重新拟合。")
        parent = training_preprocessing_state(registry, dataset.id, split_col=request.fit.split_col,
                                              train_values=request.fit.train_values)
    fit = fitting_evidence(frame, inputs, tool=operation, dataset_id=dataset.id)
    fit.pop("membership")
    if (_digest(asdict(registry.get(dataset.id))) != _digest(asdict(dataset))
            or _digest(data_workspace_snapshot_to_dict(DataWorkspaceRepository(settings.db_path).get_or_default(task_id))) != _digest(data_workspace_snapshot_to_dict(workspace))):
        raise FeatureError("预处理来源在准备期间变化，请重新发起。")
    return {
        "schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(exclude_none=True),
        "dataset_sha256": _digest(asdict(dataset)), "workspace_sha256": _digest(data_workspace_snapshot_to_dict(workspace)),
        "parent_preprocessing_sha256": _digest(asdict(parent)), "fit": fit,
        "parent_preprocessing_assurance": parent.assurance,
        "label_statistics_rows": int(labels.notna().sum()) if request.labels else None,
        "missing_label_semantics": ("exclude_from_label_statistics_only; unsupervised_edges_use_all_fit_features"
                                    if request.labels and request.labels.missing_policy == "exclude_from_label_statistics" else "not_applicable"),
        "label_declaration_status": "unverified" if request.labels else "not_applicable",
        "historical_availability": "not_established",
    }


def prepare_preprocessing(settings, task_id, request):
    binding = capture_preprocessing_review(settings, task_id, request)
    operation, inputs = request.tool_inputs()
    return {"template_id": "feature_preprocessing_" + operation,
            "slots": {**inputs, "preprocessing_review": binding}}


def _validate(settings, task_id, operation, inputs, expected):
    if not isinstance(expected, dict) or expected.get("schema_version") != SCHEMA:
        raise FeatureError("预处理审阅绑定无效。")
    request = parse_preprocessing_request(expected.get("request"))
    tool, compiled = request.tool_inputs()
    if operation != tool or _digest(inputs) != _digest(compiled):
        raise FeatureError("预处理参数与审阅定义不一致。")
    current = capture_preprocessing_review(settings, task_id, request)
    if _digest(current) != _digest(expected):
        raise FeatureError("预处理数据、工作区或参数来源在审阅后变化。")
    return current


def parse_preprocessing_request(value):
    from marvis.feature.date_contracts import DateDerivationRequest
    model = DateDerivationRequest if (value or {}).get("transform", {}).get("operation") == "derive_date_features" else PreprocessingRequest
    return model.model_validate(value)


def _capture_dates(settings, task_id, request, registry, workspace, dataset, frame, inputs):
    from marvis.feature.derived_preprocessing import derive_with_parameters
    counts = []
    _, outputs, _, _ = derive_with_parameters(frame, inputs["recipe"], dataset_id=dataset.id,
                                              target_col=dataset.target_col, date_diagnostics=counts)
    parent = load_preprocessing_state(registry, dataset.id)
    if (_digest(asdict(registry.get(dataset.id))) != _digest(asdict(dataset))
            or _digest(data_workspace_snapshot_to_dict(DataWorkspaceRepository(settings.db_path).get_or_default(task_id)))
            != _digest(data_workspace_snapshot_to_dict(workspace))):
        raise FeatureError("日期衍生来源在准备期间变化，请重新发起。")
    return {"schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(exclude_none=True),
            "dataset_sha256": _digest(asdict(dataset)), "workspace_sha256": _digest(data_workspace_snapshot_to_dict(workspace)),
            "parent_preprocessing_sha256": _digest(asdict(parent)), "parent_preprocessing_assurance": parent.assurance,
            "date_diagnostics": counts, "new_columns": outputs, "row_count": len(frame),
            "label_declaration_status": "not_applicable", "historical_availability": "not_established",
            "time_use_declaration_status": "unverified"}


def reviewed_preprocessing(operation):
    """Scope a commit guard to one Tool invocation, including subprocess calls."""
    def decorate(function):
        @wraps(function)
        def run(inputs, ctx):
            if "preprocessing_review" not in inputs:
                return function(inputs, ctx)
            expected = inputs["preprocessing_review"]
            raw = {key: value for key, value in inputs.items() if key != "preprocessing_review"}
            settings = build_settings(ctx.workspace)
            current = _validate(settings, ctx.task_id, operation, raw, expected)
            token = _ACTIVE_REVIEW.set((settings, ctx.task_id, operation, raw, current))
            try:
                output = function(raw, ctx)
                output["preprocessing_context"] = current
                return output
            finally:
                _ACTIVE_REVIEW.reset(token)
        return run
    return decorate


def review_at_commit():
    """Called under the dataset writer transaction, before publication."""
    active = _ACTIVE_REVIEW.get()
    if active is None:
        return None
    current = _validate(*active)
    return {"schema_version": SCHEMA, "binding_sha256": _digest(current),
            "request": current["request"], "label_declaration_status": current["label_declaration_status"],
            "historical_availability": current["historical_availability"]}
