"""Real local approvals and repeatable randomization of an independently sized cohort."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import math
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from marvis.app import create_app
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash
from marvis.decision_twin.trial_design import TrialDesign, sample_plan
from marvis.decision_twin.trials import RandomizedTrials
from marvis.packs.strategy.strategy import build_strategy_from_spec
from marvis.repositories.strategy import StrategyRepository
from marvis.repositories.tasks import TaskRepository
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.repositories.datasets import DatasetRepository
from tests.test_operations_api import _claim_role
from tests.test_strategy_apply_tool import _spec, _task


def trial_environment(tmp_path, *, count=80, change_frame=None):
    app = create_app(tmp_path / "workspace")
    settings = app.state.settings
    maker, checker, outsider = (TestClient(app) for _ in range(3))
    actor = _claim_role(app, maker, "maker")["id"]
    _claim_role(app, checker, "checker")
    _claim_role(app, outsider, "maker")
    task = _task(TaskRepository(settings.db_path), tmp_path, "Trial")
    repo = StrategyRepository(settings.db_path)
    policies = {}
    for i, kind in enumerate(("champion", "challenger")):
        spec = _spec("pricing")
        spec["rules"][0]["condition"]["value"] = i
        strategy = build_strategy_from_spec(spec)
        repo.create_strategy(task.id, strategy)
        with connect(settings.db_path) as conn:
            row = conn.execute(
                "SELECT id,version,dsl_content_hash FROM strategies WHERE id=?",
                (strategy.id,),
            ).fetchone()
            policies[kind] = {
                "strategy_id": row["id"],
                "strategy_hash": row["dsl_content_hash"],
                "version": row["version"],
            }
    frame = pd.DataFrame(
        [
            {
                "decision": f"op-{i}-{j}",
                "subject": content_hash(["synthetic subject", i]),
                "eligible": i < count - 1,
                "primary": i < count - 1 and j == 0,
                "available": "2026-01-01T00:00:00Z",
            }
            for i in range(count)
            for j in range(2)
        ]
    )
    if change_frame:
        change_frame(frame)
    source = tmp_path / "trial.parquet"
    frame.to_parquet(source, index=False)
    registry = DatasetRegistry(
        DatasetRepository(settings.db_path),
        DataBackend(settings.datasets_dir),
        settings.datasets_dir,
    )
    binding = registry.register_existing(
        source, task_id=task.id, role="trial_eligibility"
    )
    design = {
        "trial_id": "trial-A",
        **policies,
        "population": {
            "dataset_id": binding.id,
            "content_hash": binding.content_hash,
            "randomization_unit": "independent subject",
            "decision_id_col": "decision",
            "subject_key_col": "subject",
            "eligible_col": "eligible",
            "primary_member_col": "primary",
            "eligibility_available_at_col": "available",
            "eligibility_definition": "Frozen synthetic eligible pricing offers",
        },
        "primary_metric": {
            "kind": "continuous",
            "name": "realized_profit_minor",
            "definition": "Net earned interest and fees less declared expenses and recognized losses",
            "unit": "minor_units",
            "improvement": "higher",
            "measurement_days": 10,
            "standard_deviation": 10.0,
            "minimum_detectable_effect": 20.0,
            "assumption_source": "deidentified validation fixture",
        },
        "accounting": {
            "currency": "CNY",
            "minor_unit_exponent": 2,
            "expected_sources": ["ledger"],
            "measurement_days": 10,
        },
        "challenger_share": 0.4,
        "two_sided_alpha": 0.05,
        "power": 0.8,
        "attrition": 0.1,
        "stopping_rule": "fixed_sample_and_complete_measurement_window",
    }
    return SimpleNamespace(
        app=app,
        settings=settings,
        task=task.id,
        actor=actor,
        maker=maker,
        checker=checker,
        outsider=outsider,
        base=f"/api/tasks/{task.id}/randomized-trials",
        design=design,
        source=source,
        frame=frame,
    )


def enrolled_trial(env):
    created = env.maker.post(env.base, json=env.design)
    assert created.status_code == 201, created.text
    trial = created.json()
    url = env.base + "/" + env.design["trial_id"]
    approval = env.checker.post(
        url + "/approval",
        json={
            "design_hash": trial["design_hash"],
            "decision": "approve",
            "reason": "Reviewed trial",
        },
    )
    assert approval.status_code == 200, approval.text
    req = {
        "design_hash": trial["design_hash"],
        "approval_hash": approval.json()["approval_hash"],
    }
    enrolled = env.maker.post(url + "/enroll", json=req)
    assert enrolled.status_code == 200, enrolled.text
    return url, req, enrolled.json()


def test_frozen_cohort_approval_repeat_subjects_fixed_stop_and_replay(tmp_path):
    env = trial_environment(tmp_path)
    created = env.maker.post(env.base, json=env.design)
    assert created.status_code == 201, created.text
    trial = created.json()
    url = env.base + "/trial-A"
    assert "members" not in trial and "seed" not in trial
    assert env.maker.post(env.base, json=env.design).json() == trial
    assert env.outsider.get(url).status_code == 403
    assert env.maker.get(url + "/assignments").status_code == 404
    decision = {
        "design_hash": trial["design_hash"],
        "decision": "approve",
        "reason": "Checked fixed sample and maturity horizon",
    }
    assert env.maker.post(url + "/approval", json=decision).status_code == 403
    assert (
        env.checker.post(
            url + "/approval", json={**decision, "design_hash": "0" * 64}
        ).status_code
        == 409
    )
    approval = env.checker.post(url + "/approval", json=decision).json()
    req = {
        "design_hash": trial["design_hash"],
        "approval_hash": approval["approval_hash"],
    }
    assert env.outsider.post(url + "/enroll", json=req).status_code == 403
    assert (
        env.maker.post(
            url + "/enroll", json={**req, "approval_hash": "0" * 64}
        ).status_code
        == 409
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(lambda _: env.maker.post(url + "/enroll", json=req), range(2))
        )
    assert [r.status_code for r in replies] == [200, 200]
    result = replies[0].json()
    assert result == replies[1].json()
    assert result["unit_counts"] == {
        arm: data["enrolled_units"]
        for arm, data in trial["sample_plan"]["arms"].items()
    }
    assert result["winner"] is None and result["external_execution_verified"] is False
    data = env.maker.get(url + "/assignments", params={"limit": 100}).json()["members"]
    assert len(data) == len({r["decision_id"] for r in data}) == result["member_count"]
    assert all(
        r["subject_key"] != content_hash(["synthetic subject", 79]) for r in data
    )
    for key in {r["subject_key"] for r in data}:
        records = [r for r in data if r["subject_key"] == key]
        assert len(records) == 2 and len({r["arm"] for r in records}) == 1
        assert sum(r["primary_member"] for r in records) == 1
    for row in data:
        assert row["receipt_hash"] == content_hash(
            {k: v for k, v in row.items() if k != "receipt_hash"}
        )
        assert row["strategy_hash"] == env.design[row["arm"]]["strategy_hash"]
    assert env.outsider.get(url + "/assignments").status_code == 403
    assert env.checker.get(url + "/replay").json()["membership_hash"] == content_hash(
        data
    )
    restarted = RandomizedTrials(env.settings, env.task).read(
        "trial-A", env.actor, require_enrollment=True
    )
    assert restarted["enrollment"]["members"] == data
    assert env.maker.get(url).json()["enrollment"] == result


def test_design_supports_binary_and_continuous_distinct_units_and_rejects_shortfalls(
    tmp_path,
):
    env = trial_environment(tmp_path, count=4)
    design = env.design
    plan = sample_plan(TrialDesign.model_validate(design))
    # At a standardized difference of 2, alpha .05, power .8, split 60:40.
    assert plan["arms"] == {
        "champion": {"analyzable_units": 5, "enrolled_units": 6},
        "challenger": {"analyzable_units": 4, "enrolled_units": 5},
    }
    binary = deepcopy(design)
    binary["primary_metric"].update(
        name="repaid",
        definition="Fully repaid by day 10",
        unit="proportion",
        kind="binary",
        improvement="higher",
        baseline_probability=0.2,
        minimum_detectable_effect=0.2,
    )
    binary["primary_metric"].pop("standard_deviation")
    alternative = sample_plan(TrialDesign.model_validate(binary))
    h = 2 * (math.asin(math.sqrt(0.4)) - math.asin(math.sqrt(0.2)))
    n = ((1.959963984540054 + 0.8416212335729143) / h) ** 2
    assert alternative["arms"]["champion"]["analyzable_units"] == math.ceil(n / 0.4)
    assert alternative["arms"]["challenger"]["analyzable_units"] == math.ceil(n / 0.6)
    created = env.maker.post(env.base, json=design).json()
    url = env.base + "/trial-A"
    assert (
        env.checker.post(
            url + "/approval",
            json={
                "design_hash": created["design_hash"],
                "decision": "approve",
                "reason": "too few independent units",
            },
        ).json()["detail"]["code"]
        == "randomized_trial_insufficient_eligible_units"
    )
    assert env.maker.get(url).json()["approval"] is None
    rejected = env.checker.post(
        url + "/approval",
        json={
            "design_hash": created["design_hash"],
            "decision": "reject",
            "reason": "too few independent units",
        },
    ).json()
    assert (
        env.maker.post(
            url + "/enroll",
            json={
                "design_hash": created["design_hash"],
                "approval_hash": rejected["approval_hash"],
            },
        ).status_code
        == 409
    )


@pytest.mark.parametrize("issue", ["future", "duplicate", "double_primary"])
def test_invalid_eligibility_fails_before_creating_trial(tmp_path, issue):
    def change(frame):
        if issue == "future":
            frame.at[0, "available"] = (
                datetime.now(UTC) + timedelta(days=5)
            ).isoformat()
        elif issue == "duplicate":
            frame.at[1, "decision"] = frame.at[0, "decision"]
        else:
            frame.at[1, "primary"] = True

    env = trial_environment(tmp_path, change_frame=change)
    assert env.maker.post(env.base, json=env.design).status_code == 409
    assert env.maker.get(env.base + "/trial-A").status_code == 404


def test_institution_checker_uses_only_current_read_and_approval_grants(tmp_path):
    from marvis.institution.policy import claim_resource, grant_resource
    from tests.test_institution_identity import _login, institution

    env = trial_environment(tmp_path)
    configured = institution.__wrapped__(tmp_path)
    app, _, subjects, _ = configured
    db = app.state.settings.db_path
    owner = subjects["alice"]["id"]
    checker = subjects["bob"]["id"]
    claim_resource(db, subjects["admin"]["id"], "task", env.task, owner, 0)
    alice, bob = _login(configured, "alice"), _login(configured, "bob")
    created = alice.post(env.base, json=env.design)
    assert created.status_code == 201, created.text
    url = env.base + "/trial-A"
    decision = {
        "design_hash": created.json()["design_hash"],
        "decision": "approve",
        "reason": "Approved fixed cohort",
    }
    assert bob.post(url + "/approval", json=decision).status_code == 403
    grant_resource(db, owner, "task", env.task, checker, ["read", "approve"], 0)
    reply = bob.post(url + "/approval", json=decision)
    assert reply.status_code == 200, reply.text
    approval = reply.json()["approval_hash"]
    assert (
        bob.post(
            url + "/enroll",
            json={"design_hash": decision["design_hash"], "approval_hash": approval},
        ).status_code
        == 403
    )
    assert (
        alice.post(
            url + "/enroll",
            json={"design_hash": decision["design_hash"], "approval_hash": approval},
        ).status_code
        == 200
    )


def test_registration_rolls_back_and_revalidates_policies_before_writing(
    tmp_path, monkeypatch
):
    import sqlite3

    env = trial_environment(tmp_path)
    design = env.maker.post(env.base, json=env.design).json()
    url = env.base + "/trial-A"
    approval = env.checker.post(
        url + "/approval",
        json={
            "design_hash": design["design_hash"],
            "decision": "approve",
            "reason": "Reviewed policy versions",
        },
    ).json()
    req = {
        "design_hash": design["design_hash"],
        "approval_hash": approval["approval_hash"],
    }
    original = RandomizedTrials._put

    def fail_after_insert(self, conn, trial_id, kind, body):
        original(self, conn, trial_id, kind, body)
        raise RuntimeError("injected after insert")

    with monkeypatch.context() as scope:
        scope.setattr(RandomizedTrials, "_put", fail_after_insert)
        assert env.maker.post(url + "/enroll", json=req).status_code == 409
    assert env.maker.get(url).json()["enrollment"] is None
    db = env.settings.db_path
    with connect(db) as conn:
        conn.execute(
            "UPDATE strategies SET version=version+1 WHERE id=?",
            (env.design["challenger"]["strategy_id"],),
        )
    error = env.maker.post(url + "/enroll", json=req)
    assert error.json()["detail"]["code"] == "randomized_trial_policy_binding_changed"
    assert env.maker.get(url + "/assignments").status_code == 404
    with connect(db) as conn, pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE decision_trial_evidence SET body='{}' WHERE kind='design'")


def test_retired_policy_still_replays_the_original_enrollment(tmp_path):
    env = trial_environment(tmp_path)
    url, _, enrollment = enrolled_trial(env)
    with connect(env.settings.db_path) as conn:
        conn.execute(
            "UPDATE strategies SET status='retired', asset_status='retired' WHERE id=?",
            (env.design["champion"]["strategy_id"],),
        )
    replayed = env.checker.get(url + "/replay")
    assert replayed.status_code == 200, replayed.text
    assert replayed.json()["membership_hash"] == enrollment["membership_hash"]
