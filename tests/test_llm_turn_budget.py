from types import SimpleNamespace
from urllib.error import URLError

import pytest

from marvis.agent.llm_turn_budget import TurnBudget, TurnBudgetExceeded
from marvis.agent.turn_handlers import dispatch as dispatch_lane
from marvis.agent.turn_handlers.contracts import DriverTurnRuntime
from marvis.llm_client import OpenAICompatibleLLMClient, llm_budget_scope
from marvis.llm_outbound import outbound_prompt
from marvis.llm_settings import load_llm_settings, resolve_llm_model, save_llm_settings


class Clock:
    now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeClient:
    def __init__(self, **profile):
        self.profile = profile
        self.calls = 0

    def complete(self, **kwargs):
        self.calls += 1
        return "ok"


class Repo:
    def __init__(self):
        self.messages = []

    def add_agent_message(self, task_id, **message):
        self.messages.append(message)
        return message

    def list_agent_messages(self, task_id):
        return list(self.messages)


def runtime(client, *, planner=None):
    return DriverTurnRuntime(
        settings=None, plan_repo=None, plan_executor=None,
        planner=planner, plan_validator=None, llm_client=client, tier="balanced",
    )


def native_client():
    return OpenAICompatibleLLMClient({
        "api_base_url": "https://example.invalid/v1", "api_key": "test-key",
        "model_name": "test", "timeout_seconds": 60,
        "total_timeout_seconds": 300, "transport_max_retries": 5,
    })


def test_budget_blocks_eleventh_call_without_fallback_and_next_turn_starts_fresh():
    client = FakeClient()
    budget = TurnBudget(max_calls=10, max_seconds=900)
    with llm_budget_scope(budget):
        wrapped = budget.wrap(client)
        for _ in range(10):
            assert wrapped.complete() == "ok"
        with pytest.raises(TurnBudgetExceeded) as raised:
            try:
                wrapped.complete()
            except Exception:
                pytest.fail("ordinary model fallbacks must not swallow budget exhaustion")
    assert raised.value.reason == "max_calls"
    assert client.calls == budget.calls_used == 10
    fresh = TurnBudget(max_calls=10, max_seconds=900)
    with llm_budget_scope(fresh):
        assert fresh.wrap(client).complete() == "ok"
    assert fresh.calls_used == 1


def test_native_and_new_factory_clients_share_budget_without_double_count(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            return iter([b'{"choices":[{"message":{"content":"ok"}}]}'])

    requests = []
    monkeypatch.setattr("marvis.llm_client.urlopen", lambda *args, **kwargs: requests.append(1) or Response())
    budget = TurnBudget(max_calls=2, max_seconds=900)
    kwargs = {"system_prompt": "s", "user_prompt": outbound_prompt({})}
    with llm_budget_scope(budget):
        assert budget.wrap(native_client()).complete(**kwargs) == "ok"
        assert native_client().complete(**kwargs) == "ok"
        with pytest.raises(TurnBudgetExceeded):
            native_client().complete(**kwargs)
    assert budget.calls_used == len(requests) == 2
    assert native_client().complete(**kwargs) == "ok", "scope must restore context"


def test_turn_deadline_clamps_network_timeout_and_prevents_retry(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    def timeout(request, timeout):
        attempts.append(timeout)
        clock.now += timeout
        raise TimeoutError

    monkeypatch.setattr("marvis.llm_client.urlopen", timeout)
    budget = TurnBudget(max_calls=10, max_seconds=7, clock=clock.monotonic)
    with llm_budget_scope(budget), pytest.raises(TurnBudgetExceeded) as raised:
        native_client().complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert raised.value.reason == "deadline"
    assert attempts == [7]
    assert budget.calls_used == 1


def test_retry_backoff_does_not_extend_turn_deadline(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    def fail_near_deadline(*args, **kwargs):
        attempts.append(1)
        clock.now += 4.8
        raise URLError("test transport failure")

    monkeypatch.setattr("marvis.llm_client.urlopen", fail_near_deadline)
    budget = TurnBudget(max_calls=10, max_seconds=5, clock=clock.monotonic)
    with llm_budget_scope(budget), pytest.raises(TurnBudgetExceeded):
        native_client().complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert clock.now == 1005
    assert attempts == [1]
    assert budget.calls_used == 1


def test_transport_retries_consume_one_logical_call(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            return iter([b'{"choices":[{"message":{"content":"ok"}}]}'])

    def send(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise URLError("test transport failure")
        return Response()

    monkeypatch.setattr("marvis.llm_client.urlopen", send)
    budget = TurnBudget(max_calls=1, max_seconds=5, clock=clock.monotonic)
    with llm_budget_scope(budget):
        assert native_client().complete(system_prompt="s", user_prompt=outbound_prompt({})) == "ok"
        with pytest.raises(TurnBudgetExceeded):
            native_client().complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert budget.calls_used == 1
    assert len(attempts) == 2


def test_dispatch_wraps_planner_factory_without_mutating_shared_runtime(monkeypatch):
    client = FakeClient(turn_max_calls=2)
    planner_client = FakeClient()
    def factory(*args, **kwargs):
        return planner_client
    planner = SimpleNamespace(_llm_factory=factory)
    original = runtime(client, planner=planner)
    repo = Repo()

    def execute(bound, repo, task, **kwargs):
        bound.llm_client.complete()
        bound.planner._llm_factory().complete()
        bound.planner._llm_factory().complete()
        pytest.fail("exhausted planner must not proceed")

    monkeypatch.setattr(dispatch_lane, "_dispatch_driver_turn", execute)
    for _ in range(2):
        result = dispatch_lane.dispatch_driver_turn(
            original, repo, SimpleNamespace(id="t"), user_text="continue", agent_client=client,
        )
        assert result["status"] == "clarification_required"
        assert result["code"] == "llm_turn_budget_exhausted"
    assert client.calls == planner_client.calls == 2
    assert len(repo.messages) == 2
    assert all(m["metadata"]["calls_used"] == 2 for m in repo.messages)
    assert original.llm_client is client
    assert original.planner is planner
    assert planner._llm_factory is factory


def test_auto_has_separate_call_allowance_but_keeps_turn_deadline(monkeypatch):
    client = FakeClient(turn_max_calls=1)
    repo = Repo()
    task = SimpleNamespace(id="t")
    seen = []
    monkeypatch.setattr(dispatch_lane.shared_lane, "_auto_gate_budget", lambda *args: 2)

    def auto(bound, repo, task, *, client):
        seen.append(bound.llm_budget)
        client.complete()
        repo.add_agent_message(task.id, role="assistant", stage="chat", content="已完成第一个节点", metadata={"kind": "result"})
        for _ in range(4):
            client.complete()

    def execute(bound, repo, task, *, agent_client, **kwargs):
        seen.append(bound.llm_budget)
        bound.llm_client.complete()
        dispatch_lane.agent_autodrive_turn(bound, repo, task, client=agent_client)
        pytest.fail("AUTO budget exhaustion must stop dispatch")

    monkeypatch.setattr(dispatch_lane, "_dispatch_driver_turn", execute)
    monkeypatch.setattr(dispatch_lane, "_agent_autodrive_turn", auto)
    result = dispatch_lane.dispatch_driver_turn(
        runtime(client), repo, task, user_text="continue", agent_client=client, auto_accept_enabled=True,
    )
    assert result["code"] == "llm_turn_budget_exhausted"
    assert client.calls == 5
    assert seen[0].calls_used == 1 and seen[1].calls_used == 4
    assert seen[0].deadline == seen[1].deadline
    assert repo.messages[0]["content"] == "已完成第一个节点"
    assert repo.messages[-1]["metadata"]["budget_scope"] == "auto"
    assert "此前已完成" in repo.messages[-1]["content"]


def test_budget_settings_survive_save_public_read_and_resolve(tmp_path):
    profile = {
        "model_id": "test", "enabled": True, "model_name": "test",
        "api_base_url": "https://example.invalid/v1", "api_key": "test-key",
        "turn_max_calls": 6, "turn_max_seconds": 1200, "total_timeout_seconds": 800,
    }
    save_llm_settings(tmp_path, {"models": [profile]})
    for model in [load_llm_settings(tmp_path)["models"][0], resolve_llm_model(tmp_path)]:
        assert model["turn_max_calls"] == 6
        assert model["turn_max_seconds"] == 1200
        assert model["total_timeout_seconds"] == 800
    # Existing settings forms do not send these advanced limits; editing a
    # display name must not silently replace an administrator's saved budget.
    for key in ("turn_max_calls", "turn_max_seconds", "total_timeout_seconds"):
        profile.pop(key)
    save_llm_settings(tmp_path, {"models": [profile]})
    resolved = resolve_llm_model(tmp_path)
    assert (resolved["turn_max_calls"], resolved["turn_max_seconds"], resolved["total_timeout_seconds"]) == (6, 1200, 800)


def test_recovery_responder_new_client_uses_the_active_turn_budget(monkeypatch):
    from marvis.agent import validation_app_service as service

    monkeypatch.setattr(service, "resolve_agent_model", lambda *args, **kwargs: native_client().profile)
    monkeypatch.setattr(
        service, "answer_workflow_recovery_message",
        lambda *, client, **kwargs: client.complete(system_prompt="s", user_prompt=outbound_prompt({})),
    )
    responder = service._driver_recovery_responder(
        None, SimpleNamespace(run_mode="agent"), model_id=None, effort=None,
    )
    budget = TurnBudget(max_calls=1, max_seconds=900)
    budget.begin_call()
    monkeypatch.setattr("marvis.llm_client.urlopen", lambda *args, **kwargs: pytest.fail("exhausted recovery must not send a request"))
    with llm_budget_scope(budget), pytest.raises(TurnBudgetExceeded):
        responder(task=SimpleNamespace(), user_message="retry", diagnostic={})
    assert budget.calls_used == 1


def test_trickling_stream_cannot_outlive_turn_deadline(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            while True:
                clock.now += 2
                yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n'

    monkeypatch.setattr("marvis.llm_client.urlopen", lambda *args, **kwargs: attempts.append(kwargs["timeout"]) or Stream())
    budget = TurnBudget(max_calls=10, max_seconds=5, clock=clock.monotonic)
    with llm_budget_scope(budget), pytest.raises(TurnBudgetExceeded) as raised:
        native_client().complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert raised.value.reason == "deadline"
    assert attempts == [5]
    assert clock.now == 1006


def test_driver_job_records_budget_stop_and_releases_lock(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from marvis.agent import validation_app_service as service
    from marvis.app import create_app
    from marvis.db import TaskRepository
    from marvis.job_cancellation import request_job_cancellation

    app_client = TestClient(create_app(tmp_path))
    source = tmp_path / "source"
    source.mkdir()
    response = app_client.post("/api/tasks", json={
        "model_name": "budget", "validator": "pytest", "source_dir": str(source),
        "task_type": "strategy", "run_mode": "agent", "target_col": "bad",
    })
    assert response.status_code == 200, response.text
    repo = TaskRepository(app_client.app.state.settings.db_path)
    task = repo.get_task(response.json()["id"])
    client = FakeClient(turn_max_calls=1)

    def execute(bound, repo, task, **kwargs):
        bound.llm_client.complete()
        bound.llm_client.complete()

    monkeypatch.setattr(service, "driver_llm_client", lambda *args: client)
    monkeypatch.setattr(dispatch_lane, "_dispatch_driver_turn", execute)
    request = SimpleNamespace(app=app_client.app, state=SimpleNamespace(local_principal=None))
    result = service.dispatch_driver_turn(request, repo, task, user_text="continue", agent_client=client)
    assert result["code"] == "llm_turn_budget_exhausted"
    job = repo.get_latest_job(task.id)
    assert job["status"] == "failed"
    assert job["error_name"] == "TurnBudgetExceeded"
    assert repo.get_active_job_kind(task.id) is None
    assert request_job_cancellation(job["id"]) is False
    assert client.complete() == "ok", "turn context must not leak after cleanup"
