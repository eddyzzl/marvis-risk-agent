"""Task-bound local HTTP scoring of registered artifacts."""

from fastapi import APIRouter, HTTPException, Request, Response

from marvis.api_task_helpers import get_task_or_404
from marvis.data.errors import DataLayerError, DatasetContentDriftError
from marvis.institution.policy import current_actor
from marvis.institution.store import IdentityError
from marvis.modeling_holdout.contracts import HoldoutError
from marvis.packs.modeling.errors import ModelingError
from marvis.production_governance.router import _local_principal_id
from marvis.repositories.tasks import TaskRepository

from .contracts import BatchRequest, PredictionRequest, ScoringError
from .model import describe, registered_model
from .service import predict, read_run, run_batch

router = APIRouter(prefix="/api/tasks/{task_id}/scoring", tags=["local-scoring"])


def _call(request, task, fn):
    settings = request.app.state.settings
    get_task_or_404(TaskRepository(settings.db_path), task)
    actor = current_actor(settings.db_path) or _local_principal_id(request)
    try:
        return fn(settings, actor)
    except (ScoringError, HoldoutError, IdentityError) as exc:
        raise HTTPException(exc.status, detail={"code": exc.code}) from None
    except DatasetContentDriftError:
        raise HTTPException(
            409, detail={"code": "scoring_dataset_version_changed"}
        ) from None
    except (
        ValueError,
        KeyError,
        OSError,
        RuntimeError,
        DataLayerError,
        ModelingError,
    ) as exc:
        raise HTTPException(
            422, detail={"code": "scoring_evidence_or_input_invalid"}
        ) from exc


@router.get("/models/{artifact_id}")
def model_version(task_id: str, artifact_id: str, request: Request):
    return _call(
        request,
        task_id,
        lambda settings, _: describe(registered_model(settings, task_id, artifact_id)),
    )


@router.post("/batches")
def submit(task_id: str, payload: BatchRequest, request: Request):
    return _call(
        request,
        task_id,
        lambda settings, actor: run_batch(settings, task_id, actor, payload),
    )


@router.get("/batches/{request_id}")
def receipt(task_id: str, request_id: str, request: Request):
    return _call(
        request,
        task_id,
        lambda settings, actor: read_run(settings, task_id, request_id, actor)[0],
    )


@router.get("/batches/{request_id}/download")
def download(task_id: str, request_id: str, request: Request):
    _, body = _call(
        request,
        task_id,
        lambda settings, actor: read_run(
            settings, task_id, request_id, actor, column="result"
        ),
    )
    return Response(
        body,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="scores.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/batches/{request_id}/predict")
def single(task_id: str, request_id: str, payload: PredictionRequest, request: Request):
    return _call(
        request,
        task_id,
        lambda settings, actor: predict(
            settings, task_id, request_id, actor, payload.features
        ),
    )
