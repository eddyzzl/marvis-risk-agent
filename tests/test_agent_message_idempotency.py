from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from marvis.api_schemas import AgentMessageRequest
from marvis.db_schema import connect, init_db
from marvis.domain import TaskCreate
from marvis.repositories.tasks import TaskRepository


@pytest.fixture
def task_repo(tmp_path):
    db_path = tmp_path / "marvis.sqlite"
    init_db(db_path)
    repo = TaskRepository(db_path)
    task = repo.create_task(TaskCreate("模型", "v1", "tester", str(tmp_path)))
    return repo, task.id


def _submit(repo, task_id, operation, *, client_id="submission-0001", content="继续"):
    from marvis.routers.agent_message_idempotency import run_message_submission

    return run_message_submission(
        repo, task_id,
        payload=AgentMessageRequest(content=content, client_message_id=client_id),
        operation=operation,
    )


def _record_turn(repo, task_id):
    repo.add_agent_message(task_id, role="user", stage="chat", content="继续")
    repo.add_agent_message(task_id, role="assistant", stage="chat", content="已处理")
    return {"task_id": task_id, "status": "ok", "messages": repo.list_agent_messages(task_id)}


def test_submission_id_validation_and_legacy_client():
    assert AgentMessageRequest(content="继续").client_message_id is None
    assert AgentMessageRequest(content="继续", client_message_id="abc-1234").client_message_id == "abc-1234"
    for invalid in ("short", "x" * 65, "contains spaces", "invalid_underscore", "中文编号000000"):
        with pytest.raises(ValidationError):
            AgentMessageRequest(content="继续", client_message_id=invalid)


def test_sequential_retry_returns_current_conversation_without_repeating_turn(task_repo):
    repo, task_id = task_repo
    calls = []

    def turn():
        calls.append(1)
        return _record_turn(repo, task_id)

    first = _submit(repo, task_id, turn)
    second = _submit(repo, task_id, turn)
    assert first == second
    assert calls == [1]
    assert [m["role"] for m in second["messages"]] == ["user", "assistant"]
    with connect(repo.db_path) as conn:
        assert conn.execute(
            "SELECT count(*) FROM agent_messages WHERE client_message_id = ?", ("submission-0001",),
        ).fetchone()[0] == 1
    repo.add_agent_message(task_id, role="assistant", stage="chat", content="后台步骤已完成")
    assert len(_submit(repo, task_id, turn)["messages"]) == 3
    assert calls == [1]


def test_concurrent_repositories_claim_before_the_first_message_is_written(task_repo):
    repo, task_id = task_repo
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def delayed_typed_action():
        calls.append("effect")
        entered.set()
        assert release.wait(3)
        return _record_turn(repo, task_id)

    other_repo = TaskRepository(repo.db_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_submit, repo, task_id, delayed_typed_action)
        assert entered.wait(3)
        second = pool.submit(_submit, other_repo, task_id, lambda: _record_turn(other_repo, task_id))
        time.sleep(0.1)
        # The first request does not hold a SQLite transaction while waiting.
        with connect(repo.db_path) as conn:
            conn.execute("UPDATE tasks SET validator = ? WHERE id = ?", ("still writable", task_id))
        release.set()
        assert first.result(timeout=3) == second.result(timeout=3)
    assert calls == ["effect"]
    assert len(repo.list_agent_messages(task_id)) == 2


def test_same_text_with_new_ids_and_legacy_requests_each_execute(task_repo):
    repo, task_id = task_repo
    for client_id in ("submission-0001", "submission-0002", None, None):
        _submit(repo, task_id, lambda: _record_turn(repo, task_id), client_id=client_id)
    assert sum(m["role"] == "user" for m in repo.list_agent_messages(task_id)) == 4


def test_same_client_message_id_is_independent_for_different_tasks(task_repo, tmp_path):
    repo, first_task_id = task_repo
    second_task = repo.create_task(TaskCreate("另一个模型", "v1", "tester", str(tmp_path)))
    for task_id in (first_task_id, second_task.id):
        _submit(repo, task_id, lambda: _record_turn(repo, task_id))
        assert len(repo.list_agent_messages(task_id)) == 2


def test_independent_processes_share_pending_and_completed_receipts(task_repo, tmp_path):
    repo, task_id = task_repo
    entered = tmp_path / "entered"
    release = tmp_path / "release"
    root = Path(__file__).resolve().parents[1]
    script = r'''
import json
from pathlib import Path
import sys
import time
from marvis.api_schemas import AgentMessageRequest
from marvis.repositories.tasks import TaskRepository
from marvis.routers import agent_message_idempotency

repo = TaskRepository(Path(sys.argv[1]))
task_id, mode, entered, release = sys.argv[2:]
agent_message_idempotency._DUPLICATE_WAIT_SECONDS = 0
def turn():
    assert mode == "first", "duplicate process must not dispatch the turn"
    Path(entered).touch()
    deadline = time.monotonic() + 15
    while not Path(release).exists():
        assert time.monotonic() < deadline, "test did not release the first process"
        time.sleep(0.02)
    repo.add_agent_message(task_id, role="user", stage="chat", content="继续")
    return {"task_id": task_id, "status": "ok", "messages": repo.list_agent_messages(task_id)}
print(json.dumps(agent_message_idempotency.run_message_submission(
    repo, task_id, payload=AgentMessageRequest(content="继续", client_message_id="submission-0001"),
    operation=turn,
)))
'''
    command = [sys.executable, "-c", script, str(repo.db_path), task_id]
    first = subprocess.Popen(
        [*command, "first", str(entered), str(release)], cwd=root,
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 10
        while not entered.exists() and first.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert entered.exists(), "first process did not claim the request"
        pending = subprocess.run(
            [*command, "retry", str(entered), str(release)], cwd=root,
            text=True, capture_output=True, timeout=10,
        )
        assert pending.returncode == 0, pending.stderr
        assert json.loads(pending.stdout)["client_message_pending"] is True
        release.touch()
        stdout, stderr = first.communicate(timeout=10)
        assert first.returncode == 0, stderr
        completed = subprocess.run(
            [*command, "retry", str(entered), str(release)], cwd=root,
            text=True, capture_output=True, timeout=10,
        )
        assert completed.returncode == 0, completed.stderr
        assert json.loads(completed.stdout) == json.loads(stdout)
        assert len(repo.list_agent_messages(task_id)) == 1
    finally:
        if first.poll() is None:
            first.kill()
            first.communicate()


def test_reusing_id_for_different_input_is_rejected_before_execution(task_repo):
    repo, task_id = task_repo
    _submit(repo, task_id, lambda: _record_turn(repo, task_id))
    with pytest.raises(HTTPException) as error:
        _submit(repo, task_id, lambda: pytest.fail("must not execute"), content="停止")
    assert error.value.status_code == 409
    assert len(repo.list_agent_messages(task_id)) == 2


def test_only_first_user_message_gets_submission_id_auto_messages_do_not(task_repo):
    repo, task_id = task_repo

    def turn():
        _record_turn(repo, task_id)
        repo.add_agent_message(task_id, role="user", stage="chat", content="确认", metadata={"source": "auto"})
        return {"task_id": task_id, "status": "ok", "messages": repo.list_agent_messages(task_id)}

    _submit(repo, task_id, turn)
    with connect(repo.db_path) as conn:
        rows = conn.execute("SELECT content, client_message_id FROM agent_messages WHERE role = 'user' ORDER BY created_at").fetchall()
    assert [tuple(row) for row in rows] == [("继续", "submission-0001"), ("确认", None)]


def test_failed_turn_is_not_reexecuted_on_transport_retry(task_repo):
    repo, task_id = task_repo
    calls = []

    def failed():
        calls.append(1)
        repo.add_agent_message(task_id, role="user", stage="chat", content="继续")
        raise RuntimeError("private internal details")

    with pytest.raises(RuntimeError):
        _submit(repo, task_id, failed)
    with pytest.raises(HTTPException) as error:
        _submit(repo, task_id, failed)
    assert error.value.status_code == 409
    assert "private internal details" not in str(error.value.detail)
    assert calls == [1]


def test_interrupted_process_claim_is_not_reexecuted(task_repo, monkeypatch):
    from marvis.routers import agent_message_idempotency

    repo, task_id = task_repo
    monkeypatch.setattr(agent_message_idempotency, "_DUPLICATE_WAIT_SECONDS", 0)
    with pytest.raises(SystemExit):
        _submit(repo, task_id, lambda: (_ for _ in ()).throw(SystemExit()))
    result = _submit(repo, task_id, lambda: pytest.fail("uncertain effects must not repeat"))
    assert result["client_message_pending"] is True
    assert result["status"] == "message_processing"


@pytest.mark.parametrize("task_type", ["validation", "modeling"])
def test_http_message_entry_deduplicates_legacy_and_driver_tasks(tmp_path, task_type):
    from marvis.app import create_app

    app = create_app(tmp_path)
    repo = TaskRepository(app.state.settings.db_path)
    task = repo.create_task(TaskCreate("模型", "v1", "tester", str(tmp_path), task_type=task_type, run_mode="agent"))
    with TestClient(app) as client:
        body = {"content": "停止当前动作", "client_message_id": "submission-0001"}
        first = client.post(f"/api/tasks/{task.id}/agent/messages", json=body)
        second = client.post(f"/api/tasks/{task.id}/agent/messages", json=body)
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert sum(m["role"] == "user" for m in repo.list_agent_messages(task.id)) == 1


def test_existing_message_uniqueness_conflict_is_returned_without_500(task_repo):
    repo, task_id = task_repo
    first = repo.add_agent_message(task_id, role="user", stage="chat", content="继续", client_message_id="submission-0001")
    second = repo.add_agent_message(task_id, role="user", stage="chat", content="继续", client_message_id="submission-0001")
    assert first == second
    assert len(repo.list_agent_messages(task_id)) == 1


def test_v46_database_migrates_without_changing_existing_messages(tmp_path):
    from marvis import db_schema

    db_path = tmp_path / "old.sqlite"
    with sqlite3.connect(db_path) as conn:
        for version, migration in db_schema._MIGRATIONS:
            if version > 46:
                break
            migration(conn)
        conn.execute("PRAGMA user_version = 46")
    repo = TaskRepository(db_path)
    task = repo.create_task(TaskCreate("模型", "v1", "tester", str(tmp_path)))
    with connect(db_path) as conn:
        conn.execute("INSERT INTO agent_messages (id, task_id, role, stage, content, created_at) VALUES ('old', ?, 'user', 'chat', '旧消息', '2026-11-11')", (task.id,))
    init_db(db_path)
    init_db(db_path)
    assert repo.list_agent_messages(task.id)[0]["content"] == "旧消息"
    repo.add_agent_message(task.id, role="user", stage="chat", content="新消息", client_message_id="submission-0001")
    with connect(db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db_schema.SCHEMA_VERSION
        assert conn.execute("SELECT client_message_id FROM agent_messages WHERE id='old'").fetchone()[0] is None


def test_frontend_submission_identity_survives_retry_but_not_success():
    root = Path(__file__).resolve().parents[1]
    script = r'''
import assert from "node:assert/strict";
import { sendAgentMessage } from "./marvis/static/js/agent-message-submission.js";
const calls = [];
let rejectFirst = true;
const api = async (url, options) => {
  calls.push({url, body: JSON.parse(options.body)});
  if (rejectFirst) { rejectFirst = false; throw new TypeError("Failed to fetch"); }
  return { status: "ok", messages: [] };
};
await assert.rejects(sendAgentMessage(api, "task-1", {content: "继续"}));
await sendAgentMessage(api, "task-1", {content: "继续"});
await sendAgentMessage(api, "task-1", {content: "继续"});
assert.match(calls[0].body.client_message_id, /^[A-Za-z0-9-]{8,64}$/);
assert.equal(calls[0].body.client_message_id, calls[1].body.client_message_id);
assert.notEqual(calls[1].body.client_message_id, calls[2].body.client_message_id);
assert.equal(calls[0].url, "/api/tasks/task-1/agent/messages");
let release;
let dispatched = 0;
const pendingApi = () => { dispatched++; return new Promise(resolve => { release = resolve; }); };
const one = sendAgentMessage(pendingApi, "task-2", {content: "继续"});
const two = sendAgentMessage(pendingApi, "task-2", {content: "继续"});
release({status: "ok", messages: []});
await Promise.all([one, two]);
assert.equal(dispatched, 1);
const pendingIds = [];
let stillProcessing = true;
const pendingReceiptApi = async (_url, options) => {
  pendingIds.push(JSON.parse(options.body).client_message_id);
  return stillProcessing ? {client_message_pending: true, message: "请稍后查看"} : {status: "ok"};
};
await assert.rejects(sendAgentMessage(pendingReceiptApi, "task-3", {content: "继续"}), {name: "AgentMessagePending"});
stillProcessing = false;
await sendAgentMessage(pendingReceiptApi, "task-3", {content: "继续"});
assert.equal(pendingIds[0], pendingIds[1]);
// Identical words long after a lost response are a new action, not a retry.
const realNow = Date.now;
let clock = realNow();
Date.now = () => clock;
const lateIds = [];
let failOnce = true;
const lateApi = async (_url, options) => {
  lateIds.push(JSON.parse(options.body).client_message_id);
  if (failOnce) { failOnce = false; throw new TypeError("Failed to fetch"); }
  return {status: "ok"};
};
await assert.rejects(sendAgentMessage(lateApi, "task-4", {content: "确认"}));
clock += 121000;
await sendAgentMessage(lateApi, "task-4", {content: "确认"});
assert.notEqual(lateIds[0], lateIds[1]);
// A receipt the server still reports as processing keeps its id however long.
const slowIds = [];
let slow = true;
const slowApi = async (_url, options) => {
  slowIds.push(JSON.parse(options.body).client_message_id);
  return slow ? {client_message_pending: true} : {status: "ok"};
};
await assert.rejects(sendAgentMessage(slowApi, "task-5", {content: "确认"}), {name: "AgentMessagePending"});
clock += 600000;
slow = false;
await sendAgentMessage(slowApi, "task-5", {content: "确认"});
assert.equal(slowIds[0], slowIds[1]);
// ...but not forever: long after the turn could still be running, the same
// words at a later gate are a new action, not a replay of the old receipt.
const lateSlowIds = [];
const lateSlowApi = async (_url, options) => {
  lateSlowIds.push(JSON.parse(options.body).client_message_id);
  return lateSlowIds.length === 1 ? {client_message_pending: true} : {status: "ok"};
};
await assert.rejects(sendAgentMessage(lateSlowApi, "task-6", {content: "确认"}), {name: "AgentMessagePending"});
clock += 17 * 60 * 1000;
await sendAgentMessage(lateSlowApi, "task-6", {content: "确认"});
assert.notEqual(lateSlowIds[0], lateSlowIds[1]);
Date.now = realNow;
'''
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=root, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
