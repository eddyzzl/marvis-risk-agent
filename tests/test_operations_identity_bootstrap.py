"""First-use monitoring identity grants only one maker, with an audit trail."""

from concurrent.futures import ThreadPoolExecutor
import json

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.db_schema import connect


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path)


def _bootstrap(app, client, **payload):
    return client.post(
        "/api/production-governance/principals/bootstrap",
        json=payload,
        headers={"X-Marvis-Governance-Admin": app.state.plugin_admin_token},
    )


def test_first_use_maker_is_audited_and_retry_keeps_identity(app):
    client = TestClient(app)
    session = client.get("/api/production-governance/session")
    assert session.status_code == 200
    assert session.json() == {"principal": None, "can_auto_bind": True}
    missing_admin = client.post("/api/production-governance/principals/bootstrap", json={})
    assert missing_admin.status_code == 403
    first = _bootstrap(app, client, display_name="  最近负责人  ")
    assert first.status_code == 200
    assert first.json()["role"] == "maker"
    assert first.json()["display_name"] == "最近负责人"
    assert _bootstrap(app, client, display_name="其他名字").json() == first.json()
    assert client.get("/api/production-governance/session").json() == {
        "principal": first.json(), "can_auto_bind": False
    }
    with connect(app.state.settings.db_path) as conn:
        events = conn.execute(
            "SELECT actor_role,payload_json FROM production_governance_events WHERE event_type='principal.claimed'"
        ).fetchall()
    assert len(events) == 1
    assert events[0]["actor_role"] == "workspace_bootstrap"
    assert json.loads(events[0]["payload_json"]) == {
        "display_name": "最近负责人", "role": "maker", "source": "first_use_auto"
    }


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"role": "checker"}, {"local_principal_id": "forged"}])
def test_auto_binding_cannot_request_roles_or_another_identity(app, extra):
    client = TestClient(app)
    assert _bootstrap(app, client, **extra).status_code == 422
    assert client.get("/api/production-governance/session").json()["can_auto_bind"] is True


def test_two_first_visits_create_only_one_maker_and_revocation_does_not_reset(app):
    clients = [TestClient(app), TestClient(app)]
    for client in clients:
        assert client.get("/api/production-governance/session").json()["can_auto_bind"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda client: _bootstrap(app, client), clients))
    assert sorted(result.status_code for result in results) == [200, 409]
    bound = next(result.json() for result in results if result.status_code == 200)
    assert bound["role"] == "maker"
    assert bound["display_name"] == "本机用户"
    loser = clients[next(i for i, result in enumerate(results) if result.status_code == 409)]
    assert loser.get("/api/production-governance/session").json() == {
        "principal": None, "can_auto_bind": False
    }
    with connect(app.state.settings.db_path) as conn:
        conn.execute("UPDATE production_principals SET status='revoked'")
    assert _bootstrap(app, loser).status_code == 409
    assert loser.get("/api/production-governance/session").json()["can_auto_bind"] is False


def test_existing_manual_identity_requires_manual_binding_for_new_session(app):
    existing = TestClient(app)
    response = existing.post(
        "/api/production-governance/principals/claim",
        json={"display_name": "复核人员", "role": "checker"},
        headers={"X-Marvis-Governance-Admin": app.state.plugin_admin_token},
    )
    assert response.status_code == 201
    current = response.json()
    assert _bootstrap(app, existing).json() == current
    another = TestClient(app)
    assert _bootstrap(app, another).status_code == 409
    assert another.get("/api/production-governance/session").json()["principal"] is None


def test_institutional_mode_cannot_auto_bind_even_if_no_production_identity(app):
    # Exercise the repository boundary directly; institution HTTP middleware
    # separately requires a signed identity before reaching these endpoints.
    client = TestClient(app)
    client.get("/api/production-governance/session")
    with connect(app.state.settings.db_path) as conn:
        principal = conn.execute("SELECT id FROM local_principals LIMIT 1").fetchone()["id"]
        conn.execute("UPDATE institution_settings SET mode='institutional'")
    from marvis.production_governance.errors import GovernanceForbidden
    from marvis.production_governance.repository import ProductionGovernanceRepository

    repo = ProductionGovernanceRepository(app.state.settings.db_path)
    assert repo.session_status(principal)["can_auto_bind"] is False
    with pytest.raises(GovernanceForbidden, match="automatic_identity_requires_local_workspace"):
        repo.bootstrap_principal(local_principal_id=principal, display_name="本机用户")
    assert repo.session_status(principal)["principal"] is None
