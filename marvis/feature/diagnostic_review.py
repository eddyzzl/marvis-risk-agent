"""Authenticate reviewed diagnostic source and members before/after measurement."""
from dataclasses import asdict

import numpy as np

from marvis.data.backend import DataBackend
from marvis.data.preprocessing_evidence import _digest, load_preprocessing_state
from marvis.data.registry import DatasetRegistry
from marvis.data.workspace import data_workspace_snapshot_to_dict
from marvis.feature.binning_diagnostic import inspect_inputs, measure_binning
from marvis.feature.diagnostic_contracts import (
    CorrelationDiagnosticRequest, FeatureDiagnosticRequest, PsiDiagnosticRequest, parse_feature_diagnostic_request,
)
from marvis.feature.errors import FeatureError
from marvis.feature.population_diagnostics import (
    correlation_members, measure_correlation, measure_psi, numeric_values, psi_members,
)
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository
from marvis.settings import build_settings

SCHEMA = "reviewed-feature-diagnostic.v1"
TEMPLATES = {
    "bin_feature": "feature_diagnostic_bin_feature",
    "compute_psi": "feature_diagnostic_compute_psi",
    "correlation_analysis": "feature_diagnostic_correlation",
}


def _member(dataset, mask, labels=None):
    out = {"rows": int(mask.sum())}
    if labels is not None:
        out["label_rows"] = int(np.isfinite(labels[mask]).sum())
    out["membership_sha256"] = _digest({"source": dataset.content_hash, "positions": np.flatnonzero(mask).tolist()})
    return out


def _binning_evidence(frame, request, dataset):
    values, labels, fit, evaluations, _sentinels = inspect_inputs(frame, request)
    constants = {"woe_laplace_smoothing": 0.5, "missing_features": "separate_bin"}
    if request.binning.method == "tree":
        constants["tree_min_samples_leaf"] = 0.05
    if request.binning.method == "chimerge":
        constants.update(chimerge_min_pvalue=0.05, chimerge_initial_bin_limit=100)
    members = {"fit": _member(dataset, fit, labels),
               "evaluations": {key: _member(dataset, mask, labels) for key, mask in evaluations.items()}}
    return members, {"algorithm_constants": constants, "finite_fit_values": int(np.isfinite(values[fit]).sum())}


def _psi_evidence(frame, request, dataset):
    numeric_values(frame, request.feature, request.sentinel_values)
    base, compare = psi_members(frame, request)
    members = {"base": _member(dataset, base), "compare": _member(dataset, compare),
               "overlap_rows": int((base & compare).sum())}
    constants = {"base_binning": "equal_frequency_on_base_population", "missing_features": "separate_bin",
                 "psi_smoothing": 1e-6}
    return members, {"algorithm_constants": constants}


def _correlation_evidence(frame, request, dataset):
    for feature in request.features:
        numeric_values(frame, feature, request.sentinel_values)
    constants = {"pairwise": "complete_pairs_per_feature_pair", "vif": "linear_ols_listwise_complete_rows",
                 "vif_min_complete_rows": "max(30, 2 x usable features)"}
    return {"members": _member(dataset, correlation_members(frame, request))}, {"algorithm_constants": constants}


_EVIDENCE = {FeatureDiagnosticRequest: _binning_evidence, PsiDiagnosticRequest: _psi_evidence,
             CorrelationDiagnosticRequest: _correlation_evidence}


def _capture(settings, task_id, request):
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    workspace_repo = DataWorkspaceRepository(settings.db_path)
    workspace = workspace_repo.get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise FeatureError("诊断工作区版本已变化，请刷新后重新发起。")
    dataset = registry.get(request.dataset_id)
    if dataset.task_id != task_id or dataset.content_hash != request.content_hash:
        raise FeatureError("诊断来源不属于当前任务或内容版本已变化。")
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    members, extra = _EVIDENCE[type(request)](frame, request, dataset)
    parent = load_preprocessing_state(registry, dataset.id)
    source_hash = _digest(asdict(dataset))
    workspace_hash = _digest(data_workspace_snapshot_to_dict(workspace))
    registry.resolve_verified_path(dataset.id)
    if source_hash != _digest(asdict(registry.get(dataset.id))) or workspace_hash != _digest(data_workspace_snapshot_to_dict(workspace_repo.get_or_default(task_id))):
        raise FeatureError("诊断来源在准备期间变化，请重新发起。")
    context = {"schema_version": SCHEMA, "task_id": task_id, "request": request.model_dump(exclude_none=True),
        "dataset_sha256": source_hash, "workspace_sha256": workspace_hash, "members": members,
        "parent_preprocessing_sha256": _digest(asdict(parent)), "parent_preprocessing_assurance": parent.assurance,
        "historical_independence": "not_established"}
    if isinstance(request, FeatureDiagnosticRequest):
        context["label_declaration_status"] = "unverified"
    return frame, {**context, **extra}


def capture_feature_diagnostic(settings, task_id, request):
    return _capture(settings, task_id, request)[1]


def prepare_feature_diagnostic(settings, task_id, request):
    return {"template_id": TEMPLATES[request.operation],
            "slots": {**request.tool_inputs(), "diagnostic_review": capture_feature_diagnostic(settings, task_id, request)}}


def _run_reviewed(inputs, ctx, operation, measure):
    expected = inputs.get("diagnostic_review")
    if not isinstance(expected, dict) or expected.get("schema_version") != SCHEMA or expected.get("task_id") != ctx.task_id:
        raise FeatureError("诊断审阅绑定无效。")
    raw_request = expected.get("request")
    if not isinstance(raw_request, dict) or raw_request.get("operation") != operation:
        raise FeatureError("诊断审阅绑定无效。")
    request = parse_feature_diagnostic_request(raw_request)
    raw = {key: value for key, value in inputs.items() if key != "diagnostic_review"}
    if _digest(raw) != _digest(request.tool_inputs()):
        raise FeatureError("诊断参数与已审阅定义不一致。")
    settings = build_settings(ctx.workspace)
    frame, current = _capture(settings, ctx.task_id, request)
    if _digest(current) != _digest(expected):
        raise FeatureError("诊断数据、工作区或上游参数在审阅后变化。")
    result = measure(frame, request, current["members"])
    if _digest(capture_feature_diagnostic(settings, ctx.task_id, request)) != _digest(expected):
        raise FeatureError("诊断来源在计算期间变化，结果未发布。")
    result["diagnostic_context"] = current
    return result


def run_reviewed_binning(inputs, ctx, *, edge_builder):
    return _run_reviewed(inputs, ctx, "bin_feature",
                         lambda frame, request, members: measure_binning(frame, request, members, edge_builder=edge_builder))


def run_reviewed_psi(inputs, ctx):
    return _run_reviewed(inputs, ctx, "compute_psi", measure_psi)


def run_reviewed_correlation(inputs, ctx):
    return _run_reviewed(inputs, ctx, "correlation_analysis", measure_correlation)
