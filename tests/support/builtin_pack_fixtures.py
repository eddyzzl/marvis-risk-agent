"""Reuse verified, immutable builtin declarations in expensive workflow tests.

Only the measured workflow modules opt in. Each app still owns its database,
registries, principals, files and workers. Changed manifest bytes are loaded and
validated again, and every consumer receives an independent deep copy.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from threading import RLock

import pytest

from marvis.plugins import loader


MEASURED_WORKFLOW_MODULES = frozenset({
    "test_strategy_v2_agent_workflows",
    "test_fold_tuning",
    "test_modeling_holdout",
    "test_modeling_api",
    "test_agent_api",
    "test_native_producer_recovery",
    "test_strategy_request_turn",
    "test_strategy_report_bundle_turn_e2e",
    "test_feature_pack",
})
BUILTIN_PACKS_ROOT = Path(__file__).resolve().parents[2] / "marvis" / "packs"


def isolated_builtin_manifest_loader(original, packs_root: Path):
    """Cache successful builtin reads only; never share their mutable schemas."""
    packs_root = packs_root.resolve()
    manifests = {}
    lock = RLock()

    def load(plugin_dir: Path, *, builtin: bool):
        plugin_dir = Path(plugin_dir)
        if not builtin or plugin_dir.resolve().parent != packs_root:
            return original(plugin_dir, builtin=builtin)
        path = plugin_dir / "manifest.json"
        with lock:
            try:
                source = path.read_bytes()
            except OSError:
                return original(plugin_dir, builtin=builtin)
            key = (plugin_dir.resolve(), source)
            if key not in manifests:
                manifest = original(plugin_dir, builtin=builtin)
                # A concurrent source edit must not bind a parsed declaration
                # to the bytes observed before that edit.
                if path.read_bytes() != source:
                    return original(plugin_dir, builtin=builtin)
                manifests[key] = manifest
            return deepcopy(manifests[key])

    return load


@pytest.fixture(scope="module", autouse=True)
def reuse_verified_builtin_declarations(request):
    """Keep the optimization outside loader/manifest conformance test modules."""
    if Path(str(request.fspath)).stem not in MEASURED_WORKFLOW_MODULES:
        yield
        return
    cached_load = isolated_builtin_manifest_loader(loader.load_manifest, BUILTIN_PACKS_ROOT)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(loader, "load_manifest", cached_load)
        yield
