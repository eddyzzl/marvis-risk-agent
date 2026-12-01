"""Bind a servicing assessment to a task, a data revision and a reviewed declaration."""

from dataclasses import asdict
import hashlib
import hmac
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from marvis.data.backend import DataBackend
from marvis.data.fitted_input_time import _row_times
from marvis.data.preprocessing_evidence import _digest, load_preprocessing_state
from marvis.data.registry import DatasetRegistry
from marvis.data.workspace import data_workspace_snapshot_to_dict
from marvis.decision_twin._canonical import canonical_json, content_hash, parse_datetime, utc_datetime
from marvis.institution.policy import authorize, current_actor
from marvis.packs.strategy.post_loan_limits import LimitAdjustmentRequest
from marvis.packs.strategy.post_loan_warning import EarlyWarningRequest
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository
from marvis.risk_context.event_contracts import Hash, Id


TEMPLATES = {"early_warning": "post_loan_early_warning", "limit_adjustment": "post_loan_limit_adjustment",
             "collection_scorecard": "post_loan_collection_scorecard"}
SCHEMA = "post-loan-assessment-review.v1"


class PostLoanAssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    operation: Literal["early_warning", "limit_adjustment"]
    dataset_id: Id
    content_hash: Hash
    workspace_revision: StrictInt = Field(ge=0)
    declaration: dict[str, Any]


def _registry(settings):
    return DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)


def _signature(settings, body):
    key = settings.plugin_admin_token_path.read_bytes().strip()
    if not key:
        raise ValueError("post_loan_review_authority_unavailable")
    return hmac.new(key, (SCHEMA + canonical_json(body)).encode(), hashlib.sha256).hexdigest()


def _fields(request):
    if request.operation == "early_warning":
        spec = EarlyWarningRequest.model_validate(request.declaration)
        predictors = spec.predictor_columns
        required = spec.required_columns
    else:
        spec = LimitAdjustmentRequest.model_validate(request.declaration)
        required = spec.required_columns
        predictors = required - {spec.account_col, spec.known_at_col, spec.observation_at_col}
    return spec, predictors, required


def _time_evidence(registry, request, spec, predictors, frame):
    from datetime import datetime

    fields, _, artifacts = _row_times(registry, request.dataset_id, ())
    observed = frame[spec.observation_at_col].tolist()
    applicable = None if request.operation == "early_warning" else parse_datetime(spec.observation_at, "observation_at")
    anchors = [utc_datetime(v, "observation_at") if isinstance(v, datetime) else parse_datetime(v, "observation_at")
               for v in observed]
    known_cells = 0
    for col in sorted(predictors):
        bound = fields[col]
        if bound.known:
            for known, at in zip(bound.times, anchors, strict=True):
                if known is None or (applicable is not None and applicable != at):
                    continue
                if known > at:
                    raise ValueError("post_loan_recorded_input_after_observation")
                known_cells += 1
    return {"recorded_input_cells_checked": known_cells, "lineage_artifact_ids": sorted(artifacts),
            "availability_basis": "user_declared", "historical_independence": "not_established"}


def _capture(settings, task_id, request):
    authorize(settings.db_path, "task", task_id, "write")
    workspace = DataWorkspaceRepository(settings.db_path).get_or_default(task_id)
    if workspace.revision != request.workspace_revision:
        raise ValueError("post_loan_workspace_changed")
    registry = _registry(settings)
    dataset = registry.get(request.dataset_id)
    if dataset.task_id != task_id or dataset.content_hash != request.content_hash:
        raise ValueError("post_loan_source_changed")
    spec, predictors, required = _fields(request)
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, preserve_integer_values=True)
    if frame.columns.has_duplicates or not required <= set(frame.columns):
        raise ValueError("post_loan_declared_columns_missing")
    timing = _time_evidence(registry, request, spec, predictors, frame)
    preprocessing = load_preprocessing_state(registry, request.dataset_id)
    if _digest(asdict(dataset)) != _digest(asdict(registry.get(request.dataset_id))):
        raise ValueError("post_loan_source_changed")
    body = {
        "schema_version": SCHEMA, "task_id": task_id, "actor_id": current_actor(settings.db_path),
        "request": request.model_dump(mode="json"), "source_rows": dataset.row_count,
        "dataset_sha256": _digest(asdict(dataset)), "workspace_sha256": content_hash(data_workspace_snapshot_to_dict(workspace)),
        "preprocessing_sha256": _digest(asdict(preprocessing)), "time_evidence": timing,
    }
    return body, frame, dataset


def prepare_post_loan_assessment(settings, task_id, request):
    request = PostLoanAssessmentRequest.model_validate(request)
    body, _, _ = _capture(settings, task_id, request)
    return {"template_id": TEMPLATES[request.operation],
            "slots": {"post_loan_review": {**body, "signature": _signature(settings, body)}}}


def authenticated_assessment(settings, task_id, review):
    if not isinstance(review, dict) or not isinstance(review.get("signature"), str):
        raise ValueError("post_loan_review_invalid")
    body = {key: value for key, value in review.items() if key != "signature"}
    if (body.get("schema_version") != SCHEMA or body.get("task_id") != task_id
            or not hmac.compare_digest(_signature(settings, body), review["signature"])):
        raise ValueError("post_loan_review_invalid")
    request = PostLoanAssessmentRequest.model_validate(body["request"])
    current, frame, binding = _capture(settings, task_id, request)
    if content_hash(current) != content_hash(body):
        raise ValueError("post_loan_review_stale")
    return request, frame, binding


def validate_post_loan_review(settings, task_id, review):
    authenticated_assessment(settings, task_id, review)
