"""Task-scoped two-person authorization for preregistered local trial enrollment."""

from fastapi import APIRouter, Query, Request

from marvis.errors import conflict, domain_error, not_found
from marvis.decision_twin.trial_design import (
    TrialApproval,
    TrialDesign,
    TrialEnrollment,
)
from marvis.decision_twin.trials import RandomizedTrials
from marvis.production_governance.router import _local_principal_id
from marvis.reference_decision.contracts import DecisionError
from marvis.risk_context.source_contracts import SourceError
from marvis.routers.trial_feedback import router as feedback_router

router = APIRouter(
    prefix="/tasks/{task_id}/randomized-trials", tags=["randomized-trials"]
)
router.include_router(feedback_router)


def _invoke(task_id, request, method, *args, **kwargs):
    actor = _local_principal_id(request)
    try:
        service = RandomizedTrials(request.app.state.settings, task_id)
        return getattr(service, method)(*args, actor=actor, **kwargs)
    except (DecisionError, SourceError) as exc:
        raise domain_error(exc.status, {"code": exc.code}) from exc
    except KeyError as exc:
        raise not_found({"code": "randomized_trial_source_missing"}) from exc
    except (ValueError, RuntimeError) as exc:
        raise conflict({"code": "randomized_trial_material_invalid"}) from exc


@router.post("", status_code=201)
def design(task_id: str, body: TrialDesign, request: Request):
    return _invoke(task_id, request, "propose", body)


@router.get("/{trial_id}")
def trial(task_id: str, trial_id: str, request: Request):
    return _invoke(task_id, request, "read", trial_id)


@router.post("/{trial_id}/approval")
def approve(task_id: str, trial_id: str, body: TrialApproval, request: Request):
    return _invoke(task_id, request, "approve", trial_id, body)


@router.post("/{trial_id}/enroll")
def enroll(task_id: str, trial_id: str, body: TrialEnrollment, request: Request):
    return _invoke(task_id, request, "enroll", trial_id, body)


@router.get("/{trial_id}/assignments")
def assignments(
    task_id: str,
    trial_id: str,
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
):
    detail = _invoke(task_id, request, "read", trial_id, require_enrollment=True)[
        "enrollment"
    ]
    return {
        "trial_id": trial_id,
        "design_hash": detail["design_hash"],
        "membership_hash": detail["membership_hash"],
        "total": detail["member_count"],
        "members": detail["members"][offset : offset + limit],
    }


@router.get("/{trial_id}/replay")
def replay(task_id: str, trial_id: str, request: Request):
    return _invoke(task_id, request, "replay", trial_id)
