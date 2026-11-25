"""Actual conversation, native tool, workspace and downloaded artifact checks."""

from io import BytesIO
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.db import DatasetRepository
from marvis.db_schema import connect
from marvis.repositories.data_workspace import DataWorkspaceRepository
from tests.test_dataset_transform_turn import _activate, _last_assistant, _post, _task


REQUEST = "将 channel 去除首尾空白；仅删除完全重复行，按 客户编号 检查并保留同键冲突"


def setup_cleanup(tmp_path, task_type="strategy"):
    client = TestClient(create_app(tmp_path / "workspace"))
    if task_type == "strategy":
        task_id = _task(client, tmp_path)
    else:
        source_dir = client.app.state.settings.workspace / "source"
        source_dir.mkdir()
        response = client.post("/api/tasks", json={"model_name": "数据清理", "validator": "qa",
            "source_dir": str(source_dir), "task_type": task_type, "run_mode": "manual"})
        assert response.status_code == 200, response.text
        task_id = response.json()["id"]
    settings = client.app.state.settings
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    source = tmp_path / "cleanup.parquet"
    pd.DataFrame({
        "customer_id": ["A", "A", "A", "B", "B", "C"],
        "channel": [" X ", " X ", "Y", "Z", "Z", None],
        "amount": [10., 10., 11., 20., 20., 30.],
        "bad": [0, 0, 1, 0, 0, 1],
        "mobile": ["13800000001"] * 3 + ["13800000002"] * 2 + ["13800000003"],
    }).to_parquet(source, index=False)
    dataset = registry.register_from_upload(task_id, source, role="strategy_sample")
    snapshot = _activate(client, task_id, dataset)
    return client, task_id, registry, dataset, snapshot


def _runs(client, task_id):
    with connect(client.app.state.settings.db_path) as conn:
        return conn.execute("SELECT * FROM data_transform_runs WHERE task_id=?", (task_id,)).fetchall()


@pytest.mark.parametrize("task_type", ["strategy", "data_join", "feature_analysis", "modeling"])
def test_cleanup_request_reviews_then_executes_real_tool_and_downloads_preserved_conflicts(tmp_path, task_type):
    client, task_id, registry, source, snapshot = setup_cleanup(tmp_path, task_type)
    source_path = registry.resolve_verified_path(source.id)
    original = source_path.read_bytes()
    response = _post(client, task_id, REQUEST)
    assert response.status_code == 202, response.text
    overview = _last_assistant(response)
    assert overview["metadata"]["kind"] == "plan_overview"
    assert "原数据保留" in overview["content"]
    assert not _runs(client, task_id)
    workspace = DataWorkspaceRepository(client.app.state.settings.db_path)
    assert workspace.get_or_default(task_id) == snapshot
    response = _post(client, task_id, "开始")
    assert response.status_code == 202, response.text
    done = _last_assistant(response)
    assert "数据加工完成" in done["content"]
    assert "仍有同键冲突" in done["content"]
    by_title = {table["title"]: table for table in done["metadata"]["tables"]}
    assert by_title["文本清理明细"]["rows"] == [[1, "channel", "去除首尾空白", 5, 2]]
    assert by_title["同键冲突"]["rows"] == [[2, "customer_id", 2, 1, 2, 0, "channel、amount、bad", "全部保留"]]
    result = workspace.get_or_default(task_id)
    assert result.revision == snapshot.revision + 1
    assert result.active_dataset_id != source.id
    download = client.get(f"/api/tasks/{task_id}/datasets/{result.active_dataset_id}/download")
    assert download.status_code == 200, download.text
    frame = pd.read_parquet(BytesIO(download.content))
    assert frame.customer_id.tolist() == ["A", "A", "B", "C"]
    assert frame.amount.tolist() == [10., 11., 20., 30.]
    assert frame.bad.tolist() == [0, 1, 0, 1]
    assert frame.channel.iloc[:3].tolist() == ["X", "Y", "Z"]
    assert pd.isna(frame.channel.iloc[3])
    assert source_path.read_bytes() == original
    records = _runs(client, task_id)
    assert len(records) == 1
    evidence = json.loads(records[0]["result_json"])
    assert evidence["transform"]["steps"][1]["impact"]["conflict_resolution"] == "preserved"
    client.get(f"/api/tasks/{task_id}/agent/messages")
    assert len(_runs(client, task_id)) == 1


@pytest.mark.parametrize("action", ["cancel", "source_change", "workspace_change"])
def test_cleanup_cancel_or_reviewed_source_drift_cannot_publish(tmp_path, action):
    client, task_id, registry, dataset, snapshot = setup_cleanup(tmp_path)
    response = _post(client, task_id, REQUEST)
    assert _last_assistant(response)["metadata"]["kind"] == "plan_overview"
    workspace = DataWorkspaceRepository(client.app.state.settings.db_path)
    if action == "source_change":
        registry.resolve_verified_path(dataset.id).write_bytes(b"changed source")
    elif action == "workspace_change":
        from marvis.data.workspace import DataWorkspaceDraft
        workspace.save(task_id, DataWorkspaceDraft(active_dataset_id=dataset.id,
                       active_dataset_content_hash=dataset.content_hash), expected_revision=snapshot.revision)
    response = _post(client, task_id, "取消" if action == "cancel" else "开始")
    assert response.status_code == 202, response.text
    assert not _runs(client, task_id)
    if action != "source_change":
        assert workspace.get_or_default(task_id).active_dataset_id == dataset.id


def test_cleanup_negative_request_never_creates_a_plan(tmp_path):
    client, task_id, _registry, _dataset, snapshot = setup_cleanup(tmp_path)
    response = _post(client, task_id, "不要" + REQUEST)
    assert response.status_code == 202
    assert _last_assistant(response)["metadata"]["kind"] == "clarification"
    with connect(client.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM plans WHERE task_id=?", (task_id,)).fetchone()[0] == 0
    assert DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id) == snapshot


def test_source_drift_during_review_publication_rolls_back_the_plan(tmp_path, monkeypatch):
    from marvis.agent.plan_driver import PlanDriver

    client, task_id, registry, dataset, snapshot = setup_cleanup(tmp_path)
    start = PlanDriver.start

    def drift_at_publication(self, **kwargs):
        persist = kwargs["_persist_start_turn"]

        def persist_after_drift(conn, turn):
            registry.resolve_verified_path(dataset.id).write_bytes(b"changed before publication")
            persist(conn, turn)

        kwargs["_persist_start_turn"] = persist_after_drift
        return start(self, **kwargs)

    monkeypatch.setattr(PlanDriver, "start", drift_at_publication)
    response = _post(client, task_id, REQUEST)
    assert response.status_code == 202, response.text
    with connect(client.app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM plans WHERE task_id=?", (task_id,)).fetchone()[0] == 0
    assert not _runs(client, task_id)
    assert DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id) == snapshot
