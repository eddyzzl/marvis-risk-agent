# ruff: noqa: F811
import time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from marvis.db_schema import connect
from marvis.institution.policy import actor_context, grant_resource, revoke_grant
from marvis.institution.store import IdentityError
from marvis.modeling_holdout.contracts import HoldoutError
from marvis.risk_context.feature_factory_service import FeatureFactoryError, FeatureFactoryInput, FeatureFactoryRequest, FeatureFactoryService
from tests.test_feature_factory_contracts import contract_payload
from tests.test_feature_factory_kernel import observation, event
from tests.test_institution_identity import institution, _login, _task  # noqa: F401
from tests.test_modeling_holdout import custody, _seal  # noqa: F401


def inputs(settings, task, actor, *, split="train"):
    service = FeatureFactoryService(settings)
    root = settings.datasets_dir / task / "factory-fixture"
    root.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([{**observation(), "split": split}]), root / "obs.parquet")
    pq.write_table(pa.Table.from_pylist([event()]), root / "detail.parquet")
    with actor_context(settings.db_path, actor, task), connect(settings.db_path) as conn:
        obs = service.registry.register_existing_on_connection(conn, root / "obs.parquet", task_id=task, role="sample", target_col_override=None)
        detail = service.registry.register_existing_on_connection(conn, root / "detail.parquet", task_id=task, role="sample", target_col_override=None)
    request = FeatureFactoryRequest(observation_dataset_id=obs.id, observation_content_hash=obs.content_hash,
                                    detail_dataset_id=detail.id, detail_content_hash=detail.content_hash,
                                    workspace_revision=0, contract=contract_payload())
    return service, request


def test_institution_owner_succeeds_and_revoked_grantee_cannot_publish(institution):
    app, _, subjects, _ = institution
    alice = _login(institution, "alice")
    _login(institution, "bob")
    task = _task(alice)
    settings = app.state.settings
    owner, reader = subjects["alice"]["id"], subjects["bob"]["id"]
    service, request = inputs(settings, task, owner)
    with pytest.raises(IdentityError):
        service.prepare(task, request, reader)
    proposal = service.prepare(task, request, owner)
    result = service.execute(task, FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"]), owner)
    assert result["status"] == "completed"
    grant_resource(settings.db_path, owner, "task", task, reader, ["read", "write", "execute"], 0)
    proposal = service.prepare(task, request, reader)
    revoke_grant(settings.db_path, owner, "task", task, reader, 1)
    with pytest.raises(IdentityError):
        service.execute(task, FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"]), reader)
    with connect(settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM feature_factory_executions").fetchone()[0] == 1


@pytest.mark.parametrize("split", ["train", "oot"])
def test_blind_cohort_retains_developer_scope_and_rejects_oot_inputs(custody, split):
    app, _, actors, task = custody
    _seal(custody)
    if split == "oot":
        with pytest.raises(HoldoutError):
            inputs(app.state.settings, task, actors["developer"], split=split)
        return
    service, request = inputs(app.state.settings, task, actors["developer"], split=split)
    with pytest.raises(Exception):
        service.prepare(task, request, actors["evaluator"])
    proposal = service.prepare(task, request, actors["developer"])
    result = service.execute(task, FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"]), actors["developer"])
    assert result["status"] == "completed" and result["historical_platform_visibility"] == "unverified"


def test_new_blind_freeze_after_confirmation_blocks_publication(custody, monkeypatch):
    from marvis.risk_context import feature_factory_service as module

    app, _, actors, task = custody
    _seal(custody)
    service, request = inputs(app.state.settings, task, actors["developer"])
    proposal = service.prepare(task, request, actors["developer"])
    kernel = module.build_feature_table
    def freeze_after_computation(*args, **kwargs):
        result = kernel(*args, **kwargs)
        with connect(app.state.settings.db_path) as conn:
            cohort = conn.execute("SELECT id FROM blind_oot_cohorts WHERE task_id=?", (task,)).fetchone()[0]
            conn.execute("INSERT INTO blind_oot_freezes VALUES(?,?,?,?,?)", (cohort, "a"*64, "{}", actors["developer"], time.time()))
        return result
    monkeypatch.setattr(module, "build_feature_table", freeze_after_computation)
    with pytest.raises(FeatureFactoryError, match="feature_blind_development_frozen"):
        service.execute(task, FeatureFactoryInput(request_id=proposal["request_id"], proposal_hash=proposal["proposal_hash"]), actors["developer"])
    assert not list((app.state.settings.datasets_dir / task / "feature_factory").rglob("*.parquet"))
    with connect(app.state.settings.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM task_artifacts WHERE kind='detail_feature_table'").fetchone()[0] == 0
