"""The response grants script trust only to the shipped workbench template."""

from html.parser import HTMLParser
import json
import re

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app


class ScriptTags(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.scripts = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.scripts.append(dict(attrs))


@pytest.mark.parametrize("authenticated", [False, True])
def test_workbench_nonce_is_fresh_and_authentication_cache_boundaries_remain(tmp_path, monkeypatch, authenticated):
    monkeypatch.delenv("MARVIS_LOCAL_TOKEN", raising=False)
    if authenticated:
        monkeypatch.setenv("MARVIS_LOCAL_TOKEN", "synthetic-csp-test-token")
    client = TestClient(create_app(tmp_path))
    headers = {"X-Marvis-Token": "synthetic-csp-test-token"} if authenticated else {}
    nonces = []
    for _ in range(3):
        response = client.get("/", headers=headers)
        assert response.status_code == 200
        policy = response.headers["content-security-policy"]
        match = re.fullmatch(
            r"script-src 'self' 'nonce-([A-Za-z0-9_-]{32})'; object-src 'none'; base-uri 'self'", policy,
        )
        assert match is not None
        nonce = match.group(1)
        nonces.append(nonce)
        scripts = ScriptTags(response.text).scripts
        assert len(scripts) == 8
        assert all(script.get("nonce") == nonce for script in scripts)
        assert sum(not script.get("src") for script in scripts) == 6
        assert any(script.get("type") == "importmap" for script in scripts)
        assert "__MARVIS_CSP_NONCE__" not in response.text
        assert response.headers["cache-control"] == "no-store"
        if authenticated:
            assert "Authorization" in response.headers["vary"]
    assert len(set(nonces)) == 3
    asset = client.get("/static/app.js", headers=headers)
    assert asset.status_code == 200
    assert "content-security-policy" not in asset.headers
    assert asset.headers["cache-control"] == "no-cache"


def test_user_branding_is_never_rewritten_into_nonce_bearing_markup(tmp_path, monkeypatch):
    monkeypatch.delenv("MARVIS_LOCAL_TOKEN", raising=False)
    directory = tmp_path / "branding"
    directory.mkdir()
    marker = '__MARVIS_CSP_NONCE__ <script nonce="chosen">window.untrusted=true</script>'
    (directory / "brand.json").write_text(json.dumps({
        "platform_name": marker, "browser_title": marker,
    }))
    response = TestClient(create_app(tmp_path)).get("/")
    assert response.status_code == 200
    scripts = ScriptTags(response.text).scripts
    assert len(scripts) == 8
    assert all(script.get("nonce") != "chosen" for script in scripts)
    assert "__MARVIS_CSP_NONCE__ &lt;script" in response.text
    assert 'nonce="chosen"' not in response.text
