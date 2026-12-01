"""Maker-reviewed collection model specifications and their source authority."""

from datetime import timedelta
import hmac
import json
from typing import Literal

from pydantic import Field

from marvis.collection.contracts import Contract
from marvis.collection.execution_state import sign
from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_outcomes import ScorecardEvidence, _time
from marvis.collection.scorecard_samples import (
    ArtifactRef,
    CollectionTrainingRequest,
    QueueFeatures,
)
from marvis.collection.scorecard_training import CollectionReasonDictionary
from marvis.collection.service import CollectionService
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash
from marvis.institution.policy import authorize_on_connection
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.risk_context.source_contracts import SourceError
from marvis.risk_context.source_repository import require_actor

TEMPLATE_ID = "post_loan_collection_scorecard"
REVIEW_SCHEMA = "collection.scorecard-review.v1"
OUTPUT_KINDS = {
    name: "collection_scorecard_" + name for name in ("model", "report", "accounts")
}
ORIGIN = "collection.train_scorecard"


class CollectionScoringRequest(Contract):
    queue: ArtifactRef
    features: ArtifactRef
    reason_dictionary: ArtifactRef | None = None


class CollectionScorecardDeclaration(Contract):
    training: CollectionTrainingRequest
    scoring: CollectionScoringRequest


class CollectionScorecardRequest(Contract):
    operation: Literal["collection_scorecard"]
    workspace_revision: int = Field(ge=0)
    declaration: CollectionScorecardDeclaration


def _material_owner(service, conn, task_id, actor_id, ref):
    row = conn.execute(
        "SELECT * FROM task_artifacts WHERE task_id=? AND id=?",
        (task_id, ref.artifact_id),
    ).fetchone()
    if (
        not row
        or row["kind"] != "collection_declared_source"
        or row["origin_tool"] != "collection.declare_material"
    ):
        raise CollectionEvidenceError("collection_scorecard_owned_material_required")
    provenance = json.loads(row["provenance_json"])
    identity = provenance.get("material_id")
    if service._owner(conn, task_id, "material", identity)["actor_id"] != actor_id:
        raise SourceError("collection_material_actor_forbidden", 403)
    return row, identity


def _material(service, conn, task_id, actor_id, ref):
    row, identity = _material_owner(service, conn, task_id, actor_id, ref)
    raw = service.ledger._source(conn, task_id, ref.artifact_id, ref.artifact_hash)
    body = json.loads(raw)
    if (
        body.get("schema_version") != "collection.declaration.v1"
        or body.get("material_id") != identity
        or row["path"]
        != str(
            (
                service.settings.tasks_dir
                / task_id
                / "collection"
                / ("material-" + content_hash(identity) + ".json")
            ).relative_to(service.settings.workspace)
        )
    ):
        raise CollectionEvidenceError("collection_scorecard_material_binding_invalid")
    return body["declarations"]


def _review_sources(service, conn, task_id, request, actor_id):
    """Validate the frozen sources, including native case and repayment dependencies."""
    declaration = request.declaration
    training = declaration.training
    checked = set()
    cases = set()
    repayments = {}
    fingerprints = set()
    queue_counts = {}

    def checked_material(ref, contract=None):
        identity = (ref.artifact_id, ref.artifact_hash)
        # A single declaration may supply the same snapshot to OOT and application.
        if contract is not None or identity not in checked:
            body = _material(service, conn, task_id, actor_id, ref)
            checked.add(identity)
            if contract is not None:
                return contract.model_validate(body)

    for name in ("train", "validation", "oot", "scoring"):
        partition = (
            declaration.scoring if name == "scoring" else getattr(training, name)
        )
        evidence = checked_material(partition.queue, ScorecardEvidence)
        checked_material(partition.features, QueueFeatures)
        queue_counts[name] = len(evidence.queue)
        for row in evidence.queue:
            cases.add(row.case_id)
            if (
                name != "scoring"
                and training.outcome_policy.target == "net_principal_repayment_rate"
                and row.reconciliation_receipt
            ):
                repayments.setdefault(row.case_id, set()).add(
                    (
                        row.reconciliation_receipt,
                        _time(row.observed_at)
                        + timedelta(days=training.outcome_policy.horizon_days),
                        _time(partition.knowledge_cutoff),
                    )
                )
    if declaration.scoring.reason_dictionary:
        checked_material(
            declaration.scoring.reason_dictionary, CollectionReasonDictionary
        )
    service._guard(task_id, actor_id, cases, write=True)(conn)
    for case_id in sorted(cases):
        case = service.ledger._get(conn, task_id, "case", case_id)
        fingerprints.add(("case", case_id, content_hash(case)))
        checked_material(
            ArtifactRef(
                artifact_id=case["source_artifact_id"],
                artifact_hash=case["source_artifact_hash"],
            )
        )
        if case_id not in repayments:
            continue
        windows = repayments[case_id]
        for receipt, _, _ in windows:
            value = service.ledger._get(conn, task_id, "reconciliation", receipt)
            if value["case_id"] != case_id or content_hash(value) != receipt:
                raise CollectionEvidenceError(
                    "collection_scorecard_reconciliation_binding_invalid"
                )
            stored = conn.execute(
                "SELECT id FROM task_artifacts WHERE task_id=? AND kind='collection_cashflow_reconciliation' AND path=?",
                (task_id, service.ledger._report_path(task_id, receipt)),
            ).fetchone()
            if stored is None:
                raise CollectionEvidenceError("collection_report_artifact_missing")
            service.ledger._source(conn, task_id, stored["id"], receipt)
            fingerprints.add(("receipt", case_id, receipt))
            for coverage in value["contract"]["coverage"]:
                checked_material(
                    ArtifactRef(
                        artifact_id=coverage["source_artifact_id"],
                        artifact_hash=coverage["source_artifact_hash"],
                    )
                )
            maturity = value["contract"].get("maturity")
            if maturity:
                checked_material(
                    ArtifactRef(
                        artifact_id=maturity["policy_artifact_id"],
                        artifact_hash=maturity["policy_artifact_hash"],
                    )
                )
        for event in service.ledger._flows(conn, task_id, case_id):
            if event.available_at and any(
                _time(event.event_at) <= end and _time(event.available_at) <= cutoff
                for _, end, cutoff in windows
            ):
                checked_material(
                    ArtifactRef(
                        artifact_id=event.source_artifact_id,
                        artifact_hash=event.source_artifact_hash,
                    )
                )
                fingerprints.add(("flow", case_id, event.content_hash))
    return {
        "queue_counts": queue_counts,
        "case_count": len(cases),
        "ledger_sha256": content_hash(sorted(fingerprints)),
        "material_sha256": content_hash(sorted(checked)),
    }


def _capture(service, conn, task_id, request, actor_id):
    require_actor(conn, actor_id, {"maker"})
    authorize_on_connection(conn, "task", task_id, "write")
    workspace = DataWorkspaceRepository(service.settings.db_path).get_or_default(
        task_id
    )
    if workspace.revision != request.workspace_revision:
        raise CollectionEvidenceError("post_loan_workspace_changed")
    return {
        "schema_version": REVIEW_SCHEMA,
        "actor_id": actor_id,
        "task_id": task_id,
        "request": request.model_dump(),
        "sources": _review_sources(service, conn, task_id, request, actor_id),
    }


def prepare_collection_scorecard(settings, task_id, request, actor_id):
    request = CollectionScorecardRequest.model_validate(request)
    service = CollectionService(settings)
    with connect(settings.db_path) as conn:
        conn.execute("BEGIN")
        body = _capture(service, conn, task_id, request, actor_id)
    return {
        "template_id": TEMPLATE_ID,
        "slots": {
            "post_loan_review": {**body, "signature": sign(service.secret, body)}
        },
    }


def _signed_request(service, task_id, review, actor_id):
    if not isinstance(review, dict) or not isinstance(review.get("signature"), str):
        raise CollectionEvidenceError("collection_scorecard_review_invalid")
    body = {key: value for key, value in review.items() if key != "signature"}
    if (
        body.get("schema_version") != REVIEW_SCHEMA
        or body.get("task_id") != task_id
        or not hmac.compare_digest(sign(service.secret, body), review["signature"])
    ):
        raise CollectionEvidenceError("collection_scorecard_review_invalid")
    if actor_id != body["actor_id"]:
        raise SourceError("collection_scorecard_actor_forbidden", 403)
    return CollectionScorecardRequest.model_validate(body["request"]), body


def verify_scorecard_on_connection(service, conn, task_id, review, actor_id):
    request, body = _signed_request(service, task_id, review, actor_id)
    current = _capture(service, conn, task_id, request, actor_id)
    if content_hash(current) != content_hash(body):
        raise CollectionEvidenceError("collection_scorecard_review_stale")
    return request


def authorize_scorecard_plan(settings, task_id, review, actor_id):
    service = CollectionService(settings)
    with connect(settings.db_path) as conn:
        conn.execute("BEGIN")
        request, _ = _signed_request(service, task_id, review, actor_id)
        require_actor(conn, actor_id, {"maker"})
        authorize_on_connection(conn, "task", task_id, "read")
        case_ids = set()
        training = request.declaration.training
        for partition in (
            training.train,
            training.validation,
            training.oot,
            request.declaration.scoring,
        ):
            _material_owner(service, conn, task_id, actor_id, partition.features)
            queue = ScorecardEvidence.model_validate(
                _material(service, conn, task_id, actor_id, partition.queue)
            )
            case_ids.update(row.case_id for row in queue.queue)
        if request.declaration.scoring.reason_dictionary:
            _material_owner(
                service,
                conn,
                task_id,
                actor_id,
                request.declaration.scoring.reason_dictionary,
            )
        service._guard(task_id, actor_id, case_ids, write=True)(conn)
        return request


def authorize_scorecard_artifact(settings, task_id, artifact, actor_id):
    service = CollectionService(settings)
    with connect(settings.db_path) as conn:
        role = require_actor(conn, actor_id, {"maker", "checker", "admin"})
        authorize_on_connection(conn, "artifact", artifact["id"], "read")
        if (
            artifact["task_id"] != task_id
            or artifact["origin_tool"] != ORIGIN
            or artifact["kind"] not in OUTPUT_KINDS.values()
        ):
            raise CollectionEvidenceError("collection_scorecard_artifact_invalid")
        owner = service._owner(conn, task_id, "scorecard", artifact["id"])
        if role == "maker" and owner["actor_id"] != actor_id:
            raise SourceError("collection_scorecard_actor_forbidden", 403)
