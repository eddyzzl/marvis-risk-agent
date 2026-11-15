"""New v2 writes preserve prune semantics and immutable legacy read evidence."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from marvis.app import create_app
from marvis.packs.strategy import interactive_tree_tools as revision_tools
from marvis.packs.strategy import tools as strategy_tools
from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.evaluator import evaluate_expression_frame
from marvis.packs.strategy.interactive_tree_revision import (
    InteractiveTreeRevisionError,
    build_interactive_tree_revision,
    canonical_interactive_tree_revision_json,
    validate_interactive_tree_revision,
)
from marvis.packs.strategy.interactive_tree_revision_v2 import (
    build_pruned_interactive_tree_revision_v2,
)
from tests.strategy_interactive_tree_legacy_fixture import (
    build_legacy_interactive_tree_revision,
)
from tests.test_strategy_pool_interactive_tree_frontier import (
    _add_inputs,
    _materialize_from_revision,
)


pytest_plugins = ("tests.test_strategy_interactive_tree_tool",)
FIXTURES = Path(__file__).parent / "fixtures"
V1 = "strategy.interactive-tree-revision.v1"
V2 = "strategy.interactive-tree-revision.v2"


def _frozen(version: str, name: str) -> tuple[dict, bytes]:
    directory = FIXTURES / f"strategy_interactive_tree_{version}"
    raw = (directory / f"{name}.json").read_bytes()
    manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
    assert hashlib.sha256(raw).hexdigest() == manifest["sha256"][f"{name}.json"]
    return json.loads(raw), raw


def _record_revision(scenario, output: dict) -> tuple[dict, dict]:
    record = scenario.repository.get_for_task(
        scenario.task.id, output["artifacts"][0]["artifact_id"]
    )
    assert record is not None
    return record, json.loads(Path(record["path"]).read_bytes())


def _prune(scenario, source_id: str, node_id: str) -> dict:
    return strategy_tools.tool_revise_interactive_tree(
        {
            "source_tree_id": source_id,
            "node_id": node_id,
            "operation": "prune_subtree",
            "reason": "Preserve reviewed semantics.",
        },
        scenario.ctx,
    )


def test_frozen_v1_chain_reads_exact_bytes_without_a_writer_or_sample_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _frozen("v1", "automatic_source")
    first, first_raw = _frozen("v1", "first")
    child, child_raw = _frozen("v1", "child")
    original = deepcopy((source, first, child))

    def forbidden(*args, **kwargs):
        pytest.fail("legacy read must not call a revision writer or sample replay")

    monkeypatch.setattr(revision_tools, "build_interactive_tree_revision", forbidden)
    monkeypatch.setattr(
        revision_tools, "require_interactive_tree_revision_replay", forbidden
    )
    monkeypatch.setattr(revision_tools, "_replay_revision", forbidden)
    for revision, raw, parent in ((first, first_raw, None), (child, child_raw, first)):
        assert revision["schema_version"] == V1
        assert (
            validate_interactive_tree_revision(revision, source, parent_revision=parent)
            == revision
        )
        assert (
            canonical_interactive_tree_revision_json(
                revision, source, parent_revision=parent
            ).encode("utf-8")
            == raw
        )
    assert (source, first, child) == original


def test_existing_v2_parent_prune_keeps_frozen_canonical_bytes() -> None:
    source, _ = _frozen("v2", "automatic_source")
    parent, parent_raw = _frozen("v2", "v2_adjusted")
    expected, expected_raw = _frozen("v2", "v2_pruned")
    for builder in (
        build_interactive_tree_revision,
        build_pruned_interactive_tree_revision_v2,
    ):
        revision = builder(
            source,
            node_id=expected["edit"]["node_id"],
            reason=expected["edit"]["reason"],
            parent_revision=parent,
        )
        assert revision == expected
        assert (
            canonical_interactive_tree_revision_json(
                revision, source, parent_revision=parent
            ).encode("utf-8")
            == expected_raw
        )
    assert (
        canonical_interactive_tree_revision_json(parent, source).encode("utf-8")
        == parent_raw
    )


@pytest.mark.parametrize("legacy_parent", [False, True])
def test_new_v2_prune_preserves_legacy_topology_metrics_and_missing_row_masks(
    legacy_parent: bool,
) -> None:
    source, _ = _frozen("v1", "automatic_source")
    first, first_raw = _frozen("v1", "first")
    old_child, _ = _frozen("v1", "child")
    parent = first if legacy_parent else None
    edit = old_child["edit"] if legacy_parent else first["edit"]
    before = deepcopy((source, parent))
    legacy = build_legacy_interactive_tree_revision(
        source,
        node_id=edit["node_id"],
        reason=edit["reason"],
        parent_revision=parent,
    )
    current = build_interactive_tree_revision(
        source,
        node_id=edit["node_id"],
        reason=edit["reason"],
        parent_revision=parent,
    )
    assert current["schema_version"] == V2
    for key in ("root_node_id", "visible_node_ids", "frontier_node_ids"):
        assert current["tree"][key] == legacy["tree"][key]
    assert current["parent_revision"] == (
        {"schema_version": V1, **legacy["parent_revision"]}
        if legacy_parent else None
    )
    assert current["identity"] == legacy["identity"]
    assert current["base_tree"] == legacy["base_tree"]
    assert current["lifecycle"] == legacy["lifecycle"]
    assert current["source_refs"] == legacy["source_refs"]
    probes = pd.DataFrame(
        [
            (x, z)
            for x in (None, -1, 0, 3.5, 7, 15, 16)
            for z in (None, -1, 0, 0.5, 1, 1.5, 2, 3, 4)
        ],
        columns=["x", "z"],
    )
    for old, new in zip(legacy["fragments"], current["fragments"], strict=True):
        assert old["source_node_id"] == new["source_node_id"]
        assert old["metrics"] == new["metrics"]
        assert old["requirements"] == new["requirements"]
        assert old["condition"] == new["condition"]
        np.testing.assert_array_equal(
            evaluate_expression_frame(probes, old["condition"]),
            evaluate_expression_frame(probes, new["condition"]),
        )
    assert (source, parent) == before
    assert (
        canonical_interactive_tree_revision_json(first, source).encode("utf-8")
        == first_raw
    )


def test_new_v2_prunes_reject_leaves_hidden_nodes_and_repeated_frontiers() -> None:
    source, _ = _frozen("v1", "automatic_source")
    nodes = source["tree_result"]["tree"]["nodes"]
    root = source["tree_result"]["tree"]["root_node_id"]
    leaf = next(node["node_id"] for node in nodes if node["kind"] == "leaf")
    with pytest.raises(InteractiveTreeRevisionError, match="split"):
        build_interactive_tree_revision(source, node_id=leaf)
    pruned = build_interactive_tree_revision(source, node_id=root)
    with pytest.raises(InteractiveTreeRevisionError, match="already a frontier"):
        build_interactive_tree_revision(source, node_id=root, parent_revision=pruned)
    hidden = next(
        node["node_id"]
        for node in nodes
        if node["kind"] == "split" and node["node_id"] != root
    )
    with pytest.raises(InteractiveTreeRevisionError, match="visible split"):
        build_interactive_tree_revision(source, node_id=hidden, parent_revision=pruned)


def test_registered_legacy_chain_continues_as_v2_and_all_consumers_preserve_parents(
    scenario,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    split_ids = [
        node["node_id"]
        for node in scenario.source_asset["tree_result"]["tree"]["nodes"]
        if node["kind"] == "split"
    ]
    with monkeypatch.context() as historical:
        historical.setattr(
            revision_tools,
            "build_interactive_tree_revision",
            build_legacy_interactive_tree_revision,
        )
        first_out = _prune(scenario, scenario.source_asset["asset_id"], split_ids[-1])
        child_out = _prune(scenario, first_out["revision_id"], split_ids[-2])
    legacy_records = [
        _record_revision(scenario, output)[0] for output in (first_out, child_out)
    ]
    frozen_records = deepcopy(legacy_records)
    frozen_bytes = [Path(record["path"]).read_bytes() for record in legacy_records]
    child = json.loads(frozen_bytes[-1])
    assert child["schema_version"] == V1

    def forbidden(*args, **kwargs):
        pytest.fail("authenticated legacy reads must not rebuild or replay samples")

    with monkeypatch.context() as read_only:
        read_only.setattr(revision_tools, "build_interactive_tree_revision", forbidden)
        read_only.setattr(revision_tools, "_replay_revision", forbidden)
        read_only.setattr(
            revision_tools, "require_interactive_tree_revision_replay", forbidden
        )
        loaded = revision_tools.load_verified_interactive_tree_revision(
            SimpleNamespace(
                settings=scenario.settings, task_artifacts=scenario.repository
            ),
            task_id=scenario.task.id,
            revision_id=child["revision_id"],
        )
        assert loaded.canonical_bytes == frozen_bytes[-1]
        assert loaded.ancestor_revisions[0] == json.loads(frozen_bytes[0])

    current_out = _prune(scenario, child["revision_id"], split_ids[0])
    _, current = _record_revision(scenario, current_out)
    assert current["schema_version"] == V2
    assert current["parent_revision"] == {
        "schema_version": V1,
        "revision_id": child["revision_id"],
        "revision_hash": child["revision_hash"],
        "semantic_tree_id": child["semantic_tree_id"],
        "tree_hash": child["tree"]["tree_hash"],
    }
    for revision in (child, current):
        selection = _materialize_from_revision(scenario, revision)
        assert selection["revision_id"] == revision["revision_id"]
    added = strategy_tools.tool_add_candidate_to_pool(
        _add_inputs(selection), scenario.ctx
    )
    compiled = strategy_tools.tool_compile_strategy_pool(
        {
            "strategy_type": "approval",
            "expected_pool_revision": added["revision"],
            "expected_pool_snapshot_hash": added["snapshot_hash"],
        },
        scenario.ctx,
    )
    assert (
        compiled["strategy_spec"]["rules"][0]["condition"]
        == current["fragments"][0]["condition"]
    )
    response = TestClient(create_app(scenario.settings)).get(
        f"/api/tasks/{scenario.task.id}/strategy-candidate-lab"
    )
    assert response.status_code == 200, response.text
    items = response.json()["candidates"]["interactive_tree_revision"]["all"]
    assert {item["detail"]["revision_id"] for item in items} == {
        first_out["revision_id"],
        child["revision_id"],
        current["revision_id"],
    }
    by_id = {item["detail"]["revision_id"]: item for item in items}
    source_nodes = scenario.source_asset["tree_result"]["tree"]["nodes"]
    for revision in (child, current):
        pointers = by_id[revision["revision_id"]]["pointers"]
        visible = revision["tree"]["visible_node_ids"]
        frontier = revision["tree"]["frontier_node_ids"]
        # v1 retains historical hidden nodes; the existing v2 protocol exposes
        # the effective visible tree. Both carry the same actionable frontiers.
        expected_ids = (
            [node["node_id"] for node in source_nodes]
            if revision["schema_version"] == V1 else visible
        )
        assert [node["node_id"] for node in pointers["nodes"]] == expected_ids
        assert pointers["visible_node_ids"] == visible
        assert pointers["frontier_node_ids"] == frontier
        assert [node["node_id"] for node in pointers["nodes"] if node["is_visible"]] == visible
        assert [node["node_id"] for node in pointers["nodes"] if node["is_frontier"]] == frontier
    for record, expected, raw in zip(
        legacy_records, frozen_records, frozen_bytes, strict=True
    ):
        assert (
            scenario.repository.get_for_task(scenario.task.id, record["id"]) == expected
        )
        assert Path(record["path"]).read_bytes() == raw


@pytest.mark.parametrize("field", ["metrics", "direction_diagnostic"])
def test_prune_replays_all_visible_evidence_before_persisting(
    scenario,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    real_builder = revision_tools.build_interactive_tree_revision
    root_id = scenario.source_asset["tree_result"]["tree"]["root_node_id"]
    deepest = [
        node["node_id"]
        for node in scenario.source_asset["tree_result"]["tree"]["nodes"]
        if node["kind"] == "split"
    ][-1]

    def corrupt_visible_evidence(*args, **kwargs):
        revision = real_builder(*args, **kwargs)
        root = next(
            node for node in revision["tree"]["nodes"] if node["node_id"] == root_id
        )
        if field == "metrics":
            root[field]["unweighted"]["bad_rate"] += 0.001
        else:
            root[field] = {"invalid": True}
        return revision

    monkeypatch.setattr(
        revision_tools, "build_interactive_tree_revision", corrupt_visible_evidence
    )
    before = scenario.repository.list_for_task(scenario.task.id)
    with pytest.raises(
        StrategyError,
        match="current visible.*does not replay|current visible metrics do not replay",
    ):
        _prune(scenario, scenario.source_asset["asset_id"], deepest)
    assert scenario.repository.list_for_task(scenario.task.id) == before
