"""Pulse invalidation follows HTTP projections, including derived fields."""

import time

import pytest

from marvis.db_schema import connect
from marvis.repositories.validation_contracts import ValidationContractRepository
from tests.test_institution_identity import _login, _task, institution  # noqa: F401
from tests.test_task_pulse import _mutate, _pulse, pulse_app  # noqa: F401
from tests.test_validation_batch_completion import _delivered_batch


def test_plan_recovered_gate_invalidates_messages_without_transcript_write(pulse_app):  # noqa: F811
    app, client, _, task_id = pulse_app
    _mutate(pulse_app, "INSERT INTO plans(id,task_id,goal,source,autonomy_level,status,created_at,updated_at) VALUES('plan',?,'Synthetic','template',0,'running','now','now')", (task_id,))
    _mutate(pulse_app, "INSERT INTO plan_steps(id,plan_id,idx,title,tool_plugin,tool_name,inputs_json,depends_on_json,post_checks_json,needs_confirmation,status) VALUES('gate','plan',0,'Synthetic gate','data_ops','profile','{}','[]','[]',1,'running')")
    initial = _pulse(pulse_app)
    before = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    with connect(app.state.settings.db_path) as conn:
        conn.execute("UPDATE plans SET status='awaiting_confirm' WHERE id='plan'")
        conn.execute("UPDATE plan_steps SET status='awaiting_confirm' WHERE id='gate'")
    after = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    assert not before and after[-1]["metadata"]["recovered_from_plan"]
    with connect(app.state.settings.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM agent_messages WHERE task_id=?", (task_id,)).fetchone()[0] == 0
    assert _pulse(pulse_app)["messages"] != initial["messages"]


def test_repair_undo_projection_invalidates_without_transcript_write(pulse_app):  # noqa: F811
    from marvis.agent import workflow_repair as repair
    from marvis.task_environment import save_task_environment, clear_task_environment

    app, client, repo, task_id = pulse_app
    repo.add_agent_message(task_id, role="assistant", stage="chat", content="Synthetic repair", metadata={
        "repair_report": {"schema_version": repair.WORKFLOW_REPAIR_SCHEMA, "repair_id": "r1",
                          "verified": True, "undo_command": "undo synthetic repair"},
    })
    settings = app.state.settings
    repair.save_repair_state(settings.tasks_dir, task_id, {
        "schema_version": repair.STATE_SCHEMA,
        "applied": [{"repair_id": "r1", "option_id": "use_task_environment"}],
    })
    save_task_environment(settings.tasks_dir, task_id, python_executable="/synthetic/python",
                          label="Synthetic", python_version="test", repair_id="r1")
    url = f"/api/tasks/{task_id}/agent/messages"
    assert client.get(url).json()["messages"][-1]["metadata"]["repair_report"]["undo_available"]
    before = _pulse(pulse_app)
    clear_task_environment(settings.tasks_dir, task_id)
    assert not client.get(url).json()["messages"][-1]["metadata"]["repair_report"]["undo_available"]
    assert _pulse(pulse_app)["messages"] != before["messages"]


@pytest.mark.parametrize("change", ["draft", "contract", "plan", "repair"])
def test_unselected_child_projection_writes_invalidate_batch(tmp_path, ready_contract, change):
    settings, tasks, batches, batch, client = _delivered_batch(tmp_path, legacy_generated=True)
    selected, other = batches.list_items(batch.parent_task_id)
    url = f"/api/tasks/{batch.parent_task_id}/pulse?child_task_id={selected.child_task_id}"
    before = client.get(url).json()["versions"]
    detail_url = f"/api/validation-batches/{batch.parent_task_id}"
    old_detail = client.get(detail_url).json()
    assert old_detail["batch"]["delivery_complete"]
    if change == "draft":
        tasks.add_agent_message(other.child_task_id, role="assistant", stage="word_conclusion_draft", content="Pending narrative")
    elif change == "contract":
        ValidationContractRepository(settings.db_path).replace_candidates(other.child_task_id, ready_contract)
    elif change == "plan":
        with connect(settings.db_path) as conn:
            conn.execute("INSERT INTO plans(id,task_id,goal,source,autonomy_level,status,created_at,updated_at) VALUES('next-plan',?,'Synthetic','template',0,'running','now','now')", (other.child_task_id,))
    else:
        tasks.add_agent_message(other.child_task_id, role="assistant", stage="chat", content="Repair complete", metadata={"repair_report": {"repair_id": "r1", "finding": "Synthetic issue", "action": "Synthetic repair", "verified": True}})
    new_detail = client.get(detail_url).json()
    assert new_detail != old_detail
    if change == "repair":
        assert new_detail["items"][1]["repair_count"] == 1
    else:
        assert not new_detail["batch"]["delivery_complete"]
    after = client.get(url).json()["versions"]
    assert after["batch"] != before["batch"]
    assert after["messages"] == before["messages"]


@pytest.mark.parametrize("filename", ["validation.xlsx", "validation_results.json", "validation_batch_summary.xlsx"])
def test_delivery_file_projection_changes_invalidate_batch_and_task_list(tmp_path, filename):
    settings, _, batches, batch, client = _delivered_batch(tmp_path, legacy_generated=True)
    selected, other = batches.list_items(batch.parent_task_id)
    url = f"/api/tasks/{batch.parent_task_id}/pulse?child_task_id={selected.child_task_id}"
    before = client.get(url).json()["versions"]
    parent_url = f"/api/tasks/{batch.parent_task_id}"
    assert client.get(parent_url).json()["delivery_complete"]
    owner = batch.parent_task_id if filename == "validation_batch_summary.xlsx" else other.child_task_id
    (settings.tasks_dir / owner / "outputs" / filename).unlink()
    assert not client.get(parent_url).json()["delivery_complete"]
    after = client.get(url).json()["versions"]
    for name in ("task", "task_list", "batch"):
        assert after[name] != before[name]


@pytest.mark.parametrize("change", ["grant", "revoke", "owner", "expiry"])
def test_other_task_permission_changes_invalidate_visible_task_list(institution, monkeypatch, change):  # noqa: F811
    import marvis.institution.policy as policy
    import marvis.task_pulse as pulse_module

    _, _, subjects, _ = institution
    alice, bob, admin = (_login(institution, name) for name in ("alice", "bob", "admin"))
    selected = _task(bob, "Selected work")
    other = _task(alice, "Shared work")
    grant = {"kind": "task", "resource_id": other, "subject_id": subjects["bob"]["id"], "actions": ["read"], "expected_revision": 0}
    expiry = time.time() + 30
    if change in {"revoke", "expiry"}:
        body = {**grant, **({"expires_at": expiry} if change == "expiry" else {})}
        assert alice.post("/api/institution/grants", json=body).status_code == 200
    url = f"/api/tasks/{selected}/pulse"
    before = bob.get(url).json()["versions"]
    before_ids = {item["id"] for item in bob.get("/api/tasks").json()}
    if change == "grant":
        assert alice.post("/api/institution/grants", json=grant).status_code == 200
    elif change == "revoke":
        assert alice.post("/api/institution/grants/revoke", json={key: value for key, value in {**grant, "expected_revision": 1}.items() if key != "actions"}).status_code == 200
    elif change == "owner":
        assert admin.post("/api/institution/owners", json={"kind": "task", "resource_id": other, "owner_id": subjects["bob"]["id"], "expected_revision": 1}).status_code == 200
    else:
        monkeypatch.setattr(policy.time, "time", lambda: expiry + 1)
        if hasattr(pulse_module, "time"):
            monkeypatch.setattr(pulse_module.time, "time", lambda: expiry + 1)
    after_ids = {item["id"] for item in bob.get("/api/tasks").json()}
    assert (before_ids ^ after_ids) == {other}
    after = bob.get(url).json()["versions"]
    assert after["task_list"] != before["task_list"]
    assert after["task"] == before["task"]
