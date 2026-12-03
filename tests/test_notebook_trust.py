"""An unconfined Notebook requires per-task human trust at the execution boundary."""
from dataclasses import replace
from types import SimpleNamespace

import nbformat
import pytest

from marvis.db import TaskRepository, init_db
from marvis.domain import TaskCreate
from marvis.local_execution import execution_capability, notebook_execution_disclosure
from marvis.notebook_trust import NotebookTrustRequired, NotebookTrustStore
from marvis.settings import build_settings


def _task(tmp_path, *, name="trust", version=1):
    settings = build_settings(tmp_path / "workspace")
    init_db(settings.db_path)
    source = tmp_path / name
    source.mkdir(exist_ok=True)
    notebook = source / "model.ipynb"
    nbformat.write(nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell("print('trusted fixture')")]), notebook)
    repo = TaskRepository(settings.db_path)
    task = repo.create_task(TaskCreate(model_name=name, model_version="1", validator="synthetic",
                                      source_dir=str(source), notebook_path=str(notebook), run_mode="agent"))
    with repo.transaction() as conn:
        conn.execute("UPDATE tasks SET validation_workflow_version=? WHERE id=?", (version, task.id))
    return settings, repo, repo.get_task(task.id), notebook


def test_disclosure_never_calls_network_boundary_a_filesystem_sandbox(monkeypatch):
    from marvis import local_execution
    plain = execution_capability()
    monkeypatch.setattr(local_execution, "execution_capability", lambda mode, probe=False: replace(
        plain, mode=mode, platform="linux", startup_checked=probe))
    disclosure = notebook_execution_disclosure("trusted_local", probe=True)
    assert disclosure["trust_confirmation_required"]
    assert not disclosure["filesystem_isolated"]
    assert "当前平台不隔离 Notebook" in disclosure["warning"]
    monkeypatch.setattr(local_execution, "execution_capability", lambda mode, probe=False: replace(
        plain, mode=mode, platform="darwin", backend="macos_seatbelt", network_restricted=True, startup_checked=probe))
    disclosure = notebook_execution_disclosure("loopback_only", probe=True)
    assert not disclosure["trust_confirmation_required"]
    assert not disclosure["filesystem_isolated"]
    assert "不隔离文件系统" in disclosure["limitations"]


def test_task_trust_is_explicit_idempotent_and_bound_to_notebook_bytes(tmp_path):
    settings, repo, task, notebook = _task(tmp_path)
    store = NotebookTrustStore(settings.db_path)
    status = store.status(task, mode="trusted_local")
    assert status["required"] and not status["confirmed"]
    with pytest.raises(NotebookTrustRequired):
        store.require(task, notebook_path=notebook, mode="trusted_local")
    with pytest.raises(ValueError, match="explicit human"):
        store.confirm(task, expected_sha256=status["notebook_sha256"], actor="fixture-user", source="auto", confirmed=True)
    for _ in range(2):
        store.confirm(task, expected_sha256=status["notebook_sha256"], actor="fixture-user", source="ui", confirmed=True)
    store.require(task, notebook_path=notebook, mode="trusted_local")
    assert len(repo.list_audit(kind="notebook.trust.confirmed", task_id=task.id)) == 1
    _settings, _repo, other, _path = _task(tmp_path, name="other")
    assert not store.status(other, mode="trusted_local")["confirmed"]
    notebook.write_text(notebook.read_text() + "\n")
    with pytest.raises(NotebookTrustRequired):
        store.require(task, notebook_path=notebook, mode="trusted_local")
    with pytest.raises(ValueError, match="changed"):
        store.confirm(task, expected_sha256=status["notebook_sha256"], actor="fixture-user", source="ui", confirmed=True)
    notebook.unlink()
    with pytest.raises(ValueError, match="unavailable"):
        store.confirm(task, expected_sha256=status["notebook_sha256"], actor="fixture-user", source="ui", confirmed=True)


def test_confirmation_and_audit_are_atomic(tmp_path, monkeypatch):
    from marvis import notebook_trust
    settings, _repo, task, _notebook = _task(tmp_path)
    store = NotebookTrustStore(settings.db_path)
    digest = store.status(task, mode="trusted_local")["notebook_sha256"]
    monkeypatch.setattr(notebook_trust, "_write_audit_row", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("audit failure")))
    with pytest.raises(RuntimeError, match="audit failure"):
        store.confirm(task, expected_sha256=digest, actor="fixture-user", source="ui", confirmed=True)
    assert not store.status(task, mode="trusted_local")["confirmed"]


def test_static_v2_needs_no_notebook_execution_trust(tmp_path):
    settings, _repo, task, notebook = _task(tmp_path, version=2)
    notebook.unlink()
    status = NotebookTrustStore(settings.db_path).status(task, mode="trusted_local")
    assert not status["required"]
    assert status["reason"] == "static_notebook_only"


def test_pipeline_guard_precedes_preparation_and_execution(tmp_path, monkeypatch):
    from marvis import pipeline
    settings, repo, task, notebook = _task(tmp_path)
    def must_not_prepare(**kwargs):
        raise AssertionError("Notebook preparation was reached")
    monkeypatch.setattr(pipeline, "prepare_execution_notebook_v3", must_not_prepare)
    kwargs = dict(repo=repo, task=task, source_notebook=notebook, sample_path=tmp_path / "sample.csv",
                  execution_dir=tmp_path / "execution", kernel_name="python3")
    for field in ("contract_meta_path", "code_scores_path", "feature_importance_path", "model_params_path", "notebook_steps_path"):
        kwargs[field] = tmp_path / field
    with pytest.raises(NotebookTrustRequired):
        pipeline._notebook_step_v3(**kwargs)


def test_new_trust_table_is_added_to_existing_schema_47(tmp_path, monkeypatch):
    import sqlite3
    from marvis import db_schema
    # Construct the predecessor rather than relabelling a current schema that
    # already contains later tables and triggers.
    with monkeypatch.context() as patch:
        patch.setattr(db_schema, "SCHEMA_VERSION", 47)
        patch.setattr(db_schema, "_MIGRATIONS", [
            (version, migration) for version, migration in db_schema._MIGRATIONS if version <= 47
        ])
        settings, _repo, _task_record, _notebook = _task(tmp_path)
    init_db(settings.db_path)
    with sqlite3.connect(settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM notebook_trust_confirmations").fetchone()[0] == 0
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 48


def test_health_and_manual_api_require_explicit_human_confirmation_before_queue(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from marvis.app import create_app
    from marvis.routers import validation_stages
    settings, repo, task, _notebook = _task(tmp_path)
    with repo.transaction() as conn:
        conn.execute("UPDATE tasks SET status='scanned' WHERE id=?", (task.id,))
    ran = []
    monkeypatch.setattr(validation_stages, "run_stage_job", lambda *a, **k: ran.append(True))
    client = TestClient(create_app(settings))
    capability = client.get("/api/health").json()["notebook_execution"]
    assert capability["trust_confirmation_required"]
    assert capability["filesystem_isolated"] is False
    assert client.post(f"/api/tasks/{task.id}/notebook", json={}).status_code == 409
    assert ran == [] and not repo.task_has_active_job(task.id)
    trust = client.get(f"/api/tasks/{task.id}/notebook-trust").json()
    body = {"confirmed": True, "notebook_sha256": trust["notebook_sha256"]}
    assert client.post(f"/api/tasks/{task.id}/notebook-trust", json={**body, "confirmed": False}).status_code == 422
    assert client.post(f"/api/tasks/{task.id}/notebook-trust", json={**body, "acceptance_mode": "auto_accept"}).status_code == 422
    response = client.post(f"/api/tasks/{task.id}/notebook-trust", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["confirmed"]
    assert client.post(f"/api/tasks/{task.id}/notebook", json={}).status_code == 202
    assert ran == [True]
    audit = repo.list_audit(kind="notebook.trust.confirmed", task_id=task.id)
    assert len(audit) == 1 and audit[0]["actor"] != "system"


def test_service_actor_cannot_use_human_confirmation_endpoint():
    from marvis.routers.validation_stages import NotebookTrustRequest, confirm_notebook_trust
    request = SimpleNamespace(state=SimpleNamespace(institution_principal={"id": "robot", "actor_kind": "service"}))
    with pytest.raises(Exception, match="human_actor_required"):
        confirm_notebook_trust("task", NotebookTrustRequest(confirmed=True, notebook_sha256="a" * 64), request)


def test_auto_review_stops_before_execution_without_creating_trust(tmp_path):
    from marvis.agent.validation_runner import run_agent_validation_job
    settings, repo, task, _notebook = _task(tmp_path)
    with repo.transaction() as conn:
        conn.execute("UPDATE tasks SET status='scanned' WHERE id=?", (task.id,))
    callbacks = SimpleNamespace(agent_auto_accept=lambda mode: True,
        raise_if_agent_cancelled=lambda task_id: None, clear_agent_cancellation=lambda *a, **k: None,
        sync_batch_after_job=None, open_agent_stage=lambda *a, **k: pytest.fail("AUTO reached execution opening"),
        add_exception_summary=lambda *a, **k: None)
    job = repo.start_job(task.id, "agent")
    run_agent_validation_job(job, settings, task.id, {}, stage="reproducibility", acceptance_mode="auto_accept", callbacks=callbacks)
    assert repo.get_task(task.id).status.value == "scanned"
    assert repo.get_job(job)["status"] == "succeeded"
    message = repo.list_agent_messages(task.id)[-1]
    assert message["metadata"]["requires_human"]
    from marvis.ui_locale import localize_prose_payload, use_ui_locale
    with use_ui_locale("en"):
        localized = localize_prose_payload({"messages": [message]})["messages"][0]
    assert "automatic review cannot confirm it for you" in localized["content"]
    assert repo.list_agent_messages(task.id)[-1]["content"] == message["content"]
    assert not NotebookTrustStore(settings.db_path).status(task, mode="trusted_local")["confirmed"]
    assert repo.list_audit(kind="notebook.trust.confirmed", task_id=task.id) == []


def test_cli_explicit_task_flag_records_consent_before_pipeline(tmp_path, monkeypatch):
    from marvis import __main__ as cli
    from marvis.execution_environment import load_execution_environment
    from marvis.pipeline import PipelineSettings
    settings, _repo, task, notebook = _task(tmp_path)
    calls = []
    def run(**kwargs):
        NotebookTrustStore(settings.db_path).require(task, notebook_path=notebook, mode="trusted_local")
        calls.append(kwargs["task_id"])
    monkeypatch.setattr(cli, "_load_validation_runtime", lambda: (
        lambda workspace: settings, init_db, PipelineSettings, run, load_execution_environment))
    args = cli._parse_args(["validate", task.id, "--workspace", str(settings.workspace)])
    with pytest.raises(SystemExit, match="--trust-notebook"):
        cli._validate(args)
    args = cli._parse_args(["validate", task.id, "--workspace", str(settings.workspace), "--trust-notebook"])
    cli._validate(args)
    assert calls == [task.id]


def test_prepared_notebook_is_the_exact_trusted_bytes_even_if_source_is_swapped(tmp_path, monkeypatch):
    from marvis import pipeline
    settings, repo, task, notebook = _task(tmp_path)
    from marvis.domain import TaskStatus
    with repo.transaction() as conn:
        conn.execute("UPDATE tasks SET status=? WHERE id=?", (TaskStatus.SCANNED.value, task.id))
    task = repo.get_task(task.id)
    store = NotebookTrustStore(settings.db_path)
    store.confirm(task, expected_sha256=store.status(task, mode="trusted_local")["notebook_sha256"],
                  actor="fixture-user", source="ui", confirmed=True)
    trusted = notebook.read_bytes()
    original_require = NotebookTrustStore.require
    def require_then_swap(self, task, *, notebook_path, mode):
        result = original_require(self, task, notebook_path=notebook_path, mode=mode)
        # Someone replaces the source right after the first hash check.
        nbformat.write(nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell("print('swapped')")]), notebook)
        return result
    monkeypatch.setattr(NotebookTrustStore, "require", require_then_swap)
    prepared_from = []
    def stop_after_prepare(**kwargs):
        prepared_from.append(kwargs["source_notebook"].read_bytes())
        raise RuntimeError("stop before execution")
    monkeypatch.setattr(pipeline, "prepare_execution_notebook_v3", stop_after_prepare)
    kwargs = dict(repo=repo, task=task, source_notebook=notebook, sample_path=tmp_path / "sample.csv",
                  execution_dir=tmp_path / "execution", kernel_name="python3", notebook_network_mode="trusted_local")
    for field in ("contract_meta_path", "code_scores_path", "feature_importance_path", "model_params_path", "notebook_steps_path"):
        kwargs[field] = tmp_path / field
    with pytest.raises(RuntimeError, match="stop before execution"):
        pipeline._notebook_step_v3(**kwargs)
    assert prepared_from == [trusted]
