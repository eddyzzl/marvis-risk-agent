"""Task- and enrollment-scoped observation, monitoring and next-round dataset publication."""

from fastapi import APIRouter, Request

from marvis.errors import conflict, domain_error, not_found
from marvis.decision_twin.trial_accounting import (
    ImportTrialFeedback,
    TrialFeedbackSnapshot,
)
from marvis.decision_twin.trial_feedback import TrialFeedback
from marvis.production_governance.router import _local_principal_id
from marvis.reference_decision.contracts import DecisionError
from marvis.risk_context.source_contracts import SourceError

router = APIRouter()


def _run(task_id, trial_id, request, operation, payload):
    actor = _local_principal_id(request)
    try:
        svc = TrialFeedback(request.app.state.settings, task_id)
        return getattr(svc, operation)(trial_id, payload, actor)
    except (DecisionError, SourceError) as exc:
        raise domain_error(exc.status, {"code": exc.code}) from exc
    except KeyError as exc:
        raise not_found({"code": "trial_accounting_source_missing"}) from exc
    except (ValueError, RuntimeError) as exc:
        raise conflict({"code": "trial_accounting_material_invalid"}) from exc


@router.post("/{trial_id}/accounting/import", status_code=201)
def import_events(
    task_id: str, trial_id: str, body: ImportTrialFeedback, request: Request
):
    return _run(task_id, trial_id, request, "import_events", body)


@router.post("/{trial_id}/accounting/monitor")
def monitor(task_id: str, trial_id: str, body: TrialFeedbackSnapshot, request: Request):
    return _run(task_id, trial_id, request, "monitor", body)


@router.post("/{trial_id}/accounting/development-dataset", status_code=201)
def publish(task_id: str, trial_id: str, body: TrialFeedbackSnapshot, request: Request):
    return _run(task_id, trial_id, request, "development_dataset", body)
