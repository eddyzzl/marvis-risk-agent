"""Native case, artifact and receipt fixtures; labels checked in exact minor units."""

import hashlib
import json

import pytest
from pydantic import ValidationError

from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_outcomes import (
    ScorecardOutcomePolicy,
    build_collection_scorecard_outcomes,
)
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash
from marvis.repositories.task_artifacts import TaskArtifactRepository
from tests.test_collection_cashflows import UNIT, flow, ledger, request  # noqa: F401


def ts(day):
    return day + "T00:00:00Z"


@pytest.fixture
def cohort(ledger):  # noqa: F811
    store, task, source = ledger
    with connect(store.settings.db_path) as conn:
        case_hash = content_hash(store._get(conn, task, "case", "case-1"))
    observation = {
        "case_id": "case-1",
        "case_hash": case_hash,
        "account_id": "account1",
        "state": "M1",
        "observed_at": ts("2026-08-11"),
        "available_at": ts("2026-08-10"),
        "unit": UNIT,
        "frozen_receivable_minor": 8000,
    }
    inputs = {
        "schema_version": "collection.scorecard-evidence.v1",
        "queue": [observation],
    }
    policy = {
        "target": "roll_deterioration",
        "delinquent_states": ["M1", "M2"],
        "horizon_days": 20,
        "state_order": ["current", "M1", "M2"],
        "evaluation_cutoff": ts("2026-09-01"),
    }
    return store, task, source, inputs, policy


def artifact(cohort):
    store, task, _, inputs, _ = cohort
    raw = json.dumps(inputs).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = store.settings.tasks_dir / task / (digest + ".json")
    path.write_bytes(raw)
    row = TaskArtifactRepository(store.settings.db_path).register(
        task_id=task,
        kind="collection_scorecard_evidence",
        path=str(path.relative_to(store.settings.workspace)),
        content_hash=digest,
        origin_tool="synthetic_fixture",
        provenance={},
    )
    return row["id"], digest, path


def run(cohort):
    store, task, _, _, policy = cohort
    artifact_id, artifact_hash, _ = artifact(cohort)
    return build_collection_scorecard_outcomes(
        store,
        task,
        artifact_id=artifact_id,
        artifact_hash=artifact_hash,
        policy=ScorecardOutcomePolicy(**policy),
    )


def endstate(inputs, state, at="2026-08-31", available="2026-09-01"):
    inputs.setdefault("endpoint_states", []).append(
        {
            "case_id": "case-1",
            "account_id": "account1",
            "state": state,
            "as_of": ts(at),
            "available_at": ts(available),
        }
    )


@pytest.mark.parametrize(("state", "label"), [("M2", 1), ("current", 0), ("M1", 0)])
def test_exact_roll_endpoint_and_declared_order(cohort, state, label):
    _, _, _, inputs, policy = cohort
    endstate(inputs, state)
    result = run(cohort)
    assert result["status_counts"] == {"mature": 1, "unknown": 0, "excluded": 0}
    assert result["rows"][0]["roll_deterioration"] == label
    assert result["policy_hash"] == content_hash(
        policy | {"repayment_target_bps": None, "receivable_basis": None}
    )


def test_no_forward_fill_future_state_or_future_queue(cohort):
    _, _, _, inputs, _ = cohort
    endstate(inputs, "M2", at="2026-08-30")
    endstate(inputs, "M1", available="2026-09-02")
    row = run(cohort)["rows"][0]
    assert (
        row["roll_deterioration"] is None
        and row["reason"] == "endpoint_state_unavailable"
    )
    original = inputs["queue"][0]
    inputs["queue"].extend(
        [
            dict(original, observed_at=ts("2026-08-20")),
            dict(original, observed_at=ts("2026-08-12"), available_at=ts("2026-08-15")),
            dict(original, state="current", observed_at=ts("2026-08-13")),
        ]
    )
    result = run(cohort)
    assert result["status_counts"] == {"mature": 0, "unknown": 3, "excluded": 1}
    assert [r["reason"] for r in result["rows"]] == [
        "endpoint_state_unavailable",
        "outcome_window_open",
        "queue_unavailable_at_observation",
        "outside_declared_delinquent_states",
    ]


def repayments(cohort, *, coverage=True):
    store, task, source, inputs, policy = cohort
    policy.pop("state_order")
    policy.update(
        target="net_principal_repayment_rate",
        repayment_target_bps=2750,
        receivable_basis="total_due",
    )
    inputs["queue"][0]["receivable_basis"] = "total_due"
    payments = [
        flow(
            source,
            "prior",
            amount_minor=2400,
            event_at=ts("2026-08-11"),
            available_at=ts("2026-08-11"),
        ),
        flow(
            source,
            "partial",
            amount_minor=3000,
            event_at=ts("2026-08-20"),
            available_at=ts("2026-08-20"),
        ),
        flow(
            source,
            "undo",
            amount_minor=600,
            event_at=ts("2026-08-31"),
            available_at=ts("2026-09-01"),
            kind="payment_reversal",
            reverses={"source_id": "bank", "event_id": "prior"},
        ),
        flow(
            source,
            "expense",
            amount_minor=120,
            kind="cost",
            event_at=ts("2026-08-30"),
            available_at=ts("2026-08-31"),
        ),
        flow(
            source,
            "later",
            amount_minor=900,
            event_at=ts("2026-09-01"),
            available_at=ts("2026-09-01"),
        ),
    ]
    store.append(task, payments)
    m = {
        "anchor": "case_opened_at",
        "observation_days": 30,
        "policy_artifact_id": source["source_artifact_id"],
        "policy_artifact_hash": source["source_artifact_hash"],
    }
    receipt = store.reconcile(
        task, request(source, maturity=m, **({} if coverage else {"coverage": []}))
    )
    inputs["queue"][0]["reconciliation_receipt"] = receipt["receipt_hash"]
    inputs["principal_allocations"] = [
        {
            "case_id": e.case_id,
            "source_id": e.source_id,
            "event_id": e.event_id,
            "principal_minor": principal,
            "event_hash": e.content_hash,
            "available_at": e.available_at,
        }
        for e, principal in zip(payments[:3], [2000, 2500, 300], strict=True)
    ]


def test_repayment_exact_window_principal_only_including_prior_payment_reversal(cohort):
    repayments(cohort)
    result = run(cohort)
    row = result["rows"][0]
    assert row["status"] == "mature"
    assert (
        row["principal_payments_minor"],
        row["principal_reversals_minor"],
        row["net_principal_minor"],
    ) == (2500, 300, 2200)
    # The fixture's receivable is total due (interest and fees included), so the
    # numerator is all net cash in the window: 3000 paid - 600 reversed = 2400.
    assert row["repayment_numerator_basis"] == "net_cash" and row["net_repayment_minor"] == 2400
    assert row["net_principal_repayment_rate"] == 2400 / 8000
    cohort[-1]["repayment_target_bps"] = 3000
    assert run(cohort)["rows"][0]["reached_repayment_target"] == 1  # including equality, in exact units
    cohort[-1]["repayment_target_bps"] = 3001
    assert run(cohort)["rows"][0]["reached_repayment_target"] == 0


def test_principal_due_basis_uses_net_principal(cohort):
    repayments(cohort)
    cohort[-1]["receivable_basis"] = "principal_due"
    cohort[-2]["queue"][0]["receivable_basis"] = "principal_due"
    row = run(cohort)["rows"][0]
    assert row["repayment_numerator_basis"] == "net_principal" and row["net_repayment_minor"] == 2200
    assert row["net_principal_repayment_rate"] == 2200 / 8000
    assert row["reached_repayment_target"] == 1  # 2750 bps, including equality
    cohort[-1]["repayment_target_bps"] = 2751
    assert run(cohort)["rows"][0]["reached_repayment_target"] == 0


def test_incomplete_coverage_does_not_yield_zero(cohort):
    repayments(cohort, coverage=False)
    row = run(cohort)["rows"][0]
    assert (
        row["reason"] == "reconciliation_incomplete_or_immature"
        and row["net_principal_repayment_rate"] is None
    )
    assert row["reached_repayment_target"] is None and row["ledger_reasons"] == [
        "missing_source_coverage:bank"
    ]


def test_late_or_missing_allocation_and_missing_denominator_unknown(cohort):
    repayments(cohort)
    inputs = cohort[-2]
    inputs["principal_allocations"][1]["available_at"] = ts("2026-09-02")
    assert run(cohort)["rows"][0]["reason"] == "principal_allocation_unavailable"
    del inputs["principal_allocations"][1]
    assert run(cohort)["rows"][0]["net_principal_repayment_rate"] is None
    inputs["queue"][0]["frozen_receivable_minor"] = 0
    assert run(cohort)["rows"][0]["reason"] == "positive_frozen_receivable_required"


def test_receipt_currency_window_and_event_bindings(cohort):
    repayments(cohort)
    _, _, _, inputs, policy = cohort
    policy["horizon_days"] -= 1
    with pytest.raises(CollectionEvidenceError, match="reconciliation_binding_invalid"):
        run(cohort)
    policy["horizon_days"] += 1
    inputs["principal_allocations"][0]["event_hash"] = "0" * 64
    with pytest.raises(CollectionEvidenceError, match="principal_allocation_invalid"):
        run(cohort)
    inputs["queue"][0]["unit"] = dict(UNIT, currency="USD")
    with pytest.raises(CollectionEvidenceError, match="queue_case_binding_invalid"):
        run(cohort)


def test_cumulative_reversal_cannot_exceed_nonprincipal_share(cohort):
    repayments(cohort)
    # 600 reversed minus 100 principal = 500 nonprincipal, versus the original's 400.
    cohort[-2]["principal_allocations"][2]["principal_minor"] = 100
    with pytest.raises(CollectionEvidenceError, match="reversal_allocation_invalid"):
        run(cohort)


def test_duplicate_account_freeze_and_tampered_source_refused(cohort):
    store, task, _, inputs, policy = cohort
    inputs["queue"].append(inputs["queue"][0].copy())
    with pytest.raises(CollectionEvidenceError, match="duplicate"):
        run(cohort)
    inputs["queue"].pop()
    identity, digest, path = artifact(cohort)
    path.write_bytes(b"changed source")
    with pytest.raises(CollectionEvidenceError, match="integrity_failed"):
        build_collection_scorecard_outcomes(
            store,
            task,
            artifact_id=identity,
            artifact_hash=digest,
            policy=ScorecardOutcomePolicy(**policy),
        )
    with pytest.raises(ValidationError):
        ScorecardOutcomePolicy(**dict(policy, state_order=["current", "M1"]))


def test_zero_repayments_are_known_only_with_complete_ledger_and_positive_basis(cohort):
    store, task, source, inputs, policy = cohort
    policy.pop("state_order")
    policy.update(
        target="net_principal_repayment_rate", receivable_basis="principal_due"
    )
    observation = inputs["queue"][0]
    observation["receivable_basis"] = "principal_due"
    req = request(
        source,
        maturity={
            "anchor": "case_opened_at",
            "observation_days": 30,
            "policy_artifact_id": source["source_artifact_id"],
            "policy_artifact_hash": source["source_artifact_hash"],
        },
    )
    observation["reconciliation_receipt"] = store.reconcile(task, req)["receipt_hash"]
    row = run(cohort)["rows"][0]
    assert (
        row["status"] == "mature"
        and row["net_principal_minor"] == 0
        and row["net_principal_repayment_rate"] == 0
    )
    observation["receivable_basis"] = "total_due"
    with pytest.raises(CollectionEvidenceError, match="receivable_basis_mismatch"):
        run(cohort)
    observation["receivable_basis"] = "principal_due"
    store.append(
        task,
        [
            flow(
                source,
                "backfilled",
                event_at=ts("2026-08-22"),
                available_at=ts("2026-08-23"),
            )
        ],
    )
    with pytest.raises(CollectionEvidenceError, match="ledger_members_changed"):
        run(cohort)
