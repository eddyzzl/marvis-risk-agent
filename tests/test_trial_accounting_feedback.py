"""Signed enrollment → activated local decision → versioned financial events → reuse."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash, iso_z
from marvis.decision_twin.trial_accounting import AccountingEvent, summarize_member
from marvis.packs.strategy.dsl import StrategyAction, StrategyRuleSpec, StrategySpec
from marvis.risk_context.post_loan_review import _registry
from tests.test_operations_api import _claim_role
from tests.test_randomized_trials import trial_environment, enrolled_trial
from tests.test_reference_deployment import _promotion, _install_activate
from tests.test_reference_rule_packages import register


@pytest.fixture
def carrier(tmp_path):
    env = trial_environment(tmp_path)
    admin = TestClient(env.app)
    _claim_role(env.app, admin, "admin")
    spec = StrategySpec(
        strategy_type="approval",
        rules=(
            StrategyRuleSpec(
                rule_id="allow",
                priority=1,
                condition={"op": "compare", "field": "x1", "operator": "<", "value": 1},
                action=StrategyAction(type="approval", reason_code="GOOD"),
            ),
        ),
        default_action=StrategyAction(type="review", reason_code="REVIEW"),
    )
    register(env.app, env.task, spec, "online-strategy")
    with connect(env.settings.db_path) as conn:
        row = conn.execute(
            "SELECT version,dsl_content_hash FROM strategies WHERE id='online-strategy'"
        ).fetchone()
    env.design["champion"] = {
        "strategy_id": "online-strategy",
        "version": row["version"],
        "strategy_hash": row["dsl_content_hash"],
    }
    url, _, enrollment = enrolled_trial(env)
    members = env.maker.get(url + "/assignments", params={"limit": 1000}).json()[
        "members"
    ]
    primary = next(m for m in members if m["arm"] == "champion" and m["primary_member"])
    package = env.maker.post(
        "/api/reference-decision/packages",
        json={
            "package_kind": "rule_only",
            "strategy_id": "online-strategy",
            "strategy_version": 1,
            "decision_node": "underwriting",
            "raw_schema": [
                {"name": "x1", "type": "number"},
                {"name": "x2", "type": "number"},
            ],
        },
    )
    assert package.status_code == 201, package.text
    package = package.json()["package_hash"]
    governed = (env.app, env.maker, env.checker, admin)
    _install_activate(governed, _promotion(governed, package))
    decision = admin.post(
        "/api/reference-decision/decisions",
        json={
            "request_id": primary["decision_id"],
            "expected_package_hash": package,
            "decision_node": "underwriting",
            "features": {"x1": 0.1, "x2": 2},
        },
    )
    assert decision.status_code == 200, decision.text
    result = decision.json()
    assert result["status"] == "decided"
    return SimpleNamespace(
        env=env,
        url=url + "/accounting",
        member=primary,
        decision=result,
        pack=package,
        membership=enrollment["membership_hash"],
        root=tmp_path,
    )


def test_real_trial_decision_corrections_unknowns_and_next_round_dataset(
    carrier, monkeypatch
):
    c = carrier
    start = datetime.fromisoformat(c.decision["created_at"])
    end = start + timedelta(days=10)
    now = [end + timedelta(seconds=1)]
    from marvis.decision_twin import trial_feedback

    class Clock(datetime):
        @classmethod
        def now(cls, tz=UTC):
            return now[0].astimezone(tz)

    monkeypatch.setattr(trial_feedback, "datetime", Clock)

    def event(name, kind, amount, **changes):
        return AccountingEvent.model_validate(
            {
                "assignment_id": c.member["assignment_id"],
                "decision_id": c.member["decision_id"],
                "decision_output_hash": c.decision["output_hash"],
                "package_hash": c.pack,
                "source_id": "ledger",
                "event_id": name,
                "revision": 1,
                "kind": kind,
                "amount_minor": amount,
                "currency": "CNY",
                "minor_unit_exponent": 2,
                "event_at": iso_z(end),
                "available_at": iso_z(end),
                **changes,
            }
        )

    events = [
        event("loan", "principal_advanced", 1000),
        event("paid", "principal_repaid", 400),
        event("int", "interest_received", 120),
        event("fund", "funding_paid", 70),
        event("ops", "operating_paid", 10),
        event("loss", "principal_written_off", 50),
        event("rev", "reversal", 20, reverses_event_id="int"),
    ]

    def close(events, **changes):
        return event(
            "close-" + c.member["assignment_id"],
            "close",
            None,
            members_hash=content_hash(
                sorted((e.event_id, e.content_hash) for e in events)
            ),
            **changes,
        )

    closed = close(events)
    ds_no = [0]

    def imported(entries, client=None):
        ds_no[0] += 1
        path = c.root / f"events-{ds_no[0]}.parquet"
        frame = pd.DataFrame([e.model_dump() for e in entries])
        frame.to_parquet(path, index=False)
        ds = _registry(c.env.settings).register_existing(
            path, task_id=c.env.task, role="trial_accounting_source"
        )
        return (client or c.env.maker).post(
            c.url + "/import",
            json={
                "dataset_id": ds.id,
                "dataset_content_hash": ds.content_hash,
                "enrollment_hash": c.membership,
            },
        )

    def summary(route="monitor", when=None):
        return c.env.maker.post(
            c.url + "/" + route,
            json={
                "evaluated_at": iso_z(when or now[0]),
                "enrollment_hash": c.membership,
            },
        )

    assert imported(events + [closed], c.env.outsider).status_code == 403
    initial = imported(events + [closed])
    assert initial.status_code == 201, initial.text
    assert initial.json()["inserted"] == 8
    assert imported(events + [closed]).json()["replayed"] == 8
    original = now[0]
    monitor = summary()
    assert monitor.status_code == 200, monitor.text
    arms = monitor.json()["arms"]
    assert (
        arms["champion"]["mature_units"] == 1
        and arms["champion"]["realized_profit_minor"] == -30
    )
    assert arms["champion"]["realized_net_cashflow_minor"] == -580
    assert (
        arms["challenger"]["mature_units"] == 0
        and arms["challenger"]["realized_profit_minor"] is None
    )
    assert monitor.json()["challenger_minus_champion_primary_mean"] is None
    late = summary(when=end - timedelta(seconds=1)).json()
    assert late["arms"]["champion"]["status_counts"]["immature_window"] == 1
    now[0] += timedelta(days=1)
    correction = event(
        "int",
        "interest_received",
        180,
        revision=2,
        previous_hash=events[2].content_hash,
        available_at=iso_z(now[0]),
    )
    assert imported([correction]).status_code == 201
    assert (
        summary().json()["arms"]["champion"]["status_counts"]["source_close_stale"] == 1
    )
    assert summary(when=original).json() == monitor.json()
    events[2] = correction
    corrected_close = close(
        events,
        revision=2,
        previous_hash=closed.content_hash,
        available_at=iso_z(now[0]),
    )
    assert imported([corrected_close]).status_code == 201
    result = summary("development-dataset")
    assert result.status_code == 201, result.text
    receipt = result.json()
    assert receipt == summary("development-dataset").json()
    assert receipt["source_report"]["arms"]["champion"]["realized_profit_minor"] == 30
    registry = _registry(c.env.settings)
    binding = registry.authenticate_dataset_binding(
        receipt["dataset_id"],
        expected_task_id=c.env.task,
        expected_content_hash=receipt["dataset_content_hash"],
    )
    material = registry.read_authenticated_binding_snapshot(binding)
    assert len(material) == sum(v["assigned_units"] for v in arms.values())
    assert material.realized_profit_minor.dropna().tolist() == [30]
    assert (
        material.loc[
            material.accounting_status != "mature", "realized_net_cashflow_minor"
        ]
        .isna()
        .all()
    )
    assert (
        imported([event("bad", "interest_received", 100, currency="USD")]).status_code
        == 409
    )
    assert (
        imported(
            [event("int", "interest_received", 500, revision=3, previous_hash="0" * 64)]
        ).status_code
        == 409
    )


def test_reversal_cannot_exceed_original_after_revision_or_cross_sources():
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=1)
    base = dict(
        assignment_id="a" * 64,
        decision_id="case",
        decision_output_hash="b" * 64,
        package_hash="c" * 64,
        source_id="bank",
        revision=1,
        event_at=iso_z(end),
        available_at=iso_z(end),
        currency="USD",
        minor_unit_exponent=2,
    )
    pay = AccountingEvent(
        **base, kind="principal_repaid", amount_minor=100, event_id="pay"
    )
    reversal = AccountingEvent(
        **base,
        kind="reversal",
        amount_minor=101,
        event_id="rev",
        reverses_event_id="pay",
    )
    close = AccountingEvent(
        **base,
        kind="close",
        members_hash=content_hash(
            sorted((e.event_id, e.content_hash) for e in [pay, reversal])
        ),
        event_id="close",
    )
    with pytest.raises(ValueError, match="cumulative reversal"):
        summarize_member([pay, reversal, close], ["bank"], start, 1)
