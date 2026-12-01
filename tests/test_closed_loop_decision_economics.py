"""Follow one task from observed offer prices to the measured, fixed-sample trial endpoint."""

from datetime import UTC, datetime, timedelta
import hashlib
import io

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from marvis.decision_twin import trial_feedback
from marvis.decision_twin._canonical import content_hash, iso_z
from marvis.decision_twin.trial_accounting import AccountingEvent
from marvis.packs.strategy.dsl import (
    StrategyAction,
    StrategySpec,
    canonical_strategy_json,
)
from tests.test_operations_api import _claim_role
from tests.test_randomized_trials import enrolled_trial, trial_environment
from tests.test_reference_deployment import _install_activate, _promotion
from tests.test_reference_rule_packages import register
from tests.test_strategy_price_response import history as offer_history


def upload(env, frame, name):
    response = env.maker.post(
        f"/api/tasks/{env.task}/datasets/upload",
        files={"file": (name + ".parquet", frame.to_parquet(index=False))},
        data={"role": "sample"},
    )
    assert response.status_code == 201, response.text
    ds = response.json()["datasets"][0]
    return {"dataset_id": ds["id"], "content_hash": ds["content_hash"]}


def price_candidates(env, history):
    frame, training = history
    url = f"/api/tasks/{env.task}/price-response"
    trained = env.maker.post(
        url + "/models",
        json={"source": upload(env, frame, "offers"), "training": training},
    )
    assert trained.status_code == 200, trained.text
    fit = trained.json()
    assert fit["evaluation"]["partitions"]["oot"]["supported"] == 8
    model = {
        key: fit[key] for key in ("artifact_id", "artifact_content_hash", "model_hash")
    }
    population = pd.DataFrame(
        {
            "score": [0.7],
            "pd": [0.0],
            "segment": ["A"],
            "observed": ["2026-04-01T00:00:00Z"],
            "available": ["2026-03-31T00:00:00Z"],
        }
    )
    response = env.maker.post(
        url + "/scenarios",
        json={
            "model": model,
            "source": upload(env, population, "pricing"),
            "columns": {
                "score_col": "score",
                "pd_col": "pd",
                "segment_col": "segment",
                "observed_at_col": "observed",
                "features_available_at_col": "available",
            },
            "assumptions": {
                "pd_horizon_months": 1,
                "monthly_prepayment_rate": 0,
                "lgd": 0.5,
                "term_months": 1,
                "funding_rate": 0,
                "cost_per_loan": 1,
                "el_ead_max": 0.2,
            },
            "limit_grid": [1000],
            "rate_grid": [0.1, 0.3, 0.4],
            "band_edges": [0, 1],
        },
    )
    assert response.status_code == 200, response.text
    scenario = response.json()
    grid = scenario["result"]
    assert grid["formula_version"] == "profit.v3"
    low, current, outside = grid["matrix"]
    assert low["expected_profit"] == pytest.approx(0.75 * (750 * 0.1 / 12 - 1))
    assert current["expected_profit"] == pytest.approx(0.25 * (250 * 0.3 / 12 - 1))
    assert outside["expected_profit"] is None and not outside["feasible"]
    assert grid["recommended"][0]["rate"] == low["rate"]
    return scenario, {
        "champion": current["rate"],
        "challenger": grid["recommended"][0]["rate"],
    }


def execute_arm(env, admin, arm, members, expected_rate):
    policy = env.design[arm]
    package = env.maker.post(
        "/api/reference-decision/packages",
        json={
            "package_kind": "rule_only",
            "strategy_id": policy["strategy_id"],
            "strategy_version": policy["version"],
            "decision_node": "pricing",
            "raw_schema": [
                {"name": "x1", "type": "number"},
                {"name": "x2", "type": "number"},
            ],
        },
    )
    assert package.status_code == 201, package.text
    digest = package.json()["package_hash"]
    governed = (env.app, env.maker, env.checker, admin)
    _install_activate(
        governed, _promotion(governed, digest, strategy_id=policy["strategy_id"])
    )
    decisions = []
    for row in members:
        if row["arm"] == arm and row["primary_member"]:
            applied = admin.post(
                "/api/reference-decision/decisions",
                json={
                    "request_id": row["decision_id"],
                    "expected_package_hash": digest,
                    "decision_node": "pricing",
                    "features": {"x1": 0.1, "x2": 0.2},
                },
            )
            assert applied.status_code == 200, applied.text
            decision = applied.json()
            assert decision["action"]["value"] == expected_rate
            decisions.append((row, decision))
    return decisions


def test_pricing_scenario_to_realized_outcomes_for_both_arms(tmp_path, monkeypatch):
    env = trial_environment(tmp_path, count=12)
    admin = TestClient(env.app)
    _claim_role(env.app, admin, "admin")
    scenario, rates = price_candidates(env, offer_history.__wrapped__())
    for arm, rate in rates.items():
        spec = StrategySpec(
            strategy_type="pricing",
            default_action=StrategyAction(
                type="pricing", value=rate, reason_code="PRICE"
            ),
            metadata={
                "scenario_artifact_id": scenario["artifact_id"],
                "scenario_hash": scenario["artifact_content_hash"],
            },
        )
        identity = f"tested-price-{arm}"
        # These two validated strategy assets are prerequisites for local activation.
        register(env.app, env.task, spec, identity)
        env.design[arm] = {
            "strategy_id": identity,
            "version": 1,
            "strategy_hash": hashlib.sha256(
                canonical_strategy_json(spec).encode()
            ).hexdigest(),
        }
    env.design["population"].update(upload(env, env.frame, "eligibility"))
    env.design["primary_metric"]["minimum_detectable_effect"] = 100
    env.design["attrition"] = 0
    url, _, enrollment = enrolled_trial(env)
    members = env.maker.get(url + "/assignments").json()["members"]
    assert enrollment["unit_counts"] == {"champion": 2, "challenger": 2}
    snapshot = {
        "enrollment_hash": enrollment["membership_hash"],
        "evaluated_at": iso_z(datetime.now(UTC)),
    }
    assert (
        env.maker.post(
            url + "/accounting/development-dataset", json=snapshot
        ).status_code
        == 409
    )

    events, closes = [], []
    for arm, rate in rates.items():
        for row, decision in execute_arm(env, admin, arm, members, rate):
            close_at = datetime.fromisoformat(decision["created_at"]) + timedelta(
                days=10
            )
            facts = dict(
                assignment_id=row["assignment_id"],
                decision_id=row["decision_id"],
                decision_output_hash=decision["output_hash"],
                package_hash=decision["package_hash"],
                source_id="ledger",
                revision=1,
                currency="CNY",
                minor_unit_exponent=2,
                event_at=iso_z(close_at),
                available_at=iso_z(close_at),
            )
            collected = AccountingEvent(
                **facts,
                event_id="fee-" + row["decision_id"],
                kind="fees_received",
                amount_minor=100 if arm == "champion" else 70,
            )
            events.append(collected)
            closes.append(
                AccountingEvent(
                    **facts,
                    event_id="close-" + row["assignment_id"],
                    kind="close",
                    members_hash=content_hash(
                        [[collected.event_id, collected.content_hash]]
                    ),
                )
            )
    cutoff = datetime.now(UTC) + timedelta(days=11)

    class MatureClock(datetime):
        @classmethod
        def now(cls, tz=UTC):
            return cutoff.astimezone(tz)

    monkeypatch.setattr(trial_feedback, "datetime", MatureClock)
    snapshot["evaluated_at"] = iso_z(cutoff)

    def import_events(batch, name):
        source = upload(env, pd.DataFrame(e.model_dump() for e in batch), name)
        imported = env.maker.post(
            url + "/accounting/import",
            json={
                "dataset_id": source["dataset_id"],
                "dataset_content_hash": source["content_hash"],
                "enrollment_hash": enrollment["membership_hash"],
            },
        )
        assert imported.status_code == 201, imported.text

    import_events(events, "fees")
    before = env.maker.post(url + "/accounting/monitor", json=snapshot).json()
    assert before["challenger_minus_champion_primary_mean"] is None
    assert all(
        arm["status_counts"] == {"source_close_missing": 2}
        for arm in before["arms"].values()
    )
    import_events(closes, "close")
    monitor = env.maker.post(url + "/accounting/monitor", json=snapshot).json()
    assert (
        monitor["fixed_sample_and_coverage_complete"]
        and not monitor["automatic_winner_or_action"]
    )
    assert monitor["challenger_minus_champion_primary_mean"] == -30
    assert {
        arm: totals["realized_profit_minor"] for arm, totals in monitor["arms"].items()
    } == {
        "champion": 200,
        "challenger": 140,
    }
    published = env.maker.post(url + "/accounting/development-dataset", json=snapshot)
    assert published.status_code == 201, published.text
    source = published.json()
    assert source["source_report"] == monitor
    downloaded = env.maker.get(
        f"/api/tasks/{env.task}/datasets/{source['dataset_id']}/download"
    )
    assert downloaded.status_code == 200, downloaded.text
    assert (
        hashlib.sha256(downloaded.content).hexdigest() == source["dataset_content_hash"]
    )
    next_round = pd.read_parquet(io.BytesIO(downloaded.content))
    assert set(next_round.assignment_id) == {
        m["assignment_id"] for m in members if m["primary_member"]
    }
    assert next_round.groupby("arm").realized_profit_minor.mean().to_dict() == {
        "champion": 100,
        "challenger": 70,
    }
