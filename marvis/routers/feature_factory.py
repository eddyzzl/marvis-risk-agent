"""Read/download only. Factory execution stays in the confirmed native workflow."""

import sqlite3

from fastapi import APIRouter, Request

from marvis.errors import domain_error
from marvis.download_snapshot import attachment_response
from marvis.production_governance.router import _local_principal_id
from marvis.risk_context.feature_factory_service import FeatureFactoryError, FeatureFactoryInput, FeatureFactoryService


router = APIRouter(prefix="/api/tasks/{task_id}/feature-factory/requests", tags=["feature-factory"])


def _error(exc):
    known = isinstance(exc, FeatureFactoryError)
    raise domain_error(exc.status if known else 403 if isinstance(exc, PermissionError) else 409, {
        "code": exc.code if known else "feature_factory_material_invalid",
        "message": "当前会话、来源或结果未通过核验，请刷新并检查原任务。",
    }) from None


@router.get("/{request_id}")
def read_request(task_id: str, request_id: str, proposal_hash: str, request: Request):
    actor = _local_principal_id(request)
    try:
        inputs = FeatureFactoryInput(request_id=request_id, proposal_hash=proposal_hash)
        return FeatureFactoryService(request.app.state.settings, initialize=False).read(task_id, inputs, actor)
    except (ValueError, RuntimeError, KeyError, OSError, sqlite3.Error) as exc:
        _error(exc)


@router.get("/{request_id}/download/{kind}")
def download(task_id: str, request_id: str, kind: str, proposal_hash: str, request: Request):
    actor = _local_principal_id(request)
    try:
        inputs = FeatureFactoryInput(request_id=request_id, proposal_hash=proposal_hash)
        snapshot, size = FeatureFactoryService(request.app.state.settings, initialize=False).download_snapshot(task_id, inputs, actor, kind)
    except (ValueError, RuntimeError, KeyError, OSError, sqlite3.Error) as exc:
        _error(exc)
    return attachment_response(snapshot, content_length=size, range_header=request.headers.get("range"),
                               filename="detail-features.parquet" if kind == "table" else "detail-feature-evidence.json",
                               media_type="application/vnd.apache.parquet" if kind == "table" else "application/json")
