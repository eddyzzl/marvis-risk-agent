"""Account for measured trial cash using integer minor units and declared source closes."""

from collections import defaultdict
from datetime import timedelta
from typing import Literal

from pydantic import Field, model_validator

from marvis.collection.contracts import Contract, Hash, Identity, Minor
from marvis.decision_twin._canonical import content_hash, parse_datetime
from marvis.decision_twin.batch_material import timestamp


BRIDGE = {
    # Net cash, recognized profit. Borrower principal is a balance movement.
    "principal_advanced": (-1, 0),
    "principal_repaid": (1, 0),
    "interest_received": (1, 1),
    "fees_received": (1, 1),
    "funding_paid": (-1, -1),
    "operating_paid": (-1, -1),
    "principal_written_off": (0, -1),
    "written_off_principal_recovered": (1, 1),
}


class AccountingEvent(Contract):
    assignment_id: Hash
    decision_id: Identity
    decision_output_hash: Hash
    package_hash: Hash
    source_id: Identity
    event_id: Identity
    revision: int = Field(ge=1)
    previous_hash: Hash | None = None
    kind: Literal[
        "principal_advanced",
        "principal_repaid",
        "interest_received",
        "fees_received",
        "funding_paid",
        "operating_paid",
        "principal_written_off",
        "written_off_principal_recovered",
        "reversal",
        "close",
    ]
    event_at: str
    available_at: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    minor_unit_exponent: int = Field(ge=0, le=4)
    amount_minor: Minor | None = None
    reverses_event_id: Identity | None = None
    members_hash: Hash | None = None

    @model_validator(mode="after")
    def valid(self):
        if (self.revision == 1) != (self.previous_hash is None):
            raise ValueError("event revision requires its predecessor hash")
        if timestamp(self.available_at, "available_at") < timestamp(
            self.event_at, "event_at"
        ):
            raise ValueError("accounting evidence available before event")
        if (self.kind == "close") != (self.members_hash is not None) or (
            self.kind == "close"
        ) != (self.amount_minor is None):
            raise ValueError("source close requires a membership hash and no amount")
        if (self.kind == "reversal") != (
            self.reverses_event_id is not None
        ) or self.reverses_event_id == self.event_id:
            raise ValueError("invalid payment reversal reference")
        return self


class ImportTrialFeedback(Contract):
    dataset_id: Identity
    dataset_content_hash: Hash
    enrollment_hash: Hash
    environment: Literal["local-reference:production"] = "local-reference:production"


class TrialFeedbackSnapshot(Contract):
    enrollment_hash: Hash
    evaluated_at: str
    environment: Literal["local-reference:production"] = "local-reference:production"


def summarize_member(events, sources, at, days):
    end = at + timedelta(days=days)
    flows = [
        e
        for e in events
        if e.kind != "close" and at <= timestamp(e.event_at, "event_at") <= end
    ]
    closes = {
        e.source_id: e
        for e in events
        if e.kind == "close" and timestamp(e.event_at, "event_at") == end
    }
    if set(closes) != set(sources):
        return "source_close_missing", None
    for source, close in closes.items():
        members = sorted(
            (e.event_id, e.content_hash) for e in flows if e.source_id == source
        )
        if content_hash(members) != close.members_hash:
            return "source_close_stale", None
    totals = flow_totals(flows)
    net_cash = sum(totals[k] * v[0] for k, v in BRIDGE.items())
    profit = sum(totals[k] * v[1] for k, v in BRIDGE.items())
    return "mature", {
        "realized_net_cashflow_minor": net_cash,
        "realized_profit_minor": profit,
        **totals,
    }


def flow_totals(flows):
    totals = {key: 0 for key in BRIDGE}
    originals = {(e.source_id, e.event_id): e for e in flows if e.kind != "reversal"}
    reversed_parts = defaultdict(int)
    for e in flows:
        if e.kind == "reversal":
            key = (e.source_id, e.reverses_event_id)
            parent = originals.get(key)
            if parent is None or parse_datetime(
                e.event_at, "event_at"
            ) < parse_datetime(parent.event_at, "event_at"):
                raise ValueError(
                    "reversal must refer to a prior flow in this decision and accounting window"
                )
            reversed_parts[key] += e.amount_minor
            if reversed_parts[key] > parent.amount_minor:
                raise ValueError("cumulative reversal exceeds the source transaction")
            totals[parent.kind] -= e.amount_minor
        else:
            totals[e.kind] += e.amount_minor
    return totals
