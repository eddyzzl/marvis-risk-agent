"""Task-bound, point-in-time training outcomes for delinquent collection accounts.

The queue, states and principal allocations are source declarations. Register the
exact JSON bytes as a task artifact before invoking this read-only calculation.
Each repayment observation uses a native CollectionLedger.reconcile receipt.
"""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
import json
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from marvis.collection.contracts import (
    CollectionCase,
    Contract,
    CurrencyUnit,
    Hash,
    Identity,
    Minor,
)
from marvis.collection.ledger import CollectionEvidenceError, CollectionLedger
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash, iso_z, parse_datetime


def _time(value):
    return parse_datetime(value, "collection scorecard timestamp")


Timestamp = Annotated[str, AfterValidator(lambda value: iso_z(_time(value)))]
State = Annotated[str, Field(min_length=1, max_length=80)]
ReceivableBasis = Literal["principal_due", "total_due"]


class ScorecardOutcomePolicy(Contract):
    target: Literal["roll_deterioration", "net_principal_repayment_rate"]
    horizon_days: int = Field(ge=1, le=3650)
    evaluation_cutoff: Timestamp
    delinquent_states: list[State] = Field(min_length=1, max_length=100)
    state_order: list[State] | None = Field(default=None, min_length=2, max_length=100)
    repayment_target_bps: int | None = Field(default=None, ge=0, le=10000)
    receivable_basis: ReceivableBasis | None = None

    @model_validator(mode="after")
    def coherent(self):
        if len(set(self.delinquent_states)) != len(self.delinquent_states):
            raise ValueError("duplicate delinquent state")
        if self.target == "roll_deterioration":
            order = self.state_order or []
            if len(set(order)) != len(order) or not set(self.delinquent_states) <= set(
                order
            ):
                raise ValueError(
                    "roll requires a unique ordered state scale including delinquent states"
                )
            if (
                self.repayment_target_bps is not None
                or self.receivable_basis is not None
            ):
                raise ValueError("repayment parameters only apply to repayment rates")
        elif self.state_order is not None or self.receivable_basis is None:
            raise ValueError(
                "repayment requires a declared receivable basis and no state order"
            )
        return self


class QueueObservation(Contract):
    account_id: Identity
    case_id: Identity
    case_hash: Hash
    observed_at: Timestamp
    available_at: Timestamp
    state: State
    unit: CurrencyUnit
    frozen_receivable_minor: Minor | None = None
    receivable_basis: ReceivableBasis | None = None
    reconciliation_receipt: Hash | None = None


class EndpointState(Contract):
    account_id: Identity
    case_id: Identity
    as_of: Timestamp
    available_at: Timestamp
    state: State

    @model_validator(mode="after")
    def dates(self):
        if _time(self.available_at) < _time(self.as_of):
            raise ValueError("endpoint state cannot be available before observation")
        return self


class PrincipalAllocation(Contract):
    case_id: Identity
    source_id: Identity
    event_id: Identity
    event_hash: Hash
    available_at: Timestamp
    principal_minor: Minor


class ScorecardEvidence(Contract):
    schema_version: Literal["collection.scorecard-evidence.v1"]
    queue: list[QueueObservation] = Field(min_length=1, max_length=10000)
    endpoint_states: list[EndpointState] = Field(
        default_factory=list, max_length=100000
    )
    principal_allocations: list[PrincipalAllocation] = Field(
        default_factory=list, max_length=100000
    )


def parse_scorecard_input(raw, contract):
    """Public materials wrap the declared contract; legacy task sources contain it directly."""
    body = json.loads(raw)
    if isinstance(body, dict) and body.get("schema_version") == "collection.declaration.v1":
        if body.get("source_truth_verified") is not False:
            raise CollectionEvidenceError("collection_scorecard_declaration_invalid")
        body = body.get("declarations")
    return contract.model_validate(body)


def _unique(items, key):
    lookup = {}
    for item in items:
        identity = key(item)
        if identity in lookup:
            raise CollectionEvidenceError(
                "collection_scorecard_duplicate_observation_or_evidence"
            )
        lookup[identity] = item
    return lookup


def _unknown(code, **fields):
    return {"status": "unknown", "reason": code, **fields}


def _event_key(event):
    return event.source_id, event.event_id


def _principal_outcome(visible, observation, policy, receipt, allocations):
    start, cutoff = _time(observation.observed_at), _time(policy.evaluation_cutoff)
    if content_hash([e.content_hash for e in visible]) != receipt["members_hash"]:
        raise CollectionEvidenceError("collection_scorecard_ledger_members_changed")
    cash = {
        _event_key(e): e for e in visible if e.kind in {"payment", "payment_reversal"}
    }
    window = [e for e in cash.values() if _time(e.event_at) > start]
    # A reversal of a pre-queue payment is a negative flow in this window.
    # Check principal AND nonprincipal against the parent's cumulative reversals.
    parents = {_event_key(e.reverses) for e in window if e.reverses}
    required = {_event_key(e) for e in window} | parents
    required.update(
        k for k, e in cash.items() if e.reverses and _event_key(e.reverses) in parents
    )
    principal = {}
    reversed_parts = defaultdict(lambda: [0, 0])
    for key in sorted(required):
        event = cash[key]
        part = allocations.get((event.case_id, *key))
        if part is None or _time(part.available_at) > cutoff:
            return _unknown("principal_allocation_unavailable")
        if (
            part.event_hash != event.content_hash
            or part.principal_minor > event.amount_minor
            or _time(part.available_at) < _time(event.event_at)
        ):
            raise CollectionEvidenceError(
                "collection_scorecard_principal_allocation_invalid"
            )
        principal[key] = part.principal_minor
        if event.reverses:
            rev = reversed_parts[_event_key(event.reverses)]
            rev[0] += part.principal_minor
            rev[1] += event.amount_minor - part.principal_minor
    for key, (reversed_principal, reversed_other) in reversed_parts.items():
        if (
            reversed_principal > principal[key]
            or reversed_other > cash[key].amount_minor - principal[key]
        ):
            raise CollectionEvidenceError(
                "collection_scorecard_reversal_allocation_invalid"
            )
    paid = sum(principal[_event_key(e)] for e in window if e.kind == "payment")
    reversed_paid = sum(
        principal[_event_key(e)] for e in window if e.kind == "payment_reversal"
    )
    net = paid - reversed_paid
    denominator = observation.frozen_receivable_minor
    # The numerator must be on the receivable's own basis: principal repaid over
    # principal due, or all net cash over a total due that includes interest
    # and fees. Principal over total due would understate every rate.
    if policy.receivable_basis == "total_due":
        collected = sum(e.amount_minor for e in window if e.kind == "payment") - sum(
            e.amount_minor for e in window if e.kind == "payment_reversal")
    else:
        collected = net
    result = {
        "status": "mature",
        "principal_payments_minor": paid,
        "principal_reversals_minor": reversed_paid,
        "net_principal_minor": net,
        "repayment_numerator_basis": "net_cash" if policy.receivable_basis == "total_due" else "net_principal",
        "net_repayment_minor": collected,
        "net_principal_repayment_rate": collected / denominator,
        "reconciliation_members_hash": receipt["members_hash"],
    }
    if policy.repayment_target_bps is not None:
        result["reached_repayment_target"] = int(
            collected * 10000 >= denominator * policy.repayment_target_bps
        )
    return result


def _repayment(
    ledger,
    conn,
    task_id,
    observation,
    policy,
    allocations,
    end,
    flows,
    verified_sources,
):
    if not observation.frozen_receivable_minor:
        return _unknown("positive_frozen_receivable_required")
    if observation.receivable_basis != policy.receivable_basis:
        raise CollectionEvidenceError("collection_scorecard_receivable_basis_mismatch")
    if not observation.reconciliation_receipt:
        return _unknown("reconciliation_receipt_missing")
    receipt = ledger.read_report(task_id, observation.reconciliation_receipt)
    request = receipt["contract"]
    if (
        receipt["case_hash"] != observation.case_hash
        or receipt["case_id"] != observation.case_id
        or receipt["unit"] != observation.unit.model_dump()
        or _time(request["as_of"]) != end
        or _time(request["knowledge_cutoff"]) != _time(policy.evaluation_cutoff)
    ):
        raise CollectionEvidenceError(
            "collection_scorecard_reconciliation_binding_invalid"
        )
    for source in request["coverage"]:
        verified_sources(source["source_artifact_id"], source["source_artifact_hash"])
    maturity = request.get("maturity")
    if maturity:
        verified_sources(
            maturity["policy_artifact_id"], maturity["policy_artifact_hash"]
        )
    if (
        receipt["status"] != "reconciled_under_declared_coverage"
        or not receipt["maturity"]["mature_outcome_verified"]
    ):
        return _unknown(
            "reconciliation_incomplete_or_immature", ledger_reasons=receipt["reasons"]
        )
    if observation.case_id not in flows:
        flows.clear()  # Bound live event memory to a single case.
        flows[observation.case_id] = ledger._flows(conn, task_id, observation.case_id)
    # Recheck bytes for contributing native events at label construction time.
    cutoff = _time(policy.evaluation_cutoff)
    visible = [
        e
        for e in flows[observation.case_id]
        if e.available_at
        and _time(e.event_at) <= end
        and _time(e.available_at) <= cutoff
    ]
    for event in visible:
        verified_sources(event.source_artifact_id, event.source_artifact_hash)
    return _principal_outcome(visible, observation, policy, receipt, allocations)


def build_collection_scorecard_outcomes(
    ledger: CollectionLedger,
    task_id: str,
    *,
    artifact_id: str,
    artifact_hash: str,
    policy: ScorecardOutcomePolicy,
) -> dict:
    """Read authenticated source bytes and construct labels without dropping unknown queue members.

    The observed balance uses the declared receivable basis at queue freeze. The
    repayment window is (queue time, queue time + horizon], including reversals by
    event time. Roll uses exact endpoint states on the user's ordered scale.
    """
    policy = ScorecardOutcomePolicy.model_validate(policy.model_dump())
    cutoff = _time(policy.evaluation_cutoff)
    if cutoff > datetime.now(UTC):
        raise CollectionEvidenceError("collection_future_knowledge_cutoff")
    with connect(ledger.settings.db_path) as conn:
        conn.execute("BEGIN")
        raw = ledger._source(conn, task_id, artifact_id, artifact_hash)
        evidence = parse_scorecard_input(raw, ScorecardEvidence)
        observations = _unique(evidence.queue, lambda q: (q.account_id, q.observed_at))
        _unique(evidence.queue, lambda q: (q.case_id, q.observed_at))
        states = _unique(
            evidence.endpoint_states, lambda s: (s.account_id, s.case_id, s.as_of)
        )
        allocations = _unique(
            evidence.principal_allocations,
            lambda e: (e.case_id, e.source_id, e.event_id),
        )
        checked = {(artifact_id, artifact_hash)}
        cases, flows, case_accounts = {}, {}, {}

        def verify_source(identity, digest):
            if (identity, digest) not in checked:
                ledger._source(conn, task_id, identity, digest)
                checked.add((identity, digest))

        rows = []
        order = {state: i for i, state in enumerate(policy.state_order or [])}
        for obs in observations.values():
            if obs.case_id not in cases:
                cases[obs.case_id] = CollectionCase.model_validate(
                    ledger._get(conn, task_id, "case", obs.case_id)
                )
            case = cases[obs.case_id]
            verify_source(case.source_artifact_id, case.source_artifact_hash)
            start = _time(obs.observed_at)
            end = start + timedelta(days=policy.horizon_days)
            if (
                case.content_hash != obs.case_hash
                or case.unit != obs.unit
                or start < _time(case.opened_at)
                or case_accounts.setdefault(obs.case_id, obs.account_id)
                != obs.account_id
            ):
                raise CollectionEvidenceError(
                    "collection_scorecard_queue_case_binding_invalid"
                )
            if _time(obs.available_at) > start:
                outcome = _unknown("queue_unavailable_at_observation")
            elif obs.state not in policy.delinquent_states:
                outcome = {
                    "status": "excluded",
                    "reason": "outside_declared_delinquent_states",
                }
            elif end > cutoff:
                outcome = _unknown("outcome_window_open")
            elif policy.target == "roll_deterioration":
                endpoint = states.get((obs.account_id, obs.case_id, iso_z(end)))
                if endpoint is None or _time(endpoint.available_at) > cutoff:
                    outcome = _unknown("endpoint_state_unavailable")
                elif endpoint.state not in order:
                    outcome = _unknown("endpoint_state_outside_scale")
                else:
                    outcome = {
                        "status": "mature",
                        "endpoint_state": endpoint.state,
                        "endpoint_available_at": endpoint.available_at,
                        "roll_deterioration": int(
                            order[endpoint.state] > order[obs.state]
                        ),
                    }
            else:
                outcome = _repayment(
                    ledger,
                    conn,
                    task_id,
                    obs,
                    policy,
                    allocations,
                    end,
                    flows,
                    verify_source,
                )
            row = {**obs.model_dump(), "window_end": iso_z(end), policy.target: None}
            if policy.repayment_target_bps is not None:
                row["reached_repayment_target"] = None
            rows.append({**row, **outcome})
    counts = Counter(row["status"] for row in rows)
    return {
        "schema_version": "collection.scorecard-outcomes.v1",
        "task_id": task_id,
        "input_artifact_id": artifact_id,
        "input_artifact_hash": artifact_hash,
        "policy": policy.model_dump(),
        "policy_hash": policy.content_hash,
        "status_counts": {
            name: counts[name] for name in ("mature", "unknown", "excluded")
        },
        "rows": rows,
        "source_truth_verified": False,
    }
