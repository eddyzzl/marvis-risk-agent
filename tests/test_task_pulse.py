"""Real write/read carrier checks for incremental workbench invalidation."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from marvis import db_schema
from marvis.app import create_app
from marvis.db_schema import connect
from marvis.domain import TaskCreate
from marvis.repositories.tasks import TaskRepository
from marvis.task_pulse import task_pulse
from tests.test_institution_identity import _login, _task, institution  # noqa: F401
from tests.test_modeling_holdout import _seal, custody  # noqa: F401


@pytest.fixture
def pulse_app(tmp_path):
    app = create_app(tmp_path / "workspace")
    repo = TaskRepository(app.state.settings.db_path)
    task = repo.create_task(TaskCreate(model_version="", model_name="Synthetic pulse", validator="qa", source_dir=str(tmp_path)))
    return app, TestClient(app), repo, task.id


def _pulse(fixture, task_id=None, child=None):
    _, client, _, default_id = fixture
    response = client.get(f"/api/tasks/{task_id or default_id}/pulse", params={"child_task_id": child} if child else {})
    assert response.status_code == 200, response.text
    return response.json()["versions"]


def _mutate(fixture, sql, values=()):
    with connect(fixture[0].state.settings.db_path) as conn:
        conn.execute(sql, values)


def _batch(fixture, child_id=None):
    _, _, repo, default_id = fixture
    parent = repo.create_task(TaskCreate(model_version="", model_name="Batch", validator="qa", source_dir="", task_type="validation_batch"))
    _mutate(fixture, "INSERT INTO validation_batches(parent_task_id,status,item_count,created_at,updated_at) VALUES(?,'created',1,'now','now')", (parent.id,))
    _mutate(fixture, "INSERT INTO validation_batch_items(id,parent_task_id,ordinal,child_task_id,model_name,status,created_at,updated_at) VALUES('item',?,1,?,'Synthetic','queued','now','now')", (parent.id, child_id or default_id))
    return parent.id


def test_stable_empty_snapshot_and_missing_task(pulse_app):
    _, client, _, task_id = pulse_app
    response = client.get(f"/api/tasks/{task_id}/pulse")
    body = response.json()
    assert set(body) == {"task_id", "resource_task_id", "versions"}
    assert body["task_id"] == body["resource_task_id"] == task_id
    assert set(body["versions"]) == {"task", "model_task", "messages", "evidence", "report_fields", "contract", "plans", "batch", "task_list"}
    assert all(isinstance(value, str) and len(value) == 24 for value in body["versions"].values())
    assert body["versions"]["task"] == body["versions"]["model_task"]
    assert client.get(f"/api/tasks/{task_id}/pulse").json() == body
    assert client.get("/api/tasks/missing/pulse").status_code == 404


def test_messages_detect_append_same_length_stream_metadata_and_delete(pulse_app):
    _, client, repo, task_id = pulse_app
    before = _pulse(pulse_app)
    message_id = repo.add_agent_message(task_id, role="assistant", stage="agent", content="one", metadata={"streaming": True})["id"]
    appended = _pulse(pulse_app)
    assert appended["messages"] != before["messages"]
    _mutate(pulse_app, "UPDATE agent_messages SET content='two' WHERE id=?", (message_id,))
    streamed = _pulse(pulse_app)
    assert streamed["messages"] != appended["messages"]
    _mutate(pulse_app, "UPDATE agent_messages SET metadata_json=? WHERE id=?", (json.dumps({"streaming": False}), message_id))
    completed = _pulse(pulse_app)
    assert completed["messages"] != streamed["messages"]
    messages = client.get(f"/api/tasks/{task_id}/agent/messages").json()
    assert "two" in json.dumps(messages)
    _mutate(pulse_app, "DELETE FROM agent_messages WHERE id=?", (message_id,))
    assert _pulse(pulse_app)["messages"] != completed["messages"]
    assert before["task"] == completed["task"]
    assert before["plans"] == completed["plans"]


def test_task_jobs_heartbeat_and_report_values_have_separate_versions(pulse_app):
    _, _, repo, task_id = pulse_app
    initial = _pulse(pulse_app)
    repo.update_status_message(task_id, "Preparing synthetic input")
    changed = _pulse(pulse_app)
    assert changed["task"] != initial["task"]
    assert changed["messages"] == initial["messages"]
    job_id = repo.start_job(task_id, "scan")
    started = _pulse(pulse_app)
    assert started["task"] != changed["task"]
    _mutate(pulse_app, "UPDATE jobs SET heartbeat_at='later' WHERE id=?", (job_id,))
    assert _pulse(pulse_app) == started
    _mutate(pulse_app, "UPDATE jobs SET progress_message='Scanning' WHERE id=?", (job_id,))
    progressed = _pulse(pulse_app)
    assert progressed["task"] != started["task"]
    assert progressed["task_list"] != started["task_list"]
    _mutate(pulse_app, "UPDATE tasks SET report_values_json=?, report_values_revision=report_values_revision+1 WHERE id=?", ('{"summary":"new"}', task_id))
    assert _pulse(pulse_app)["report_fields"] != progressed["report_fields"]


def test_file_changes_use_stat_without_reading_payload_and_detect_same_size(pulse_app, monkeypatch):
    app, client, _, task_id = pulse_app
    settings = app.state.settings
    output = settings.tasks_dir / task_id / "outputs"
    output.mkdir(parents=True)
    path = output / "validation_results.json"
    before = _pulse(pulse_app)
    path.write_text('{"reproducibility":{"marker":1}}', encoding="utf-8")
    old_mtime = path.stat().st_mtime_ns
    added = _pulse(pulse_app)
    assert added["evidence"] != before["evidence"]
    assert added["report_fields"] != before["report_fields"]
    assert client.get(f"/api/tasks/{task_id}/evidence").json()["reproducibility"]["marker"] == 1
    path.write_text('{"reproducibility":{"marker":2}}', encoding="utf-8")
    os.utime(path, ns=(path.stat().st_atime_ns, old_mtime))
    real_open = Path.open

    def no_artifact_read(selected, *args, **kwargs):
        assert selected != path, "pulse must not read JSON evidence"
        return real_open(selected, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", no_artifact_read)
        rewritten = _pulse(pulse_app)
    assert rewritten["evidence"] != added["evidence"]
    assert rewritten["report_fields"] != added["report_fields"]
    assert rewritten == _pulse(pulse_app)
    assert client.get(f"/api/tasks/{task_id}/evidence").json()["reproducibility"]["marker"] == 2
    path.unlink()
    assert _pulse(pulse_app)["evidence"] != rewritten["evidence"]


def test_contract_and_plan_lifecycle_progress_and_outputs(pulse_app):
    _, _, _, task_id = pulse_app
    initial = _pulse(pulse_app)
    _mutate(pulse_app, "INSERT INTO validation_input_contracts(task_id,schema_version,status,candidate_json,material_hashes_json,sample_schema_json,pmml_manifest_json,metadata_resolution_json,created_at,updated_at) VALUES(?,'v1','pending_confirmation','{}','{}','{}','{}','{}','now','now')", (task_id,))
    contract = _pulse(pulse_app)
    assert contract["contract"] != initial["contract"]
    assert contract["task"] != initial["task"]
    _mutate(pulse_app, "INSERT INTO plans(id,task_id,goal,source,autonomy_level,status,created_at,updated_at) VALUES('plan',?,'Synthetic','user',0,'running','now','now')", (task_id,))
    plan = _pulse(pulse_app)
    assert plan["plans"] != contract["plans"]
    _mutate(pulse_app, "INSERT INTO plan_steps(id,plan_id,idx,title,tool_plugin,tool_name,inputs_json,depends_on_json,post_checks_json,needs_confirmation,status) VALUES('step','plan',0,'Synthetic','data_ops','profile','{}','[]','[]',0,'running')")
    step = _pulse(pulse_app)
    assert step["plans"] != plan["plans"]
    assert step["task_list"] != plan["task_list"]
    _mutate(pulse_app, "INSERT INTO plan_step_runs(id,plan_id,step_id,attempt,tool_ref,status,started_at) VALUES('run','plan','step',1,'data_ops.profile','running','now')")
    run = _pulse(pulse_app)
    assert run["plans"] != step["plans"]
    _mutate(pulse_app, "UPDATE plan_step_runs SET progress_json=?,progress_updated_at='later' WHERE id='run'", ('{"completed":1}',))
    progress = _pulse(pulse_app)
    assert progress["plans"] != run["plans"]
    assert progress["task_list"] == run["task_list"]
    _mutate(pulse_app, "INSERT INTO plan_step_outputs(step_id,output_json,created_at) VALUES('step','{}','now')")
    result = _pulse(pulse_app)
    assert result["plans"] != progress["plans"]
    _mutate(pulse_app, "INSERT INTO plan_step_output_versions(step_id,version,output_json,created_at) VALUES('step',1,'{}','now')")
    versioned = _pulse(pulse_app)
    assert versioned["plans"] != result["plans"]
    _mutate(pulse_app, "INSERT INTO plan_summaries(id,plan_id,summary_json,created_at) VALUES('summary','plan','{}','now')")
    summary = _pulse(pulse_app)
    assert summary["plans"] != versioned["plans"]
    _mutate(pulse_app, "INSERT INTO sub_agents(id,parent_task_id,parent_step_id,scope,context_budget,status,created_at) VALUES('sub',?,'step','synthetic',100,'running','now')", (task_id,))
    subagent = _pulse(pulse_app)
    assert subagent["plans"] != summary["plans"]
    _mutate(pulse_app, "DELETE FROM plans WHERE id='plan'")
    assert _pulse(pulse_app)["plans"] != subagent["plans"]


def test_report_delivery_and_environment_settings_invalidate_consumers(pulse_app):
    app, _, _, task_id = pulse_app
    settings = app.state.settings
    before = _pulse(pulse_app)
    report = settings.tasks_dir / task_id / "outputs" / "validation_report.docx"
    report.parent.mkdir(parents=True)
    report.write_bytes(b"synthetic availability marker")
    delivered = _pulse(pulse_app)
    assert delivered["task"] != before["task"]
    assert delivered["task_list"] != before["task_list"]
    environment = settings.workspace / "settings" / "execution_environment.json"
    environment.parent.mkdir(parents=True, exist_ok=True)
    environment.write_text('{"mode":"loopback_only"}', encoding="utf-8")
    configured = _pulse(pulse_app)
    assert configured["evidence"] != delivered["evidence"]
    assert configured["messages"] == delivered["messages"]


def test_batch_child_scope_and_unselected_child_changes(pulse_app):
    _, client, repo, child = pulse_app
    parent = _batch(pulse_app)
    unrelated = repo.create_task(TaskCreate(model_version="", model_name="Other", validator="qa", source_dir=""))
    second = repo.create_task(TaskCreate(model_version="", model_name="Second", validator="qa", source_dir=""))
    _mutate(pulse_app, "UPDATE validation_batches SET item_count=2 WHERE parent_task_id=?", (parent,))
    _mutate(pulse_app, "INSERT INTO validation_batch_items(id,parent_task_id,ordinal,child_task_id,model_name,status,created_at,updated_at) VALUES('item2',?,2,?,'Second','queued','now','now')", (parent, second.id))
    selected = _pulse(pulse_app, parent, child)
    body = client.get(f"/api/tasks/{parent}/pulse", params={"child_task_id": child}).json()
    assert body["task_id"] == parent and body["resource_task_id"] == child
    assert client.get(f"/api/tasks/{parent}/pulse", params={"child_task_id": unrelated.id}).status_code == 404
    repo.add_agent_message(child, role="assistant", stage="agent", content="child update")
    message = _pulse(pulse_app, parent, child)
    assert message["messages"] != selected["messages"]
    assert message["task"] == selected["task"]
    repo.update_status_message(child, "Child progressed")
    progressed = _pulse(pulse_app, parent, child)
    assert progressed["batch"] != message["batch"]
    assert progressed["model_task"] != message["model_task"]
    repo.update_status_message(second.id, "Unselected child progressed")
    unselected = _pulse(pulse_app, parent, child)
    assert unselected["batch"] != progressed["batch"]
    assert unselected["model_task"] == progressed["model_task"]
    assert unselected["messages"] == progressed["messages"]
    _mutate(pulse_app, "UPDATE validation_batch_items SET status='running' WHERE parent_task_id=?", (parent,))
    assert _pulse(pulse_app, parent, child)["batch"] != unselected["batch"]


def test_delete_cascade_does_not_resurrect_revision_rows(pulse_app):
    _, _, repo, task_id = pulse_app
    parent = _batch(pulse_app)
    repo.add_agent_message(task_id, role="assistant", stage="agent", content="Delete with task")
    repo.start_job(task_id, "scan")
    _mutate(pulse_app, "DELETE FROM tasks WHERE id=?", (task_id,))
    with connect(repo.db_path) as conn:
        assert conn.execute("SELECT 1 FROM task_pulse_revisions WHERE task_id=?", (task_id,)).fetchone() is None
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert _pulse(pulse_app, parent)


def test_pulse_reads_only_revision_rows_and_authorization_metadata(pulse_app, monkeypatch):
    import marvis.task_pulse as module
    app, _, repo, task_id = pulse_app
    repo.add_agent_message(task_id, role="assistant", stage="agent", content="Large" * 100000)
    statements = []
    reads = []

    @contextmanager
    def watched(path):
        with connect(path) as conn:
            conn.set_trace_callback(statements.append)

            def authorize(action, table, column, database, source):
                if action == sqlite3.SQLITE_READ:
                    reads.append((table, column))
                    if table == "agent_messages" or (table == "tasks" and column != "id"):
                        return sqlite3.SQLITE_DENY
                if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            conn.set_authorizer(authorize)
            yield conn

    monkeypatch.setattr(module, "connect", watched)
    first = task_pulse(app.state.settings, task_id)
    assert task_pulse(app.state.settings, task_id) == first
    assert ("task_pulse_revisions", "messages") in reads
    assert not any(sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE")) for sql in statements)


def test_upgrade_from_48_preserves_existing_payload_and_installs_tracking(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    with monkeypatch.context() as patch:
        patch.setattr(db_schema, "SCHEMA_VERSION", 48)
        patch.setattr(db_schema, "_MIGRATIONS", [(version, migration) for version, migration in db_schema._MIGRATIONS if version <= 48])
        db_schema.init_db(path)
    repo = TaskRepository(path)
    task = repo.create_task(TaskCreate(model_version="", model_name="Old task", validator="qa", source_dir=""))
    message_id = repo.add_agent_message(task.id, role="assistant", stage="agent", content="old")["id"]
    with connect(path) as conn:
        before = tuple(conn.execute("SELECT * FROM agent_messages WHERE id=?", (message_id,)).fetchone())
    db_schema.init_db(path)
    settings = SimpleNamespace(db_path=path, tasks_dir=tmp_path / "tasks", workspace=tmp_path)
    initial = task_pulse(settings, task.id)
    with connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 49
        assert tuple(conn.execute("SELECT * FROM agent_messages WHERE id=?", (message_id,)).fetchone()) == before
        conn.execute("UPDATE agent_messages SET content='new' WHERE id=?", (message_id,))
    changed = task_pulse(settings, task.id)
    assert changed["versions"]["messages"] != initial["versions"]["messages"]
    db_schema.init_db(path)
    assert task_pulse(settings, task.id) == changed


def test_institution_parent_and_child_require_current_read_grants(institution):  # noqa: F811
    app, _, subjects, _ = institution
    alice, bob = _login(institution, "alice"), _login(institution, "bob")
    task_id = _task(alice)
    assert alice.get(f"/api/tasks/{task_id}/pulse").status_code == 200
    assert bob.get(f"/api/tasks/{task_id}/pulse").status_code == 403
    grant = {"kind": "task", "resource_id": task_id, "subject_id": subjects["bob"]["id"], "actions": ["read"], "expected_revision": 0}
    assert alice.post("/api/institution/grants", json=grant).status_code == 200
    assert bob.get(f"/api/tasks/{task_id}/pulse").status_code == 200
    private_child = _task(alice, "Private child")
    with connect(app.state.settings.db_path) as conn:
        conn.execute("INSERT INTO validation_batches(parent_task_id,status,item_count,created_at,updated_at) VALUES(?,'created',1,'now','now')", (task_id,))
        conn.execute("INSERT INTO validation_batch_items(id,parent_task_id,ordinal,child_task_id,model_name,status,created_at,updated_at) VALUES('private-child',?,1,?,'Private','queued','now','now')", (task_id, private_child))
    assert bob.get(f"/api/tasks/{task_id}/pulse", params={"child_task_id": private_child}).status_code == 403
    assert alice.get(f"/api/tasks/{task_id}/pulse", params={"child_task_id": private_child}).status_code == 200
    revoked = {key: value for key, value in {**grant, "expected_revision": 1}.items() if key != "actions"}
    assert alice.post("/api/institution/grants/revoke", json=revoked).status_code == 200
    assert bob.get(f"/api/tasks/{task_id}/pulse").status_code == 403


def test_blind_oot_development_scope_cannot_be_bypassed_through_child(custody):  # noqa: F811
    app, clients, _, child = custody
    _seal(custody)
    assert clients["developer"].get(f"/api/tasks/{child}/pulse").status_code == 200
    for name in ("custodian", "evaluator", "other"):
        assert clients[name].get(f"/api/tasks/{child}/pulse").status_code == 403
    repo = TaskRepository(app.state.settings.db_path)
    parent = _batch((app, clients["custodian"], repo, child))
    assert clients["custodian"].get(f"/api/tasks/{parent}/pulse", params={"child_task_id": child}).status_code == 403
    assert clients["developer"].get(f"/api/tasks/{parent}/pulse", params={"child_task_id": child}).status_code == 200
