"""Secret configuration is private from creation and survives failed saves."""

import json
import os
from pathlib import Path
import stat

import pytest

from marvis.llm_settings import load_llm_settings, save_llm_settings


def _payload(name="test"):
    return {"models": [{"model_id": "model-a", "model_name": name, "api_key": "test-key"}]}


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_saved_and_legacy_settings_are_owner_only(tmp_path):
    save_llm_settings(tmp_path, _payload())
    path = tmp_path / "settings" / "llm.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.chmod(0o644)
    original = path.read_bytes()
    load_llm_settings(tmp_path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_bytes() == original


def test_atomic_replace_observes_complete_private_temporary_file(tmp_path, monkeypatch):
    save_llm_settings(tmp_path, _payload("old"))
    path = tmp_path / "settings" / "llm.json"
    original = path.read_bytes()
    calls = []
    replace = os.replace

    def checked_replace(source, destination):
        source, destination = Path(source), Path(destination)
        assert source.parent == destination.parent == path.parent
        assert path.read_bytes() == original
        assert json.loads(source.read_text())["models"][0]["model_name"] == "new"
        if os.name != "nt":
            assert stat.S_IMODE(source.stat().st_mode) == 0o600
        calls.append(True)
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", checked_replace)
    save_llm_settings(tmp_path, _payload("new"))
    assert calls == [True]
    assert sorted(p.name for p in path.parent.iterdir()) == ["llm.json"]


def test_failed_atomic_save_preserves_previous_bytes_and_cleans_temporary_file(tmp_path, monkeypatch):
    save_llm_settings(tmp_path, _payload("old"))
    path = tmp_path / "settings" / "llm.json"
    original = path.read_bytes()

    def fail_replace(*args):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated disk failure"):
        save_llm_settings(tmp_path, _payload("new"))
    assert path.read_bytes() == original
    assert sorted(p.name for p in path.parent.iterdir()) == ["llm.json"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_startup_secures_legacy_settings_without_rewriting(tmp_path):
    from fastapi.testclient import TestClient
    from marvis.app import create_app

    save_llm_settings(tmp_path, {"models": []})
    path = tmp_path / "settings" / "llm.json"
    original = path.read_bytes()
    path.chmod(0o644)
    with TestClient(create_app(tmp_path)):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.read_bytes() == original
