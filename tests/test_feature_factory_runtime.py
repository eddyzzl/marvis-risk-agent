"""Real Plan HTTP and isolated native Tool execution for the feature factory."""
from pathlib import Path
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.db_schema import connect
from marvis.domain import TaskCreate
from marvis.plugins.contracts import ToolContext
from marvis.plugins.manifest import ToolRef
from marvis.repositories.tasks import TaskRepository
from marvis.risk_context.feature_factory_service import FeatureFactoryInput
from tests.test_feature_factory_governance import inputs as registered_inputs
from tests.test_operations_api import _claim_role


@pytest.fixture
def runtime(tmp_path):
    app = create_app(tmp_path / "workspace")
    client, other = TestClient(app), TestClient(app)
    actor = _claim_role(app, client, "maker")["id"]
    _claim_role(app, other, "maker")
    task = TaskRepository(app.state.settings.db_path).create_task(TaskCreate(
        model_name="明细特征工作流合成验收", model_version="synthetic", validator="Synthetic", source_dir=str(tmp_path),
        task_type="modeling", run_mode="manual",
    ))
    service, request = registered_inputs(app.state.settings, task.id, actor)
    proposal = service.prepare(task.id, request, actor)
    return SimpleNamespace(app=app, client=client, other=other, actor=actor, task=task.id,
                           service=service, proposal=proposal,
                           inputs=FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"]))


def gated_plan(rt, *, already_computed=False):
    response = rt.client.post(f"/api/tasks/{rt.task}/plans", json={"goal": "明细特征工厂", "slots": {
        "feature_request_id": rt.proposal["request_id"], "feature_proposal_hash": rt.proposal["proposal_hash"],
    }})
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    response = rt.client.post(f"/api/plans/{plan['id']}/confirm", json=plan["confirmation_snapshot"])
    assert response.status_code == 200, response.text
    response = rt.client.post(f"/api/plans/{plan['id']}/run")
    assert response.status_code == 202, response.text
    plan = rt.client.get(f"/api/plans/{plan['id']}").json()["plan"]
    assert plan["status"] == "awaiting_confirm", plan
    assert rt.service.read(rt.task, rt.inputs, rt.actor)["status"] == ("completed" if already_computed else "needs_confirmation")
    return plan


def approve(rt, plan):
    step = plan["steps"][0]
    response = rt.client.post(f"/api/plans/{plan['id']}/steps/{step['id']}/decisions", json={
        "decision": "approve", "reason": "已确认合成两表、观察时点和来源可知口径",
        **step["confirmation_snapshot"],
    })
    assert response.status_code == 202, response.text
    response = rt.client.get(f"/api/plans/{plan['id']}")
    assert response.status_code == 200, response.text
    return response.json()["plan"]


def test_native_human_gate_runs_the_factory_and_commits_a_bound_receipt(runtime):
    rt = runtime
    plan = gated_plan(rt)
    assert rt.other.get(f"/api/plans/{plan['id']}").status_code == 403
    completed = approve(rt, plan)
    assert completed["status"] == "done", completed
    result = rt.service.read(rt.task, rt.inputs, rt.actor)
    assert result["status"] == "completed" and result["row_count"] == 1
    with connect(rt.app.state.settings.db_path) as conn:
        receipts = conn.execute("SELECT * FROM task_artifacts WHERE task_id=? AND kind='native_tool_producer_receipt'", (rt.task,)).fetchall()
        assert len(receipts) == 1
        assert Path(receipts[0]["path"]).is_file()
        assert conn.execute("SELECT count(*) FROM feature_factory_executions WHERE state='completed'").fetchone()[0] == 1


def test_runner_and_raw_entrypoint_cannot_execute_without_reviewed_native_dispatch(runtime):
    from marvis.packs.feature.factory_tools import tool_build_detail_features

    rt = runtime
    result = rt.app.state.tool_runner.invoke(ToolRef("feature", "build_detail_features"),
                                             rt.inputs.model_dump(), task_id=rt.task)
    assert result.ok is False and result.error_kind == "authorization"
    context = ToolContext(task_id=rt.task, seed=None, datasets_root=rt.app.state.settings.datasets_dir,
                          workspace=rt.app.state.settings.workspace)
    with pytest.raises(ValueError, match="feature_native_dispatch_required"):
        tool_build_detail_features(rt.inputs.model_dump(), context)
    assert rt.service.read(rt.task, rt.inputs, rt.actor)["execution_started"] is False


def test_new_native_invocation_of_same_request_records_reuse_without_another_calculation(runtime):
    rt = runtime
    assert approve(rt, gated_plan(rt))["status"] == "done"
    assert approve(rt, gated_plan(rt, already_computed=True))["status"] == "done"
    with connect(rt.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM audit WHERE kind='feature.factory.completed'").fetchone()[0] == 1
        receipts = conn.execute("SELECT path FROM task_artifacts WHERE task_id=? AND kind='native_tool_producer_receipt'", (rt.task,)).fetchall()
    assert len(receipts) == 2
    assert sorted(json.loads(Path(row[0]).read_text())["body"]["output"]["replayed"] for row in receipts) == [False, True]


@pytest.mark.parametrize("completed", [False, True])
def test_current_actor_required_on_native_plan_and_output_carriers(runtime, completed):
    rt = runtime
    plan = gated_plan(rt)
    if completed:
        assert approve(rt, plan)["status"] == "done"
    urls = [f"/api/plans/{plan['id']}", f"/api/tasks/{rt.task}/plans"]
    if completed:
        urls.append(f"/api/step-outputs/{plan['steps'][0]['id']}")
    for url in urls:
        assert rt.client.get(url).status_code == 200
        assert rt.other.get(url).status_code == 403
    with connect(rt.app.state.settings.db_path) as conn:
        conn.execute("UPDATE production_principals SET status='revoked' WHERE local_principal_id=?", (rt.actor,))
    for url in urls:
        assert rt.client.get(url).status_code == 403


def test_recovery_rechecks_current_actor_without_invoking_tool(runtime, monkeypatch):
    from tests.test_native_producer_recovery import _lose_return

    rt = runtime
    plan = gated_plan(rt)
    observed = _lose_return(rt.app, monkeypatch, "feature.build_detail_features")
    failed = approve(rt, plan)
    target = next(t for t in failed["reconciliation"]["targets"] if t["kind"] == "tool")
    with connect(rt.app.state.settings.db_path) as conn:
        conn.execute("UPDATE production_principals SET status='revoked' WHERE local_principal_id=?", (rt.actor,))
    monkeypatch.setattr(rt.app.state.tool_runner, "invoke", lambda *a, **k: pytest.fail("reconciliation executed a tool"))
    response = rt.client.post(f"/api/plans/{plan['id']}/reconcile", json={"target_id": target["id"]})
    assert response.status_code == 403, response.text
    assert observed["calls"] == 1


def test_native_receipt_failure_rolls_back_table_evidence_and_dataset(runtime):
    rt = runtime
    plan = gated_plan(rt)
    sentinel = rt.app.state.settings.workspace / "native_tool_receipts"
    sentinel.write_text("synthetic disk fault")
    failed = approve(rt, plan)
    assert failed["status"] == "failed", failed
    assert sentinel.read_text() == "synthetic disk fault"
    with connect(rt.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM task_artifacts WHERE task_id=?", (rt.task,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM datasets WHERE task_id=?", (rt.task,)).fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM audit WHERE kind='feature.factory.completed'").fetchone()[0] == 0
    assert not list((rt.app.state.settings.datasets_dir / rt.task / "feature_factory").rglob("*.parquet"))
    assert not list((rt.app.state.settings.tasks_dir / rt.task / "feature_factory").rglob("*.json"))
    assert rt.service.read(rt.task, rt.inputs, rt.actor)["status"] == "failed"


@pytest.mark.parametrize("tamper", [None, "table", "evidence", "receipt"])
def test_lost_return_recovers_only_authenticated_original_output_without_writes_or_rerun(runtime, monkeypatch, tamper):
    from tests.test_native_producer_recovery import _lose_return

    rt = runtime
    plan = gated_plan(rt)
    observed = _lose_return(rt.app, monkeypatch, "feature.build_detail_features")
    failed = approve(rt, plan)
    assert failed["status"] == "failed", failed
    target = next(t for t in failed["reconciliation"]["targets"] if t["kind"] == "tool")
    assert target["supported"] is True and observed["calls"] == 1
    original_client = rt.client
    rt.app = create_app(rt.app.state.settings)
    rt.client = TestClient(rt.app)
    rt.client.cookies.update(original_client.cookies)
    if tamper:
        kind = {"table": "detail_feature_table", "evidence": "detail_feature_evidence", "receipt": "native_tool_producer_receipt"}[tamper]
        with connect(rt.app.state.settings.db_path) as conn:
            path = conn.execute("SELECT path FROM task_artifacts WHERE task_id=? AND kind=?", (rt.task, kind)).fetchone()[0]
        Path(path).write_bytes(b"tampered")
    else:
        reconciler = rt.app.state.plan_executor.reconciler
        frozen_target = reconciler._targets(rt.app.state.plan_repo.load_plan(plan["id"]))[0]
        with connect(rt.app.state.settings.db_path) as conn:
            conn.execute("PRAGMA query_only=ON")
            statements = []
            conn.set_trace_callback(statements.append)
            with reconciler.verifiers.reader(rt.actor):
                _, proof = reconciler.verifiers.verify(frozen_target, conn)
            assert proof.outcome == "applied"
            assert conn.execute("PRAGMA query_only").fetchone()[0] == 1
            assert not any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "REPLACE")) for s in statements)
    monkeypatch.setattr(rt.app.state.tool_runner, "invoke", lambda *a, **k: pytest.fail("reconciliation executed a tool"))
    response = rt.client.post(f"/api/plans/{plan['id']}/reconcile", json={"target_id": target["id"]})
    if tamper == "receipt":
        assert response.status_code == 403, response.text
    else:
        assert response.status_code == 200, response.text
        assert response.json()["reconciliation_result"]["outcome"] == ("unknown" if tamper else "applied")
    assert observed["calls"] == 1
