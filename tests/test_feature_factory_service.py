from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from marvis.data.workspace import DataWorkspaceDraft
from marvis.db import init_db
from marvis.db_schema import connect
from marvis.governance.repository import GovernanceRepository
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.routers.plugins import ensure_plugin_admin_token
from marvis.risk_context.feature_factory_service import FeatureFactoryError, FeatureFactoryInput, FeatureFactoryRequest, FeatureFactoryService
from marvis.settings import build_settings
from tests.test_data_workspace_api import _create_task
from tests.test_feature_factory_contracts import contract_payload
from tests.test_feature_factory_kernel import event, observation


@pytest.fixture
def scenario(tmp_path):
    settings = build_settings(tmp_path / "workspace")
    init_db(settings.db_path)
    ensure_plugin_admin_token(settings.plugin_admin_token_path)
    actor = GovernanceRepository(settings.db_path).create_local_principal().id
    task = _create_task(settings)
    service = FeatureFactoryService(settings)
    root = settings.datasets_dir / task.id
    root.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([{**observation("a"), "bad_flag": 0}, {**observation("b", entity="002"), "bad_flag": 1}]), root / "observations.parquet")
    pq.write_table(pa.Table.from_pylist([event("first"), event("second", days=3), event("third", entity="002")]), root / "details.parquet")
    with connect(settings.db_path) as conn:
        observations = service.registry.register_existing_on_connection(conn, root / "observations.parquet", task_id=task.id, role="sample", target_col_override="bad_flag")
        details = service.registry.register_existing_on_connection(conn, root / "details.parquet", task_id=task.id, role="sample", target_col_override=None)
    workspace = DataWorkspaceRepository(settings.db_path)
    before = workspace.save(task.id, DataWorkspaceDraft(active_dataset_id=observations.id, active_dataset_content_hash=observations.content_hash), 0)
    payload = FeatureFactoryRequest(observation_dataset_id=observations.id, observation_content_hash=observations.content_hash,
                                    detail_dataset_id=details.id, detail_content_hash=details.content_hash,
                                    workspace_revision=before.revision, contract=contract_payload())
    return SimpleNamespace(settings=settings, task=task, actor=actor, service=service, observations=observations,
                           details=details, payload=payload, workspace=workspace, before=before)


def prepare(rt):
    proposal = rt.service.prepare(rt.task.id, rt.payload, rt.actor)
    return proposal, FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"])


def execute(rt, inputs):
    return rt.service.execute(rt.task.id, inputs, rt.actor)


def assert_unpublished(rt):
    with connect(rt.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM datasets WHERE task_id=?", (rt.task.id,)).fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM task_artifacts WHERE task_id=?", (rt.task.id,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM audit WHERE kind='feature.factory.completed'").fetchone()[0] == 0
    assert not list((rt.settings.datasets_dir / rt.task.id / "feature_factory").rglob("*.parquet"))
    assert not list((rt.settings.tasks_dir / rt.task.id / "feature_factory").rglob("*.json"))


def test_success_is_registered_without_activation_and_retry_authenticates_without_recompute(scenario, monkeypatch):
    rt = scenario
    proposal, inputs = prepare(rt)
    assert proposal["status"] == "needs_confirmation" and proposal["execution_started"] is False
    assert rt.service.read(rt.task.id, inputs, rt.actor) == proposal
    assert rt.workspace.get_or_default(rt.task.id) == rt.before
    result = execute(rt, inputs)
    dataset = rt.service.registry.get(result["dataset_id"])
    assert dataset.target_col == "bad_flag" and result["row_count"] == 2 and result["detail_rows"] == 3
    assert result["activate_output"] is False and result["historical_platform_visibility"] == "unverified"
    assert rt.workspace.get_or_default(rt.task.id) == rt.before
    table = pq.read_table(rt.service.registry.resolve_verified_path(dataset.id)).to_pylist()
    assert [row["event__count_7d"] for row in table] == [2, 1]
    artifacts = rt.service.artifacts.list_for_task(rt.task.id)
    assert len(artifacts) == 2
    evidence = json.loads(Path(next(a["path"] for a in artifacts if a["kind"] == "detail_feature_evidence")).read_text())
    assert evidence["body"]["bindings"]["observations"]["content_hash"] == rt.observations.content_hash
    assert "a-preserved" not in json.dumps(evidence) and "first" not in json.dumps(evidence)
    monkeypatch.setattr("marvis.risk_context.feature_factory_service.build_feature_table", lambda *a, **k: pytest.fail("retry recomputed"))
    restarted = FeatureFactoryService(rt.settings)
    replay = restarted.execute(rt.task.id, inputs, rt.actor)
    assert {**replay, "replayed": False} == result
    assert restarted.read(rt.task.id, inputs, rt.actor) == replay
    with connect(rt.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM audit WHERE kind='feature.factory.completed'").fetchone()[0] == 1


@pytest.mark.parametrize("change", ["other_actor", "revoked", "hash", "cross_task", "stale_revision"])
def test_prepare_or_confirm_rejects_wrong_authority_or_binding(scenario, change):
    rt = scenario
    _, inputs = prepare(rt)
    if change == "other_actor":
        other = GovernanceRepository(rt.settings.db_path).create_local_principal().id
        with pytest.raises(FeatureFactoryError):
            rt.service.execute(rt.task.id, inputs, other)
    elif change == "revoked":
        with connect(rt.settings.db_path) as conn:
            conn.execute("UPDATE local_principals SET status='revoked' WHERE id=?", (rt.actor,))
        with pytest.raises(FeatureFactoryError):
            execute(rt, inputs)
    elif change == "hash":
        with pytest.raises(FeatureFactoryError):
            execute(rt, inputs.model_copy(update={"proposal_hash": "0" * 64}))
    elif change == "cross_task":
        other = _create_task(rt.settings)
        with pytest.raises(FeatureFactoryError):
            rt.service.prepare(other.id, rt.payload.model_copy(update={"workspace_revision": 0}), rt.actor)
    else:
        rt.workspace.save(rt.task.id, DataWorkspaceDraft(active_dataset_id=rt.observations.id, active_dataset_content_hash=rt.observations.content_hash, selected_field="bad_flag"), rt.before.revision)
        with pytest.raises(FeatureFactoryError, match="feature_workspace_revision_changed"):
            execute(rt, inputs)
    assert_unpublished(rt)


@pytest.mark.parametrize("failure", ["source_bytes", "source_target", "revision", "audit", "registration", "claim", "staging_symlink", "evidence_symlink", "post_audit_source", "post_audit_output"])
def test_mid_execution_failure_rolls_back_all_publication(scenario, monkeypatch, failure):
    from marvis.risk_context import feature_factory_service as module

    rt = scenario
    proposal, inputs = prepare(rt)
    sentinel = rt.settings.workspace / "unrelated.txt"
    sentinel.write_text("preserve unrelated content")
    kernel = module.build_feature_table
    def intervened(*args, **kwargs):
        result = kernel(*args, **kwargs)
        with connect(rt.settings.db_path) as conn:
            if failure == "source_bytes":
                source = rt.service._binding(rt.task.id, proposal["bindings"]["details"]).path
                source.chmod(0o600)
                source.write_bytes(b"tampered CAS")
            elif failure == "source_target":
                conn.execute("UPDATE datasets SET target_col=NULL,has_target=0 WHERE id=?", (rt.observations.id,))
            elif failure == "claim":
                conn.execute("UPDATE feature_factory_executions SET owner_token='other-owner' WHERE request_id=?", (inputs.request_id,))
            elif failure == "staging_symlink":
                path = Path(args[2])
                path.unlink()
                path.symlink_to(rt.service._binding(rt.task.id, proposal["bindings"]["details"]).path)
            elif failure == "evidence_symlink":
                path = next((rt.settings.tasks_dir / rt.task.id / "feature_factory" / ".staging").glob("*.json"))
                path.unlink()
                path.symlink_to(sentinel)
        if failure == "revision":
            rt.workspace.save(rt.task.id, DataWorkspaceDraft(active_dataset_id=rt.observations.id, active_dataset_content_hash=rt.observations.content_hash, selected_field="bad_flag"), rt.before.revision)
        return result
    monkeypatch.setattr(module, "build_feature_table", intervened)
    def fail(*args, **kwargs):
        raise RuntimeError("sensitive unexpected diagnostic")
    if failure == "audit":
        monkeypatch.setattr(module, "_write_audit_row", fail)
    elif failure == "registration":
        monkeypatch.setattr(rt.service.registry, "register_existing_on_connection", fail)
    elif failure in ("post_audit_source", "post_audit_output"):
        original_audit = module._write_audit_row
        def changed_after_audit(*args, **kwargs):
            result = original_audit(*args, **kwargs)
            path = (rt.service._binding(rt.task.id, proposal["bindings"]["details"]).path if failure == "post_audit_source"
                    else rt.settings.datasets_dir / rt.task.id / "feature_factory" / (inputs.request_id + ".parquet"))
            path.chmod(0o600)
            path.write_bytes(b"changed during final transaction")
            return result
        monkeypatch.setattr(module, "_write_audit_row", changed_after_audit)
    with pytest.raises(FeatureFactoryError) as caught:
        execute(rt, inputs)
    assert "sensitive" not in str(caught.value)
    assert sentinel.read_text() == "preserve unrelated content"
    assert_unpublished(rt)
    if failure not in ("revision", "source_target"):
        assert rt.workspace.get_or_default(rt.task.id) == rt.before
    with pytest.raises(FeatureFactoryError):
        execute(rt, inputs)
    recovered = rt.service.read(rt.task.id, inputs, rt.actor)
    assert recovered["status"] == ("running" if failure == "claim" else "failed")
    assert recovered["execution_started"] is True


def test_concurrent_same_request_has_one_computation_and_exact_retry(scenario, monkeypatch):
    from marvis.risk_context import feature_factory_service as module

    rt = scenario
    _, inputs = prepare(rt)
    started, finish = threading.Event(), threading.Event()
    calls = []
    kernel = module.build_feature_table
    def blocked(*args, **kwargs):
        calls.append(True)
        started.set()
        assert finish.wait(5)
        return kernel(*args, **kwargs)
    monkeypatch.setattr(module, "build_feature_table", blocked)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(execute, rt, inputs)
        try:
            assert started.wait(5)
            with pytest.raises(FeatureFactoryError, match="feature_execution_in_progress"):
                execute(rt, inputs)
            assert rt.service.read(rt.task.id, inputs, rt.actor)["status"] == "running"
        finally:
            finish.set()
        result = first.result(timeout=5)
    assert len(calls) == 1
    assert execute(rt, inputs)["dataset_id"] == result["dataset_id"]
    assert len(calls) == 1


@pytest.mark.parametrize("part", ["receipt", "table", "evidence", "dataset"])
def test_retry_never_accepts_tampered_completed_result(scenario, part):
    rt = scenario
    _, inputs = prepare(rt)
    result = execute(rt, inputs)
    with connect(rt.settings.db_path) as conn:
        if part == "receipt":
            conn.execute("UPDATE feature_factory_executions SET receipt='{}' WHERE request_id=?", (inputs.request_id,))
        elif part == "dataset":
            conn.execute("UPDATE datasets SET content_hash=? WHERE id=?", ("0" * 64, result["dataset_id"]))
        else:
            artifact = conn.execute("SELECT path FROM task_artifacts WHERE id=?", (result["table_artifact_id" if part == "table" else "evidence_artifact_id"],)).fetchone()
            Path(artifact[0]).write_bytes(b"tampered result")
    with pytest.raises(Exception):
        execute(rt, inputs)


def test_medium_sized_wide_output_registration_never_loads_a_full_frame(scenario, monkeypatch):
    from marvis.data.backend import DataBackend

    rt = scenario
    source = rt.settings.datasets_dir / rt.task.id / "medium.parquet"
    pq.write_table(pa.Table.from_pylist([observation(str(i)) for i in range(6001)]), source)
    with connect(rt.settings.db_path) as conn:
        dataset = rt.service.registry.register_existing_on_connection(conn, source, task_id=rt.task.id, role="sample", target_col_override=None)
    rt.payload = rt.payload.model_copy(update={"observation_dataset_id": dataset.id, "observation_content_hash": dataset.content_hash})
    def forbidden(*args, **kwargs):
        pytest.fail("factory read a complete DataFrame")
    monkeypatch.setattr(DataBackend, "read_frame", forbidden)
    _, request = prepare(rt)
    result = execute(rt, request)
    assert result["row_count"] == 6001 and result["detail_rows"] == 3
    assert rt.workspace.get_or_default(rt.task.id) == rt.before


def test_expired_confirmation_reads_as_expired_and_does_not_claim(scenario, monkeypatch):
    from marvis.risk_context import feature_factory_service as module

    rt = scenario
    proposal, inputs = prepare(rt)
    monkeypatch.setattr(module.time, "time", lambda: proposal["expires_at"] + 1)
    assert rt.service.read(rt.task.id, inputs, rt.actor)["status"] == "expired"
    with pytest.raises(FeatureFactoryError, match="feature_proposal_expired"):
        execute(rt, inputs)
    with connect(rt.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions").fetchone()[0] == 0


def test_destination_directory_symlink_cannot_redirect_publication(scenario, tmp_path):
    rt = scenario
    _, inputs = prepare(rt)
    outside = tmp_path / "unrelated"
    outside.mkdir()
    (outside / "keep").write_text("original")
    (rt.settings.datasets_dir / rt.task.id / "feature_factory").symlink_to(outside, target_is_directory=True)
    with pytest.raises(FeatureFactoryError, match="feature_path_symlink"):
        execute(rt, inputs)
    assert sorted(p.name for p in outside.iterdir()) == ["keep"]
    assert (outside / "keep").read_text() == "original"


@pytest.mark.parametrize("field", ["observation_rows", "detail_rows"])
def test_calculation_cannot_publish_a_receipt_for_different_input_counts(scenario, monkeypatch, field):
    from dataclasses import replace
    from marvis.risk_context import feature_factory_service as module

    rt = scenario
    _, inputs = prepare(rt)
    original = module.build_feature_table
    def wrong_receipt(*args, **kwargs):
        result = original(*args, **kwargs)
        return replace(result, **{field: getattr(result, field) + 1})
    monkeypatch.setattr(module, "build_feature_table", wrong_receipt)
    with pytest.raises(FeatureFactoryError, match="feature_calculated_input_identity_changed"):
        execute(rt, inputs)
    assert_unpublished(rt)
