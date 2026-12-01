"""Reviewed feature and sample contracts for collection scorecards."""

from datetime import UTC, datetime
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field, model_validator

from marvis.collection.contracts import CollectionCase, Contract, Hash
from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_outcomes import (
    QueueObservation,
    ScorecardEvidence,
    ScorecardOutcomePolicy,
    Timestamp,
    _time,
    build_collection_scorecard_outcomes,
    parse_scorecard_input,
)
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash


Target = Literal[
    "roll_deterioration", "reached_repayment_target", "net_principal_repayment_rate"
]
FeatureName = Annotated[str, Field(min_length=1, max_length=128)]
Text = Annotated[str, Field(min_length=1, max_length=250)]


class ArtifactRef(Contract):
    artifact_id: str = Field(min_length=1, max_length=160)
    artifact_hash: Hash


class QueueFeature(Contract):
    name: FeatureName
    definition: Text
    source: Text


class FeatureRow(Contract):
    queue_freeze_hash: Hash
    latest_available_at: Timestamp
    values: dict[FeatureName, float | int | None] = Field(min_length=1, max_length=200)


class QueueFeatures(Contract):
    schema_version: Literal["collection.queue-features.v1"]
    features: list[QueueFeature] = Field(min_length=1, max_length=200)
    rows: list[FeatureRow] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def columns(self):
        names = {f.name for f in self.features}
        reserved = set(QueueObservation.model_fields) | {
            "window_end",
            "endpoint_state",
            "endpoint_available_at",
            "net_principal_minor",
            "net_principal_repayment_rate",
            "roll_deterioration",
            "reached_repayment_target",
            "target",
            "status",
            "reason",
        }
        if len(names) != len(self.features) or names & reserved:
            raise ValueError("duplicate or reserved collection feature")
        if any(set(row.values) != names for row in self.rows):
            raise ValueError("feature members must match declared columns")
        return self

    @property
    def definition_hash(self):
        return content_hash([f.model_dump() for f in self.features])


class CollectionPartition(Contract):
    queue: ArtifactRef
    features: ArtifactRef
    observation_start: Timestamp
    observation_end_exclusive: Timestamp
    knowledge_cutoff: Timestamp

    @model_validator(mode="after")
    def chronology(self):
        if (
            not _time(self.observation_start)
            < _time(self.observation_end_exclusive)
            <= _time(self.knowledge_cutoff)
        ):
            raise ValueError(
                "observation interval must end by the partition knowledge cutoff"
            )
        return self


class CollectionTrainingRequest(Contract):
    target: Target
    outcome_policy: ScorecardOutcomePolicy
    train: CollectionPartition
    validation: CollectionPartition
    oot: CollectionPartition
    bands: int = Field(ge=2, le=20)
    max_woe_bins: int | None = Field(default=None, ge=2, le=20)
    account_overlap: Literal["disjoint_accounts", "allow_repeat_accounts"]

    @model_validator(mode="after")
    def chronology(self):
        if self.outcome_policy.evaluation_cutoff != self.train.knowledge_cutoff:
            raise ValueError("outcome policy cutoff must equal training label cutoff")
        for earlier, later in [
            (self.train, self.validation),
            (self.validation, self.oot),
        ]:
            if _time(earlier.knowledge_cutoff) > _time(later.observation_start):
                raise ValueError("later observations precede the prior label cutoff")
        if self.target == "reached_repayment_target":
            if (
                self.outcome_policy.target != "net_principal_repayment_rate"
                or self.outcome_policy.repayment_target_bps is None
            ):
                raise ValueError(
                    "threshold probability needs an explicit repayment target"
                )
        elif self.target != self.outcome_policy.target:
            raise ValueError("target and outcome policy disagree")
        if (self.target != "net_principal_repayment_rate") != (
            self.max_woe_bins is not None
        ):
            raise ValueError("WOE bin count applies to binary targets only")
        return self


def read_declared_input(ledger, task_id, ref, contract):
    with connect(ledger.settings.db_path) as conn:
        raw = ledger._source(conn, task_id, ref.artifact_id, ref.artifact_hash)
    return parse_scorecard_input(raw, contract)


def queue_freeze_hash(row):
    """Bind the observable queue fields only. A later outcome receipt cannot be a feature."""
    queue = (
        row
        if isinstance(row, QueueObservation)
        else QueueObservation.model_validate(
            {
                field: row[field]
                for field in QueueObservation.model_fields
                if field in row
            }
        )
    )
    return content_hash(queue.model_dump(exclude={"reconciliation_receipt"}))


def bind_features(rows, evidence):
    by_hash = {r.queue_freeze_hash: r for r in evidence.rows}
    keys = [queue_freeze_hash(row) for row in rows]
    if (
        len(by_hash) != len(evidence.rows)
        or len(set(keys)) != len(keys)
        or set(keys) != set(by_hash)
    ):
        raise CollectionEvidenceError("collection_training_feature_members_mismatch")
    data = [by_hash[key] for key in keys]
    timely = [
        _time(row.latest_available_at) <= _time(queue["observed_at"])
        for queue, row in zip(rows, data, strict=True)
    ]
    frame = pd.DataFrame(
        [row.values for row in data],
        columns=[f.name for f in evidence.features],
        dtype=float,
    )
    return frame, timely


def partition_sample(ledger, task_id, request, partition):
    policy = request.outcome_policy.model_copy(
        update={"evaluation_cutoff": partition.knowledge_cutoff}
    )
    outcomes = build_collection_scorecard_outcomes(
        ledger, task_id, **partition.queue.model_dump(), policy=policy
    )
    rows = outcomes["rows"]
    start, stop = (
        _time(partition.observation_start),
        _time(partition.observation_end_exclusive),
    )
    if any(not start <= _time(r["observed_at"]) < stop for r in rows):
        raise CollectionEvidenceError("collection_training_outside_partition")
    evidence = read_declared_input(ledger, task_id, partition.features, QueueFeatures)
    frame, timely = bind_features(rows, evidence)
    selected = [
        i for i, row in enumerate(rows) if row["status"] == "mature" and timely[i]
    ]
    exclusions = {
        "unknown_outcome": outcomes["status_counts"]["unknown"],
        "ineligible": outcomes["status_counts"]["excluded"],
        "late_features": sum(
            r["status"] == "mature" and not t for r, t in zip(rows, timely, strict=True)
        ),
    }
    return {
        "frame": frame.iloc[selected].reset_index(drop=True),
        "rows": [rows[i] for i in selected],
        "accounts": {r["account_id"] for r in rows},
        "case_accounts": {r["case_id"]: r["account_id"] for r in rows},
        "total": len(rows),
        "exclusions": exclusions,
        "feature_hash": evidence.definition_hash,
        "features": evidence.features,
    }


def scoring_sample(ledger, task_id, queue_ref, feature_ref):
    queue = read_declared_input(ledger, task_id, queue_ref, ScorecardEvidence)
    rows = [q.model_dump() for q in queue.queue]
    if len({(q.account_id, q.observed_at) for q in queue.queue}) != len(rows):
        raise CollectionEvidenceError("collection_scorecard_duplicate_queue")
    with connect(ledger.settings.db_path) as conn:
        cases, checked, accounts, seen_case_times = {}, set(), {}, set()
        for q in queue.queue:
            if q.case_id not in cases:
                cases[q.case_id] = CollectionCase.model_validate(
                    ledger._get(conn, task_id, "case", q.case_id)
                )
            case = cases[q.case_id]
            key = (q.case_id, q.observed_at)
            if (
                case.content_hash != q.case_hash
                or case.unit != q.unit
                or _time(q.observed_at) < _time(case.opened_at)
                or _time(q.observed_at) > datetime.now(UTC)
                or accounts.setdefault(q.case_id, q.account_id) != q.account_id
                or key in seen_case_times
            ):
                raise CollectionEvidenceError(
                    "collection_scorecard_scoring_case_binding_invalid"
                )
            seen_case_times.add(key)
            source = (case.source_artifact_id, case.source_artifact_hash)
            if source not in checked:
                ledger._source(conn, task_id, *source)
                checked.add(source)
    evidence = read_declared_input(ledger, task_id, feature_ref, QueueFeatures)
    frame, timely = bind_features(rows, evidence)
    return rows, evidence, frame, timely
