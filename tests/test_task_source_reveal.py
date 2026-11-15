"""Finder actions use persisted task paths and never cross the local desktop boundary."""

from pathlib import Path
import subprocess
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from marvis import desktop_actions
from marvis.app import create_app
from marvis.domain import TaskCreate
from marvis.repositories.tasks import TaskRepository


@pytest.fixture
def desktop_task(tmp_path, monkeypatch):
    app = create_app(tmp_path / "workspace")
    source = tmp_path / "materials $(literal)" / "模型材料"
    source.mkdir(parents=True)
    task = TaskRepository(app.state.settings.db_path).create_task(TaskCreate(
        model_name="fixture", model_version="", validator="pytest", source_dir=str(source),
    ))
    calls = []
    monkeypatch.setattr(desktop_actions, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(desktop_actions, "subprocess", SimpleNamespace(
        run=lambda *args, **kwargs: calls.append((args, kwargs)),
        DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError,
    ))
    return app, task, source, calls


def test_reveal_uses_only_persisted_path_without_a_shell(desktop_task):
    app, task, source, calls = desktop_task
    client = TestClient(app)
    assert client.get(f"/api/tasks/{task.id}").json()["source_dir_reveal_available"] is True
    assert client.get("/api/tasks").json()[0]["source_dir_reveal_available"] is True
    response = client.post(f"/api/tasks/{task.id}/source-directory/reveal", json={"path": "/ignored"})
    assert response.status_code == 200
    assert response.json() == {"status": "revealed"}
    assert calls == [((["/usr/bin/open", "-R", str(source.resolve())],), {
        "check": True, "timeout": 5,
        "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
    })]
    assert client.post("/api/tasks/missing/source-directory/reveal").status_code == 404
    assert len(calls) == 1


@pytest.mark.parametrize("forwarded", [False, True])
def test_remote_or_proxied_request_cannot_control_finder(desktop_task, monkeypatch, forwarded):
    app, task, _, calls = desktop_task
    monkeypatch.setenv("MARVIS_ALLOW_REMOTE_READ", "1")
    headers = {}
    if forwarded:
        monkeypatch.setenv("MARVIS_TRUSTED_PROXY_HOSTS", "127.0.0.1")
        monkeypatch.setenv("MARVIS_LOCAL_TOKEN", "synthetic-local-test-token")
        headers = {"x-forwarded-for": "203.0.113.7", "x-marvis-token": "synthetic-local-test-token"}
    client = TestClient(app, client=("127.0.0.1" if forwarded else "203.0.113.7", 4321))
    payload = client.get(f"/api/tasks/{task.id}", headers=headers)
    assert payload.status_code == 200, payload.text
    assert payload.json()["source_dir_reveal_available"] is False
    assert client.post(f"/api/tasks/{task.id}/source-directory/reveal", headers=headers).status_code == 403
    assert not calls


def test_unsupported_platform_discloses_no_finder_action(desktop_task, monkeypatch):
    app, task, _, calls = desktop_task
    monkeypatch.setattr(desktop_actions, "sys", SimpleNamespace(platform="linux"))
    client = TestClient(app)
    assert client.get(f"/api/tasks/{task.id}").json()["source_dir_reveal_available"] is False
    assert client.post(f"/api/tasks/{task.id}/source-directory/reveal").status_code == 403
    assert not calls


def test_missing_directory_returns_a_typed_reason_without_launch(desktop_task):
    app, task, source, calls = desktop_task
    source.rmdir()
    response = TestClient(app).post(f"/api/tasks/{task.id}/source-directory/reveal")
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "task_source_directory_unavailable"}}
    assert str(source) not in response.text
    assert not calls


def test_native_command_failure_is_safe_and_does_not_retry(desktop_task, monkeypatch):
    app, task, _, calls = desktop_task
    def fail(*args, **kwargs):
        calls.append(args)
        raise subprocess.TimeoutExpired("synthetic private path", 5)
    monkeypatch.setattr(desktop_actions.subprocess, "run", fail)
    response = TestClient(app).post(f"/api/tasks/{task.id}/source-directory/reveal")
    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "desktop_reveal_failed"}}
    assert len(calls) == 1


def test_empty_path_never_resolves_to_process_directory(monkeypatch):
    monkeypatch.setattr(desktop_actions, "sys", SimpleNamespace(platform="darwin"))
    with pytest.raises(desktop_actions.DirectoryRevealError, match="task_source_directory_unavailable"):
        desktop_actions.reveal_directory("")


def test_file_is_not_a_revealable_task_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop_actions, "sys", SimpleNamespace(platform="darwin"))
    source = Path(tmp_path / "file.csv")
    source.write_text("x\n1\n")
    with pytest.raises(desktop_actions.DirectoryRevealError, match="task_source_directory_unavailable"):
        desktop_actions.reveal_directory(source)
