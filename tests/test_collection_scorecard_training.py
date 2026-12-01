"""Native ledger, hashed queue snapshots and portable model round-trips."""

from datetime import UTC, datetime, timedelta
import hashlib
import json

import numpy as np
import pytest
from pydantic import ValidationError

from marvis.collection.contracts import (
    CashflowEvent,
    CollectionCase,
    ReconciliationRequest,
)
from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_samples import (
    ArtifactRef,
    CollectionTrainingRequest,
    queue_freeze_hash,
)
from marvis.collection.scorecard_training import (
    train_collection_scorecard,
    score_collection_scorecard,
)
from marvis.collection.service import CollectionService, CollectionMaterial
from marvis.decision_twin._canonical import canonical_json, iso_z
from marvis.governance.repository import GovernanceRepository
from marvis.production_governance.repository import ProductionGovernanceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from tests.test_collection_cashflows import UNIT, ledger  # noqa: F401


def register(store, task, body, *, model=False):
    raw = canonical_json(body).encode()
    digest = hashlib.sha256(raw).hexdigest()
    p = store.settings.tasks_dir / task / (digest + ".json")
    p.write_bytes(raw)
    entry = TaskArtifactRepository(store.settings.db_path).register(
        task_id=task,
        path=str(p.relative_to(store.settings.workspace)),
        content_hash=digest,
        kind="collection_scorecard_model" if model else "scorecard_fixture",
        origin_tool="collection.train_scorecard" if model else "fixture",
        provenance={},
    )
    return {"artifact_hash": digest, "artifact_id": entry["id"]}


def read_ref(store, task, ref):
    return json.loads(
        (
            store.settings.tasks_dir / task / (ref["artifact_hash"] + ".json")
        ).read_bytes()
    )


@pytest.fixture
def samples(ledger):  # noqa: F811
    store, task, source = ledger
    splits = {}
    for month, (split, n) in enumerate(
        [("train", 12), ("validation", 5), ("oot", 6)], 8
    ):
        start = datetime(2026, month, 1, tzinfo=UTC)
        end = start + timedelta(days=5)
        cutoff = end + timedelta(days=1)
        inputs = {
            "schema_version": "collection.scorecard-evidence.v1",
            "queue": [],
            "endpoint_states": [],
            "principal_allocations": [],
        }
        features = {
            "schema_version": "collection.queue-features.v1",
            "features": [
                {
                    "name": "activity",
                    "definition": "prior week activity count",
                    "source": "synthetic history",
                }
            ],
            "rows": [],
        }
        for i in range(n):
            level = i % 4
            account = f"SYNTHETIC-ACCOUNT-{split}-{i}"
            unit = dict(UNIT, currency="CNY" if i % 2 == 0 else "USD")
            case = CollectionCase(
                case_id=account,
                subject_namespace="fixture",
                subject_token=hashlib.sha256(account.encode()).hexdigest(),
                unit=unit,
                opened_at=iso_z(start),
                opening_balance_minor=10000,
                source_assurance="local_reference",
                **source,
            )
            store.create_case(task, case)
            paid = (level + 1) * 2000
            event = CashflowEvent(
                case_id=account,
                event_id=account,
                source_id="bank",
                kind="payment",
                amount_minor=paid,
                unit=unit,
                event_at=iso_z(end),
                available_at=iso_z(cutoff),
                source_assurance="local_reference",
                **source,
            )
            store.append(task, [event])
            receipt = store.reconcile(
                task,
                ReconciliationRequest(
                    case_id=account,
                    as_of=iso_z(end),
                    knowledge_cutoff=iso_z(cutoff),
                    expected_sources=["bank"],
                    coverage=[
                        {
                            "source_id": "bank",
                            "from_at": iso_z(start),
                            "through_at": iso_z(end),
                            "available_at": iso_z(cutoff),
                            "status": "complete",
                            **source,
                        }
                    ],
                    maturity={
                        "anchor": "case_opened_at",
                        "observation_days": 5,
                        "policy_artifact_id": source["source_artifact_id"],
                        "policy_artifact_hash": source["source_artifact_hash"],
                    },
                ),
            )
            q = {
                "case_id": account,
                "account_id": account,
                "case_hash": case.content_hash,
                "observed_at": iso_z(start),
                "available_at": iso_z(start),
                "unit": unit,
                "frozen_receivable_minor": 10000,
                "receivable_basis": "principal_due",
                "state": "M1",
                "reconciliation_receipt": receipt["receipt_hash"],
            }
            inputs["queue"].append(q)
            inputs["endpoint_states"].append(
                {
                    "account_id": account,
                    "case_id": account,
                    "as_of": iso_z(end),
                    "available_at": iso_z(cutoff),
                    "state": "M2" if level < 2 else "current",
                }
            )
            inputs["principal_allocations"].append(
                {
                    "case_id": account,
                    "source_id": "bank",
                    "event_id": account,
                    "event_hash": event.content_hash,
                    "principal_minor": paid,
                    "available_at": iso_z(cutoff),
                }
            )
            features["rows"].append(
                {
                    "queue_freeze_hash": queue_freeze_hash(q),
                    "latest_available_at": iso_z(start),
                    "values": {
                        "activity": None if i == 4 and split == "oot" else level
                    },
                }
            )
        # Input order is unrelated to queue order.
        features["rows"].reverse()
        splits[split] = {
            "queue": register(store, task, inputs),
            "features": register(store, task, features),
            "observation_start": iso_z(start),
            "observation_end_exclusive": iso_z(start + timedelta(days=1)),
            "knowledge_cutoff": iso_z(cutoff),
        }
    return store, task, splits


def config(splits, target):
    policy = {
        "target": "roll_deterioration"
        if target == "roll_deterioration"
        else "net_principal_repayment_rate",
        "horizon_days": 5,
        "evaluation_cutoff": splits["train"]["knowledge_cutoff"],
        "delinquent_states": ["M1", "M2"],
    }
    if target == "roll_deterioration":
        policy["state_order"] = ["current", "M1", "M2"]
    else:
        policy["receivable_basis"] = "principal_due"
        if target == "reached_repayment_target":
            policy["repayment_target_bps"] = 6000
    return {
        "target": target,
        "outcome_policy": policy,
        **splits,
        "bands": 3,
        "account_overlap": "disjoint_accounts",
        "max_woe_bins": None if target == "net_principal_repayment_rate" else 4,
    }


def score(store, task, model, split, dictionary=None):
    return score_collection_scorecard(
        store,
        task,
        model_ref=ArtifactRef(**register(store, task, model, model=True)),
        queue_ref=ArtifactRef(**split["queue"]),
        feature_ref=ArtifactRef(**split["features"]),
        reason_dictionary_ref=ArtifactRef(**dictionary) if dictionary else None,
    )


@pytest.mark.parametrize(
    "target",
    ["roll_deterioration", "reached_repayment_target", "net_principal_repayment_rate"],
)
def test_three_real_models_score_frozen_json_and_actual_oot_rates(samples, target):
    store, task, splits = samples
    request = CollectionTrainingRequest(**config(splits, target))
    delivery = train_collection_scorecard(store, task, request)
    model, report = delivery["model"], delivery["report"]
    assert "SYNTHETIC-ACCOUNT" not in json.dumps(delivery)
    oot = report["partitions"]["oot"]
    assert (
        oot["evaluated_count"] == 6
        and sum(b["count"] for b in oot["prediction_bands"]) == 6
    )
    streamed = score(store, task, json.loads(json.dumps(model)), splits["oot"])
    assert streamed["model_hash"] == delivery["model_hash"]
    rows = streamed["scores"]
    assert [r["source_row"] for r in rows] == list(range(6)) and all(
        r["reason"] is None for r in rows
    )
    p = np.array([r["prediction"] for r in rows])
    levels = np.arange(6) % 4
    rates = (levels + 1) / 5
    observed = (
        (levels < 2).astype(float)
        if target == "roll_deterioration"
        else (rates >= 0.6).astype(float)
        if target == "reached_repayment_target"
        else rates
    )
    if target == "net_principal_repayment_rate":
        assert streamed["prediction"] == "continuous_rate" and all(
            "favorable_points" not in r for r in rows
        )
        assert model["scaling"][0]["median"] == 1.5 and p[0] < p[1] < p[2] < p[3]
        np.testing.assert_allclose(
            oot["metrics"]["rmse"], np.sqrt(np.mean((p - observed) ** 2))
        )
    else:
        assert (
            streamed["prediction"] == "event_probability"
            and 0.0 < p.min() <= p.max() < 1.0
        )
        assert p[0] > p[3] if target == "roll_deterioration" else p[0] < p[3]
        favorable = 1 - p if target == "roll_deterioration" else p
        np.testing.assert_allclose(
            [r["favorable_points"] for r in rows],
            600 + 50 * np.log2((favorable / (1 - favorable)) / 50),
        )
    for i, band in enumerate(oot["prediction_bands"]):
        mask = np.searchsorted(model["score_band_cuts"], p, side="right") == i
        assert band["count"] == mask.sum()
        if mask.any():
            np.testing.assert_allclose(
                band["observed_target_mean"], observed[mask].mean()
            )
            np.testing.assert_allclose(band["mean_prediction"], p[mask].mean())
            if target != "roll_deterioration":
                np.testing.assert_allclose(
                    band["mean_observed_repayment_rate"], rates[mask].mean()
                )
                for agg in band["balance_weighted_repayment"]:
                    pick = mask & (
                        np.arange(6) % 2 == (0 if agg["currency"] == "CNY" else 1)
                    )
                    assert agg["net_principal_minor"] == sum((levels[pick] + 1) * 2000)
                    assert agg["frozen_receivable_minor"] == 10000 * pick.sum()
    for row in rows:
        assert (
            row["account_id"] == row["case_id"]
            and row["observed_at"] == splits["oot"]["observation_start"]
        )
        contributions = sum(reason["contribution"] for reason in row["adverse_reasons"])
        np.testing.assert_allclose(
            streamed["reference_value"] + contributions + row["other_contribution"],
            row.get("favorable_points", row["prediction"]),
        )
        assert all(
            reason["text_status"] == "dictionary_missing"
            for reason in row["adverse_reasons"]
        )
        assert row["prediction_band"] == 1 + np.searchsorted(
            model["score_band_cuts"], row["prediction"], side="right"
        )


def test_holdout_changes_do_not_change_model_or_score_bands_and_late_inputs_are_excluded(
    samples,
):
    store, task, splits = samples
    req = config(splits, "roll_deterioration")
    trained = train_collection_scorecard(store, task, CollectionTrainingRequest(**req))
    holdout = read_ref(store, task, splits["oot"]["features"])
    holdout["rows"][0]["latest_available_at"] = splits["oot"]["knowledge_cutoff"]
    for r in holdout["rows"]:
        r["values"]["activity"] = 100.0
    altered = register(store, task, holdout)
    req["oot"] = {**splits["oot"], "features": altered}
    repeated = train_collection_scorecard(store, task, CollectionTrainingRequest(**req))
    assert trained["model_hash"] == repeated["model_hash"]
    result = repeated["report"]["partitions"]["oot"]
    assert result["evaluated_count"] == 5 and result["exclusions"]["late_features"] == 1
    replay = score(store, task, trained["model"], req["oot"])
    assert (
        replay["scores"][-1]["prediction"] is None
        and replay["scores"][-1]["reason"]
        == "queue_features_unavailable_at_observation"
    )


def test_model_rejects_wrong_freeze_changed_meaning_and_insufficient_embargo(samples):
    store, task, splits = samples
    req = config(splits, "net_principal_repayment_rate")
    with pytest.raises(ValidationError, match="prior label cutoff"):
        CollectionTrainingRequest(
            **dict(
                req,
                validation={
                    **splits["validation"],
                    "observation_start": splits["train"]["observation_start"],
                },
            )
        )
    model = train_collection_scorecard(store, task, CollectionTrainingRequest(**req))[
        "model"
    ]
    features = read_ref(store, task, splits["oot"]["features"])
    features["features"][0]["definition"] = "changed meaning"
    with pytest.raises(CollectionEvidenceError, match="feature_schema_changed"):
        score(
            store,
            task,
            model,
            {**splits["oot"], "features": register(store, task, features)},
        )
    features["rows"][0]["queue_freeze_hash"] = "0" * 64
    with pytest.raises(CollectionEvidenceError, match="feature_members_mismatch"):
        score(
            store,
            task,
            model,
            {**splits["oot"], "features": register(store, task, features)},
        )


def test_public_material_and_dictionary_work_but_declared_models_cannot_score(samples):
    store, task, splits = samples
    service = CollectionService(store.settings)
    actor = GovernanceRepository(store.settings.db_path).create_local_principal(
        display_name="maker"
    )
    ProductionGovernanceRepository(store.settings.db_path).claim_principal(
        local_principal_id=actor.id, display_name="maker", role="maker"
    )

    def declare(name, body):
        result = service.material(
            task,
            CollectionMaterial(
                material_id=name,
                description="Synthetic declared scorecard input",
                declarations=body,
            ),
            actor.id,
        )
        return {
            "artifact_id": result["source_artifact_id"],
            "artifact_hash": result["source_artifact_hash"],
        }

    original_queue = read_ref(store, task, splits["oot"]["queue"])
    for name, split in splits.items():
        for source in ("features", "queue"):
            split[source] = declare(name + source, read_ref(store, task, split[source]))
    request = CollectionTrainingRequest(**config(splits, "roll_deterioration"))
    model = train_collection_scorecard(store, task, request)["model"]
    # A future queue uses the same observation freeze, without endpoint states or receipts.
    original_queue["endpoint_states"] = []
    original_queue["principal_allocations"] = []
    for row in original_queue["queue"]:
        row.pop("reconciliation_receipt")
    forward = {**splits["oot"], "queue": declare("future-queue", original_queue)}
    dictionary = declare(
        "dictionary",
        {
            "schema_version": "collection.reason-dictionary.v1",
            "rows": [
                {
                    "feature": "activity",
                    "importance": 1.0,
                    "reason_code": "ACT",
                    "reason_text_adverse": "synthetic adverse activity",
                }
            ],
        },
    )
    delivery = score(store, task, model, forward, dictionary)
    reasons = [
        reason for row in delivery["scores"] for reason in row["adverse_reasons"]
    ]
    assert all(row["prediction"] is not None for row in delivery["scores"])
    assert reasons and all(
        r["reason_code"] == "ACT" and r["text_status"] == "available" for r in reasons
    )
    for ref in (declare("pretend-model", model), register(store, task, model)):
        with pytest.raises(CollectionEvidenceError, match="native_model_required"):
            score_collection_scorecard(
                store,
                task,
                model_ref=ArtifactRef(**ref),
                queue_ref=ArtifactRef(**forward["queue"]),
                feature_ref=ArtifactRef(**forward["features"]),
            )


def test_duplicate_account_across_partitions_obeys_declared_overlap_policy(samples):
    store, task, splits = samples
    original = read_ref(store, task, splits["oot"]["queue"])
    features = read_ref(store, task, splits["oot"]["features"])
    first = original["queue"][0]
    first["account_id"] = read_ref(store, task, splits["train"]["queue"])["queue"][0][
        "account_id"
    ]
    original["endpoint_states"][0]["account_id"] = first["account_id"]
    features["rows"][-1]["queue_freeze_hash"] = queue_freeze_hash(first)
    splits["oot"].update(
        queue=register(store, task, original), features=register(store, task, features)
    )
    request = config(splits, "roll_deterioration")
    with pytest.raises(CollectionEvidenceError, match="accounts_overlap"):
        train_collection_scorecard(store, task, CollectionTrainingRequest(**request))
    request["account_overlap"] = "allow_repeat_accounts"
    delivery = train_collection_scorecard(
        store, task, CollectionTrainingRequest(**request)
    )
    assert delivery["report"]["account_overlap_counts"] == {
        "train_validation": 0,
        "train_oot": 1,
        "validation_oot": 0,
    }
