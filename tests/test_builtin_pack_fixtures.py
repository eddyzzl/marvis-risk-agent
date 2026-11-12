"""The shared declaration fixture cannot conceal edits or share mutable state."""
from __future__ import annotations

import json

import pytest

from marvis.plugins.errors import PluginError
from marvis.plugins.loader import load_manifest
from tests.support.builtin_pack_fixtures import isolated_builtin_manifest_loader


def _manifest(path, description="first"):
    path.mkdir(parents=True, exist_ok=True)
    (path / "manifest.json").write_text(json.dumps({
        "name": "fixture_pack", "version": "1.0.0", "description": description,
        "module": "fixture_pack.tools",
        "tools": [{"name": "echo", "entrypoint": "echo", "summary": "echo",
                   "determinism": "deterministic", "failure_policy": "fail", "timeout_seconds": 10,
                   "input_schema": {"type": "object", "properties": {"value": {"type": "string"}}},
                   "output_schema": {"type": "object"}}],
    }))


def test_builtin_fixture_reuses_real_validation_with_independent_nested_schemas(tmp_path):
    plugin_dir = tmp_path / "packs" / "fixture_pack"
    _manifest(plugin_dir)
    calls = []

    def original(path, *, builtin):
        calls.append((path, builtin))
        return load_manifest(path, builtin=builtin)

    cached = isolated_builtin_manifest_loader(original, plugin_dir.parent)
    first = cached(plugin_dir, builtin=True)
    first.tools[0].input_schema["properties"]["value"]["type"] = "number"
    second = cached(plugin_dir, builtin=True)
    assert len(calls) == 1
    assert second is not first
    assert second.tools[0].input_schema["properties"]["value"]["type"] == "string"
    _manifest(plugin_dir, description="edited")
    assert cached(plugin_dir, builtin=True).description == "edited"
    assert len(calls) == 2


def test_builtin_fixture_does_not_cache_invalid_changed_schema(tmp_path):
    plugin_dir = tmp_path / "packs" / "fixture_pack"
    _manifest(plugin_dir)
    cached = isolated_builtin_manifest_loader(load_manifest, plugin_dir.parent)
    cached(plugin_dir, builtin=True)
    path = plugin_dir / "manifest.json"
    data = json.loads(path.read_text())
    data["tools"][0]["input_schema"]["type"] = "not-a-json-schema-type"
    path.write_text(json.dumps(data))
    for _ in range(2):
        with pytest.raises(PluginError, match="invalid json schema"):
            cached(plugin_dir, builtin=True)
    _manifest(plugin_dir, description="repaired")
    assert cached(plugin_dir, builtin=True).description == "repaired"


def test_builtin_fixture_never_reuses_external_or_nonbuiltin_declarations(tmp_path):
    packs = tmp_path / "packs"
    local = packs / "fixture_pack"
    external = tmp_path / "external" / "fixture_pack"
    _manifest(local)
    _manifest(external)
    calls = []

    def original(path, *, builtin):
        calls.append((path, builtin))
        return load_manifest(path, builtin=builtin)

    cached = isolated_builtin_manifest_loader(original, packs)
    for _ in range(2):
        cached(local, builtin=False)
        cached(external, builtin=True)
    assert calls == [(local, False), (external, True)] * 2
