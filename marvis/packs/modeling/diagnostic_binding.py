"""Authenticated identities for reviewed, read-only model diagnostics.

The binding proves local identity and a recorded feature-value space. It does
not prove label maturity, source authenticity or suitability for production.
"""

from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
import hashlib
import math
import re
from tempfile import TemporaryDirectory

import numpy as np

from marvis.data.preprocessing_evidence import load_preprocessing_state
from marvis.data.authenticated_snapshot import materialize_authenticated_file_snapshot
from marvis.data.registry import AuthenticatedDatasetBinding
from marvis.packs.modeling._runtime import _artifact_base_dir
from marvis.packs.modeling.errors import ModelingError
from marvis.packs.modeling.monitor_binding import _registry, monitoring_binding_hash
from marvis.packs.modeling.producer_receipts import canonical, load_receipt
from marvis.packs.strategy.diagnostic_binding import diagnostic_workspace_digest
from marvis.repositories.modeling import ModelingRepository


SCHEMA = "model-diagnostic-binding.v1"
OPERATIONS = {"feature_csi_trend", "segment_value_evaluation"}
_MONTH = re.compile(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])\Z")


def _digest(value):
    return monitoring_binding_hash(value)


def _inputs(inputs):
    return {key: value for key, value in inputs.items() if key != "diagnostic_binding"}


def _membership_sha256(mask):
    mask = np.asarray(mask, dtype=bool)
    return hashlib.sha256(len(mask).to_bytes(8, "big") + np.packbits(mask, bitorder="little").tobytes()).hexdigest()


def _model(settings, task_id, experiment_id):
    repo = ModelingRepository(settings.db_path)
    experiment = repo.get_experiment(experiment_id)
    if experiment is None or experiment.task_id != task_id or not experiment.artifact_id:
        raise ModelingError("诊断实验不属于当前任务或尚无训练产物。")
    artifact = repo.get_model_artifact(experiment.artifact_id)
    if artifact is None or artifact.experiment_id != experiment.id:
        raise ModelingError("诊断模型与实验绑定已变化。")
    if experiment.config.target_type != "binary":
        raise ModelingError("当前模型诊断入口仅支持二分类实验。")
    receipt, snapshots = load_receipt(
        settings.db_path, experiment, artifact, _artifact_base_dir(settings, task_id),
    )
    return repo, experiment, artifact, receipt, snapshots


def _source(registry, task_id, dataset_id):
    dataset = registry.get(dataset_id)
    if dataset.task_id != task_id:
        raise ModelingError("诊断数据不属于当前任务。")
    identity = _digest(asdict(dataset))
    source = registry.resolve_verified_path(dataset_id)
    relative = f"_cas/{dataset.content_hash}/{dataset.content_hash}.parquet"
    # Use the existing authenticated byte-snapshot primitive without changing
    # the registry row. Publication revalidation runs inside the plan's write
    # transaction, so attempting another CAS-row pin would deadlock that DB.
    path = materialize_authenticated_file_snapshot(
        source, root=registry.datasets_root, expected_sha256=dataset.content_hash,
        destination=registry.datasets_root / relative,
    )
    if _digest(asdict(registry.get(dataset_id))) != identity:
        raise ModelingError("诊断数据登记身份在认证时发生变化。")
    bound = AuthenticatedDatasetBinding(
        dataset_id=dataset.id, task_id=task_id, content_hash=dataset.content_hash,
        relative_path=relative, path=path, row_count=dataset.row_count,
    )
    return bound, {
        "dataset_id": dataset.id, "content_hash": bound.content_hash,
        "identity_sha256": identity,
    }


def _feature_space(registry, dataset_id, experiment, artifact):
    # The exact training input is already in the baseline's value space. An
    # arbitrary same-named raw table is not: require its authenticated fitted
    # transform receipt and equality of the entire frozen parameter chain.
    if dataset_id == experiment.config.dataset_id:
        return {"mode": "original_experiment_frame", "preprocessing_sha256": _digest(
            artifact.params.get("preprocessing_steps") or []), "evidence_id": None}
    training = load_preprocessing_state(registry, experiment.config.dataset_id)
    current = load_preprocessing_state(registry, dataset_id)
    frozen = artifact.params.get("preprocessing_steps") or []
    expected_evidence = artifact.params.get("preprocessing_evidence") or {}
    if (not training.artifact_id or not current.artifact_id or not frozen
            or training.artifact_id != expected_evidence.get("artifact_id")
            or training.content_hash != expected_evidence.get("content_hash")
            or training.assurance not in {"training_only", "row_local"}
            or current.assurance not in {"training_only", "row_local"}
            or canonical(training.steps) != canonical(frozen)
            or canonical(current.steps) != canonical(frozen)):
        raise ModelingError(
            "无法认证月表与训练基准的特征值空间一致；请选择原实验数据或带相同冻结预处理凭据的数据。"
            "仅同名字段、用户声明或未认证原始表不足以建立可比性。"
        )
    return {"mode": "authenticated_frozen_transform", "preprocessing_sha256": _digest(frozen),
            "evidence_id": current.artifact_id, "evidence_content_hash": current.content_hash}


def diagnostic_month_frames(registry, inputs, bindings):
    """Return exact month members from authenticated snapshots; never guess."""
    single = inputs.get("dataset_id")
    multiple = inputs.get("dataset_ids")
    month_col = inputs.get("month_col")
    months = inputs.get("months")
    features = inputs["feature_cols"]
    if bool(single) == bool(multiple):
        raise ModelingError("CSI 诊断需且只能选择单表或逐月多表一种输入。")
    if single:
        if not month_col or months is not None:
            raise ModelingError("单表 CSI 诊断必须明确月份列，不能混入月份数组。")
        source_pairs = [(single, None)]
    else:
        if (not months or len(months) != len(multiple) or len(set(months)) != len(months)
                or len(set(multiple)) != len(multiple) or any(not _MONTH.fullmatch(m) for m in months)):
            raise ModelingError("逐月数据与 YYYY-MM 月份必须一一对应且不能重复。")
        source_pairs = list(zip(multiple, months, strict=True))
    frames, members = [], []
    for dataset_id, declared_month in source_pairs:
        columns = list(dict.fromkeys([*features, *([month_col] if month_col else [])]))
        bound = bindings[dataset_id]
        missing = set(columns) - set(registry.authenticated_binding_column_names(bound))
        if missing:
            raise ModelingError("CSI 数据缺少字段：" + "、".join(sorted(missing)))
        frame = registry.read_authenticated_binding_snapshot(bound, columns=columns)
        if month_col:
            values = frame[month_col]
            if values.isna().any() or not values.map(lambda v: isinstance(v, str) and bool(_MONTH.fullmatch(v))).all():
                raise ModelingError("月份列必须逐行提供有效 YYYY-MM，不能缺失、推断或取首行。")
            if declared_month is not None and not values.eq(declared_month).all():
                raise ModelingError("逐月表含有不属于声明月份的行，请核对月份映射。")
        group_months = [declared_month] if declared_month is not None else sorted(frame[month_col].unique())
        for month in group_months:
            mask = np.ones(len(frame), dtype=bool) if declared_month is not None else frame[month_col].eq(month).to_numpy()
            group = frame.loc[mask].copy()
            frames.append((month, group))
            members.append({"dataset_id": dataset_id, "month": month, "row_count": len(group),
                            "membership_sha256": _membership_sha256(mask)})
    if not frames:
        raise ModelingError("CSI 单表没有可审阅的月份成员。")
    if len({month for month, _ in frames}) != len(frames):
        raise ModelingError("CSI 月份不能重复。")
    return sorted(frames, key=lambda pair: pair[0]), sorted(members, key=lambda row: row["month"])


def capture_model_diagnostic_binding(settings, task_id, operation, inputs, declarations, *, expected_workspace=None):
    if operation not in OPERATIONS:
        raise ModelingError("不支持的模型诊断操作。")
    workspace = diagnostic_workspace_digest(settings.db_path, task_id)
    if expected_workspace is not None and workspace != expected_workspace:
        raise ModelingError("活动数据或字段语义在解析诊断期间发生变化，请重新发起。")
    repo, experiment, artifact, receipt, _ = _model(settings, task_id, inputs["experiment_id"])
    registry = _registry(settings)
    original, original_identity = _source(registry, task_id, experiment.config.dataset_id)
    dataset_ids = [inputs["dataset_id"]] if inputs.get("dataset_id") else list(inputs.get("dataset_ids") or [])
    if not dataset_ids or len(set(dataset_ids)) != len(dataset_ids):
        raise ModelingError("请提供唯一明确的诊断数据。")
    sources, bindings, spaces = [], {}, []
    for dataset_id in dataset_ids:
        bound, source = _source(registry, task_id, dataset_id)
        bindings[dataset_id] = bound
        sources.append(source)
        spaces.append({"dataset_id": dataset_id, **_feature_space(registry, dataset_id, experiment, artifact)})
    if operation == "segment_value_evaluation":
        if (declarations.get("label_encoding") != "1=bad,0=good"
                or declarations.get("missing_label_policy") != "exclude"
                or not str(declarations.get("label_source") or "").strip()):
            raise ModelingError("缺少明确的 1坏0好、观察标签来源或缺失标签排除声明。")
        if (type(inputs.get("min_group_rows")) is not int or not 2 <= inputs["min_group_rows"] <= 10000000
                or type(inputs.get("max_segments")) is not int or not 1 <= inputs["max_segments"] <= 500
                or inputs.get("missing_segment_policy") not in {"separate", "exclude"}):
            raise ModelingError("分群样本下限、数量上限或缺失分群处理无效。")
        if (dataset_ids != [experiment.config.dataset_id] or inputs.get("artifact_id") != artifact.id
                or inputs.get("target_col") != experiment.config.target_col
                or inputs.get("split_col") != experiment.config.split_col
                or inputs.get("split") not in {"test", "oot"}
                or inputs["split"] not in experiment.config.split_values
                or canonical(inputs.get("split_value")) != canonical(experiment.config.split_values[inputs["split"]])
                or canonical(inputs.get("split_value")) == canonical(experiment.config.split_values.get("train"))):
            raise ModelingError("分群诊断仅接受原实验数据和明确 test/OOT 分区，不能改目标或回退训练集。")
        cols = list(dict.fromkeys([*artifact.feature_list, inputs["target_col"], inputs["split_col"], inputs["segment_col"]]))
        if set(cols) - set(registry.authenticated_binding_column_names(original)):
            raise ModelingError("分群字段、模型特征或评估口径不在原实验数据中。")
        from marvis.data.inferred_labels import INFERENCE_PROVENANCE_COLUMNS, inferred_label_mask
        available = set(registry.authenticated_binding_column_names(original))
        frame = registry.read_authenticated_binding_snapshot(original, columns=list(dict.fromkeys([
            *cols, *(col for col in INFERENCE_PROVENANCE_COLUMNS if col in available),
        ])))
        labels = frame[inputs["target_col"]]
        if not labels.dropna().isin([0, 1]).all():
            raise ModelingError("分群标签必须明确编码为 1 坏、0 好，未知编码不能作为好样本。")
        selected = frame[inputs["split_col"]].eq(inputs["split_value"])
        if not selected.any():
            raise ModelingError("请求的评估分区没有样本；不会回退训练集或全量数据。")
        if inferred_label_mask(frame.loc[selected]).any():
            raise ModelingError("评估分区含已标识推断标签，不能作为观察标签诊断；请先提供真实观察评估分区。")
        if frame.loc[selected, inputs["segment_col"]].dropna().astype(str).isin(["(missing)", "__default__"]).any():
            raise ModelingError("分群值含诊断保留名称 (missing) 或 __default__，请先明确分群编码。")
        members = [{"dataset_id": original.dataset_id, "split": inputs["split"],
                    "row_count": int(selected.sum()), "membership_sha256": _membership_sha256(selected)}]
    else:
        thresholds = inputs.get("thresholds")
        if (not isinstance(thresholds, dict) or set(thresholds) != {"warn", "fail"}
                or any(type(value) not in {int, float} or not math.isfinite(value) for value in thresholds.values())
                or not 0 <= thresholds["warn"] < thresholds["fail"]):
            raise ModelingError("CSI 技术阈值需同时提供有限 warn/fail，且 0 <= warn < fail。")
        if not str(declarations.get("source_declaration") or "").strip():
            raise ModelingError("CSI 诊断缺少数据来源和月份口径声明。")
        baseline = artifact.baseline_distributions or {}
        from marvis.feature.metrics import PSI_VERSION
        from marvis.packs.modeling.monitor_tools import _baseline_psi_version, _versioned_distribution
        version = _baseline_psi_version(baseline)
        features = inputs.get("feature_cols") or []
        if not features or len(set(features)) != len(features) or set(features) - set(artifact.feature_list):
            raise ModelingError("CSI 特征必须明确、非空且属于该模型。")
        baselines = baseline.get("feature_distributions") or {}
        for feature in features:
            distribution = baselines.get(feature) or {}
            edges = distribution.get("quantile_edges") or []
            numeric_edges = np.asarray(edges, dtype=float)
            if (len(edges) < 2 or np.isnan(numeric_edges).any() or (np.diff(numeric_edges) < 0).any()
                    or (version == PSI_VERSION and not distribution.get("bin_proportions"))):
                raise ModelingError("CSI 训练基准缺少特征边界或分布：" + feature)
            if version == PSI_VERSION:
                _versioned_distribution(distribution, len(edges) - 1)
        _, members = diagnostic_month_frames(registry, inputs, bindings)
    if (_digest(asdict(repo.get_experiment(experiment.id))) != _digest(asdict(experiment))
            or _digest(asdict(repo.get_model_artifact(artifact.id))) != _digest(asdict(artifact))
            or diagnostic_workspace_digest(settings.db_path, task_id) != workspace):
        raise ModelingError("诊断来源在准备期间发生变化，请重新发起。")
    return {
        "schema_version": SCHEMA, "task_id": task_id, "operation": operation,
        "experiment_id": experiment.id, "experiment_sha256": _digest(asdict(experiment)),
        "artifact_id": artifact.id, "artifact_sha256": _digest(asdict(artifact)),
        "baseline_sha256": _digest(artifact.baseline_distributions),
        "producer_receipt_id": receipt["id"], "files": receipt["provenance"]["files"],
        "original_dataset": original_identity, "datasets": sources, "feature_spaces": spaces,
        "members": members, "workspace_sha256": workspace, "inputs_sha256": _digest(_inputs(inputs)),
        "declarations": dict(declarations), "declaration_status": "unverified",
        "label_maturity": "unknown", "acceptance": "evidence_only",
    }


@contextmanager
def authenticated_model_diagnostic(settings, task_id, operation, inputs):
    """Keep authenticated model bytes private through the complete read-only run."""
    expected = inputs.get("diagnostic_binding")
    if not isinstance(expected, dict):
        raise ModelingError("模型诊断缺少已确认的来源绑定。")
    current = capture_model_diagnostic_binding(
        settings, task_id, operation, _inputs(inputs), expected.get("declarations") or {},
        expected_workspace=expected.get("workspace_sha256"),
    )
    if canonical(current) != canonical(expected):
        raise ModelingError("模型、基准或数据在审阅后发生变化，请重新确认诊断。")
    _, experiment, artifact, receipt, snapshots = _model(settings, task_id, current["experiment_id"])
    if (_digest(asdict(artifact)) != current["artifact_sha256"]
            or _digest(asdict(experiment)) != current["experiment_sha256"]
            or canonical(receipt["provenance"]["files"]) != canonical(current["files"])):
        raise ModelingError("诊断模型在加载前发生变化。")
    registry = _registry(settings)
    bindings = {}
    for row in current["datasets"]:
        bound, identity = _source(registry, task_id, row["dataset_id"])
        if canonical(identity) != canonical(row):
            raise ModelingError("诊断数据在读取前发生变化。")
        bindings[row["dataset_id"]] = bound
    with TemporaryDirectory(prefix="marvis-diagnostic-model-") as directory:
        root = Path(directory)
        for name, data in snapshots.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        yield registry, bindings, experiment, artifact, root
        after = capture_model_diagnostic_binding(settings, task_id, operation, _inputs(inputs), current["declarations"])
        if canonical(after) != canonical(current):
            raise ModelingError("诊断执行期间来源发生变化，结果不作为本次确认的证据。")
