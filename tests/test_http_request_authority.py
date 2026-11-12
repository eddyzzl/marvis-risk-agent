"""Browser authority is checked before local peer trust or application effects."""

import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(create_app(tmp_path_factory.mktemp("http-authority"))) as client:
        yield client


@pytest.mark.parametrize("host", ["evil.example", "localhost.evil.example", "127.0.0.1@evil.example", "localhost:bad", "localhost,evil.example"])
def test_untrusted_host_is_rejected_before_bootstrap(client, monkeypatch, host):
    monkeypatch.delenv("MARVIS_ALLOWED_HOSTS", raising=False)
    response = client.get("/", headers={"Host": host})
    assert response.status_code == 421
    assert "marvis_local_session=" not in response.headers.get("set-cookie", "")


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:8001", "http://localhost:8000@evil.example", "http://localhost:8000/path"])
def test_cross_site_form_is_rejected_without_local_token(client, monkeypatch, origin):
    monkeypatch.delenv("MARVIS_LOCAL_TOKEN", raising=False)
    response = client.post("/api/tasks", data={"task_name": "must not create"}, headers={"Host": "localhost:8000", "Origin": origin})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "origin_not_allowed"


@pytest.mark.parametrize(("host", "origin"), [("localhost:8000", "http://localhost:8000"), ("127.0.0.1", "http://127.0.0.1"), ("[::1]:8000", "http://[::1]:8000"), ("localhost:443", "https://localhost")])
def test_same_authority_reaches_route_validation(client, host, origin):
    response = client.post("/api/tasks", json={}, headers={"Host": host, "Origin": origin})
    assert response.status_code == 422


def test_cli_without_origin_and_explicit_host_allowlist(client, monkeypatch):
    monkeypatch.setenv("MARVIS_ALLOWED_HOSTS", "marvis.example:8443, second.example")
    assert client.get("/api/health", headers={"Host": "marvis.example:8443"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "marvis.example:8444"}).status_code == 421
    assert client.post("/api/tasks", json={}, headers={"Host": "localhost:8000"}).status_code == 422
    assert client.post("/api/tasks", json={}, headers={"Host": "localhost:8000", "Origin": "https://marvis.example:8443"}).status_code == 422
    assert client.get("/api/health", headers={"Host": "second.example:9000"}).status_code == 200


def test_ambiguous_headers_and_test_host_not_implicitly_trusted(client, monkeypatch):
    monkeypatch.delenv("MARVIS_ALLOWED_HOSTS", raising=False)
    assert client.get("/api/health").status_code == 421
    assert client.get("/api/health", headers=[("Host", "localhost"), ("Host", "evil.example")]).status_code == 421
    assert client.post("/api/tasks", json={}, headers=[("Host", "localhost"), ("Origin", "http://localhost"), ("Origin", "https://evil.example")]).status_code == 403
