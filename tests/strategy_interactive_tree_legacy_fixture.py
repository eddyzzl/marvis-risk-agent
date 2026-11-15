"""Frozen legacy producer for v1 reader test inputs only.

Production no longer emits v1. Canonical JSON examples alongside this helper
freeze genuine pre-migration bytes independently of these fixture factories.
"""

from __future__ import annotations
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any
from marvis.packs.strategy.interactive_tree_revision import (
    INTERACTIVE_TREE_ASSET_TYPE,
    INTERACTIVE_TREE_REVISION_SCHEMA_VERSION,
    INTERACTIVE_TREE_REVISION_PRODUCER_VERSION,
    INTERACTIVE_TREE_REVISION_V2_SCHEMA_VERSION,
    InteractiveTreeRevisionError,
    _CHECKS,
    _LIFECYCLE,
    _ancestor_chain,
    _base_tree_projection,
    _candidate_evidence,
    _derive_fragments,
    _parent_projection,
    _pruned_frontier,
    _reason,
    _require_same_base,
    _semantic_body,
    _sha256,
    _source_index,
    _source_refs,
    _text,
    _visible_node_ids,
    validate_automatic_tree_asset,
    validate_interactive_tree_revision,
)


def build_legacy_interactive_tree_revision(
    automatic_tree_asset: Mapping[str, Any],
    *,
    node_id: str,
    reason: str | None = None,
    parent_revision: Mapping[str, Any] | None = None,
    ancestor_revisions: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Create one immutable ``prune_subtree`` revision.

    ``node_id`` must identify a split node that is currently visible.  Hidden
    descendants and already-materialized frontier nodes cannot be pruned again.
    """

    if (
        isinstance(parent_revision, Mapping)
        and parent_revision.get("schema_version")
        == INTERACTIVE_TREE_REVISION_V2_SCHEMA_VERSION
    ):
        from marvis.packs.strategy.interactive_tree_revision_v2 import (
            build_pruned_interactive_tree_revision_v2,
        )

        return build_pruned_interactive_tree_revision_v2(
            automatic_tree_asset,
            node_id=node_id,
            reason=reason,
            parent_revision=parent_revision,
            ancestor_revisions=ancestor_revisions,
        )

    source = validate_automatic_tree_asset(automatic_tree_asset)
    source_index = _source_index(source)
    normalized_node_id = _text(node_id, "node_id")
    normalized_reason = _reason(reason)
    ancestors = _ancestor_chain(ancestor_revisions)

    parent = None
    if parent_revision is not None:
        parent = validate_interactive_tree_revision(
            parent_revision,
            source,
            parent_revision=ancestors[0] if ancestors else None,
            ancestor_revisions=ancestors[1:],
        )
        _require_same_base(parent, source)
        current_frontier = tuple(parent["tree"]["frontier_node_ids"])
        parent_ref = _parent_projection(parent)
    else:
        if ancestors:
            raise InteractiveTreeRevisionError(
                "interactive-tree ancestor evidence requires a parent revision"
            )
        current_frontier = tuple(source_index["leaf_ids"])
        parent_ref = None

    current_visible = _visible_node_ids(
        source_index,
        frontier=current_frontier,
    )
    node = source_index["node_by_id"].get(normalized_node_id)
    if node is None:
        raise InteractiveTreeRevisionError(
            "interactive-tree prune node does not exist in the base tree"
        )
    if node["kind"] != "split":
        raise InteractiveTreeRevisionError(
            "interactive-tree prune requires a split node"
        )
    if normalized_node_id not in current_visible:
        raise InteractiveTreeRevisionError(
            "interactive-tree prune node is hidden by the current frontier"
        )
    if normalized_node_id in current_frontier:
        raise InteractiveTreeRevisionError(
            "interactive-tree prune node is already a frontier leaf"
        )

    frontier = _pruned_frontier(
        source_index,
        frontier=current_frontier,
        node_id=normalized_node_id,
    )
    payload = _assemble_revision(
        source,
        source_index=source_index,
        frontier=frontier,
        parent_ref=parent_ref,
        node_id=normalized_node_id,
        reason=normalized_reason,
    )
    return validate_interactive_tree_revision(
        payload,
        source,
        parent_revision=parent,
        ancestor_revisions=ancestors,
    )


def _assemble_revision(
    source: Mapping[str, Any],
    *,
    source_index: Mapping[str, Any],
    frontier: tuple[str, ...],
    parent_ref: dict[str, Any] | None,
    node_id: str,
    reason: str | None,
) -> dict[str, Any]:
    fragments = _derive_fragments(
        source,
        source_index=source_index,
        frontier=frontier,
    )
    semantic_body = _semantic_body(
        source,
        frontier=frontier,
        fragments=fragments,
    )
    tree_hash = _sha256(semantic_body)
    visible = _visible_node_ids(source_index, frontier=frontier)
    body = {
        "schema_version": INTERACTIVE_TREE_REVISION_SCHEMA_VERSION,
        "producer_version": INTERACTIVE_TREE_REVISION_PRODUCER_VERSION,
        "asset_type": INTERACTIVE_TREE_ASSET_TYPE,
        "lifecycle": deepcopy(_LIFECYCLE),
        "identity": deepcopy(source["identity"]),
        "base_tree": _base_tree_projection(source),
        "parent_revision": deepcopy(parent_ref),
        "edit": {
            "operation": "prune_subtree",
            "node_id": node_id,
            "reason": reason,
        },
        "semantic_tree_id": f"interactive-tree-{tree_hash[:32]}",
        "tree": {
            "tree_hash": tree_hash,
            "root_node_id": source_index["root_id"],
            "visible_node_ids": list(visible),
            "frontier_node_ids": list(frontier),
        },
        "fragments": fragments,
        "checks": deepcopy(_CHECKS),
        "candidate_evidence": _candidate_evidence(semantic_body),
        "source_refs": _source_refs(source, parent_ref=parent_ref),
    }
    revision_id = f"interactive-tree-revision-{_sha256(body)[:32]}"
    without_hash = {**body, "revision_id": revision_id}
    return {
        **without_hash,
        "revision_hash": _sha256(without_hash),
    }
