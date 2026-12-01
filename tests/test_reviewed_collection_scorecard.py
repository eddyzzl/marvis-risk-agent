"""Actual owned collection declarations, reviewed Plans and atomic, private outputs."""

from copy import deepcopy
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.collection.scorecard_review import (
    OUTPUT_KINDS,
    authorize_scorecard_artifact,
    authorize_scorecard_plan,
    prepare_collection_scorecard,
)
from marvis.collection.service import CashflowImport, CollectionMaterial
from marvis.db_schema import connect
from marvis.decision_twin._canonical import content_hash
from marvis.repositories.task_artifacts import TaskArtifactRepository
from tests import test_collection_scorecard_training as math_examples
from tests.test_operations_api import _claim_role
from tests.test_post_loan_reviewed_tools import gated


def collection_scenario(
    tmp_path, monkeypatch, *, run_mode="manual", target="roll_deterioration"
):
    app = create_app(tmp_path / "workspace")
    settings = app.state.settings
    maker = TestClient(app)
    actor = _claim_role(app, maker, "maker")["id"]
    other_client = TestClient(app)
    other = _claim_role(app, other_client, "maker")["id"]
    source_dir = settings.workspace / "inputs"
    source_dir.mkdir(exist_ok=True)
    created = maker.post(
        "/api/tasks",
        json={
            "model_name": "Collection",
            "validator": "qa",
            "task_type": "strategy",
            "run_mode": run_mode,
            "source_dir": str(source_dir),
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["id"]
    service = app.state.collection

    def material(body):
        return CollectionMaterial(
            material_id="fixture-" + content_hash(body),
            description="Deidentified local fixture",
            declarations=body,
        )

    source = service.material(task, material({"synthetic": True}), actor)
    store = SimpleNamespace(
        settings=settings,
        create_case=lambda task_id, case: service.create_case(task_id, case, actor),
        append=lambda task_id, events: service.cashflows(
            task_id, CashflowImport(events=events), actor
        ),
        reconcile=lambda task_id, request: service.reconcile(task_id, request, actor),
    )

    def registered(store, task_id, body):
        value = service.material(task_id, material(body), actor)
        return {
            "artifact_id": value["source_artifact_id"],
            "artifact_hash": value["source_artifact_hash"],
        }

    with monkeypatch.context() as scope:
        scope.setattr(math_examples, "register", registered)
        _, _, splits = math_examples.samples.__wrapped__(
            (
                store,
                task,
                {k: source[k] for k in ("source_artifact_id", "source_artifact_hash")},
            )
        )
    request = {
        "operation": "collection_scorecard",
        "workspace_revision": 0,
        "declaration": {
            "training": math_examples.config(splits, target),
            "scoring": {k: splits["oot"][k] for k in ("queue", "features")},
        },
    }
    return SimpleNamespace(
        client=maker,
        app=app,
        settings=settings,
        task=task,
        actor=actor,
        other=other,
        other_client=other_client,
        request=request,
    )


def test_native_collection_workflow_owns_all_three_artifacts(tmp_path, monkeypatch):
    env = collection_scenario(tmp_path, monkeypatch)
    prepared = prepare_collection_scorecard(
        env.settings, env.task, env.request, env.actor
    )
    review = prepared["slots"]["post_loan_review"]
    with pytest.raises(ValueError, match="actor_forbidden"):
        prepare_collection_scorecard(env.settings, env.task, env.request, env.other)
    with pytest.raises(ValueError, match="actor_forbidden"):
        authorize_scorecard_plan(env.settings, env.task, review, env.other)
    forged = deepcopy(review)
    forged["actor_id"] = env.other
    with pytest.raises(ValueError, match="review_invalid"):
        authorize_scorecard_plan(env.settings, env.task, forged, env.other)
    url, step = gated(env.client, env.task, prepared)
    decision = {
        "decision": "approve",
        "reason": "Reviewed declared training windows and frozen case authority",
        **step["confirmation_snapshot"],
    }
    assert (
        env.client.post(
            url + f"/steps/{step['id']}/decisions", json=decision
        ).status_code
        == 202
    )
    plan = env.client.get(url).json()["plan"]
    assert plan["status"] == "done", plan
    output = env.app.state.plan_repo.load_step_output(step["id"])
    assert output["counts"] == {"scored": 6, "source_rows": 6, "excluded": 0}
    assert output["summary"]["partitions"]["oot"]["evaluated_count"] == 6
    repo = TaskArtifactRepository(env.settings.db_path)
    for name, link in output["artifacts"].items():
        row = repo.get_for_task(env.task, link["artifact_id"])
        assert row["kind"] == OUTPUT_KINDS[name]
        assert row["content_hash"] == link["artifact_sha256"]
        authorize_scorecard_artifact(env.settings, env.task, row, env.actor)
        with pytest.raises(ValueError, match="actor_forbidden"):
            authorize_scorecard_artifact(env.settings, env.task, row, env.other)


def test_collection_registration_failure_rolls_back_every_output(tmp_path, monkeypatch):
    from marvis.packs.strategy import collection_scorecard_tool

    env = collection_scenario(
        tmp_path, monkeypatch, target="net_principal_repayment_rate"
    )
    prepared = prepare_collection_scorecard(
        env.settings, env.task, env.request, env.actor
    )
    original = TaskArtifactRepository.register_on_connection

    def fail_on_third(repo, conn, **kwargs):
        if kwargs["kind"] == OUTPUT_KINDS["accounts"]:
            raise OSError("injected registration failure")
        return original(repo, conn, **kwargs)

    monkeypatch.setattr(TaskArtifactRepository, "register_on_connection", fail_on_third)
    monkeypatch.setattr(collection_scorecard_tool, "_require_step", lambda *args: None)
    with pytest.raises(OSError, match="injected registration failure"):
        collection_scorecard_tool.tool_post_loan_collection_scorecard(
            prepared["slots"],
            SimpleNamespace(task_id=env.task, workspace=env.settings.workspace),
        )
    assert not list(
        (env.settings.tasks_dir / env.task / "collection" / "scorecards").rglob(
            "*.json"
        )
    )
    assert not [
        r
        for r in TaskArtifactRepository(env.settings.db_path).list_for_task(env.task)
        if r["kind"] in OUTPUT_KINDS.values()
    ]
    with connect(env.settings.db_path) as conn:
        assert not conn.execute(
            "SELECT 1 FROM collection_ownership WHERE task_id=? AND kind='scorecard'",
            (env.task,),
        ).fetchall()


def test_private_case_cannot_be_imported_via_a_makers_own_queue(tmp_path, monkeypatch):
    from marvis.collection.contracts import CollectionCase
    from marvis.collection.scorecard_outcomes import ScorecardEvidence
    from marvis.collection.scorecard_samples import ArtifactRef, read_declared_input

    env = collection_scenario(tmp_path, monkeypatch)
    service = env.app.state.collection
    material = service.material(
        env.task,
        CollectionMaterial(
            material_id="other-source",
            description="Synthetic source for the second maker",
            declarations={"synthetic": True},
        ),
        env.other,
    )
    other_case = CollectionCase(
        case_id="other-case",
        subject_namespace="test",
        subject_token="f" * 64,
        unit=math_examples.UNIT,
        opening_balance_minor=1000,
        opened_at="2026-01-01T00:00:00Z",
        source_assurance="local_reference",
        **{k: material[k] for k in ("source_artifact_id", "source_artifact_hash")},
    )
    service.create_case(env.task, other_case, env.other)
    scoring = env.request["declaration"]["scoring"]
    original = read_declared_input(
        service.ledger, env.task, ArtifactRef(**scoring["queue"]), ScorecardEvidence
    ).model_dump()
    original["queue"][0].update(
        case_id=other_case.case_id, case_hash=other_case.content_hash
    )
    swapped = service.material(
        env.task,
        CollectionMaterial(
            material_id="borrowed-case", description="Synthetic", declarations=original
        ),
        env.actor,
    )
    scoring["queue"] = {
        "artifact_id": swapped["source_artifact_id"],
        "artifact_hash": swapped["source_artifact_hash"],
    }
    with pytest.raises(ValueError, match="case_actor_forbidden"):
        prepare_collection_scorecard(env.settings, env.task, env.request, env.actor)


def test_repayment_backfill_invalidates_fit_and_previous_reviews_remain_readable(
    tmp_path, monkeypatch
):
    from marvis.collection.contracts import CashflowEvent
    from marvis.collection.scorecard_review import verify_scorecard_on_connection
    from marvis.data.workspace import DataWorkspaceDraft
    from marvis.repositories.data_workspace import DataWorkspaceRepository

    env = collection_scenario(
        tmp_path, monkeypatch, target="net_principal_repayment_rate"
    )
    service = env.app.state.collection
    review = prepare_collection_scorecard(
        env.settings, env.task, env.request, env.actor
    )["slots"]["post_loan_review"]
    identity = "SYNTHETIC-ACCOUNT-oot-0"
    case = service.case(env.task, identity, env.actor)
    extra = CashflowEvent(
        case_id=identity,
        event_id="supplement",
        source_id="bank",
        kind="payment",
        amount_minor=50,
        unit=case["unit"],
        event_at="2026-10-05T00:00:00Z",
        available_at="2026-10-06T00:00:00Z",
        source_assurance="local_reference",
        **{k: case[k] for k in ("source_artifact_id", "source_artifact_hash")},
    )
    service.cashflows(env.task, CashflowImport(events=[extra]), env.actor)
    with (
        connect(env.settings.db_path) as conn,
        pytest.raises(ValueError, match="review_stale"),
    ):
        verify_scorecard_on_connection(service, conn, env.task, review, env.actor)
    DataWorkspaceRepository(env.settings.db_path).save(
        env.task, DataWorkspaceDraft(page="history"), expected_revision=0
    )
    assert (
        authorize_scorecard_plan(env.settings, env.task, review, env.actor).operation
        == "collection_scorecard"
    )
