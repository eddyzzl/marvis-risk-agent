"""Select maker-owned queue, feature and workflow declarations by their material IDs."""
from __future__ import annotations

import re

from marvis.collection.ledger import CollectionEvidenceError
from marvis.collection.scorecard_review import (
    CollectionScorecardDeclaration, CollectionScorecardRequest, _material,
)
from marvis.collection.scorecard_samples import ArtifactRef
from marvis.db_schema import connect
from marvis.institution.policy import authorize_on_connection
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.risk_context.source_repository import require_actor


RECIPE_VERSION = "collection.scorecard-intake.v1"
SCHEMAS = frozenset({RECIPE_VERSION, "collection.scorecard-evidence.v1", "collection.queue-features.v1",
                     "collection.reason-dictionary.v1"})


def list_materials(service, task_id, actor_id):
    materials = []
    with connect(service.settings.db_path) as conn:
        conn.execute("BEGIN")
        require_actor(conn, actor_id, {"maker"})
        authorize_on_connection(conn, "task", task_id, "write")
        for row in TaskArtifactRepository(service.settings.db_path).list_for_task(task_id):
            if (row["kind"], row["origin_tool"]) != ("collection_declared_source", "collection.declare_material"):
                continue
            identity = row["provenance"]["material_id"]
            if service._owner(conn, task_id, "material", identity)["actor_id"] != actor_id:
                continue
            schema = row["provenance"].get("declaration_schema")
            if schema is None:
                # Old declarations predate the schema hint. Authenticate their contents before classifying them.
                ref = ArtifactRef(artifact_id=row["id"], artifact_hash=row["content_hash"])
                schema = _material(service, conn, task_id, actor_id, ref).get("schema_version")
            if isinstance(schema, str) and schema in SCHEMAS:
                materials.append({"material_id": identity, "artifact_id": row["id"], "artifact_hash": row["content_hash"],
                                  "schema_version": schema})
    revision = DataWorkspaceRepository(service.settings.db_path).get_or_default(task_id).revision
    return {"materials": materials, "workspace_revision": revision}


def from_named_recipe(service, task_id, actor_id, text):
    match = re.fullmatch(r"(?:请)?发起催收评分卡\s*[；;\n]\s*口径材料\s*[：:]\s*([a-zA-Z0-9_.:-]{1,128})[。]?", text.strip())
    if not match:
        raise CollectionEvidenceError("collection_scorecard_recipe_required")
    catalog = list_materials(service, task_id, actor_id)
    selected = next((item for item in catalog["materials"]
                     if item["material_id"] == match[1] and item["schema_version"] == RECIPE_VERSION), None)
    if selected is None:
        raise CollectionEvidenceError("collection_scorecard_recipe_required")
    ref = ArtifactRef(artifact_id=selected["artifact_id"], artifact_hash=selected["artifact_hash"])
    with connect(service.settings.db_path) as conn:
        body = _material(service, conn, task_id, actor_id, ref)
    if set(body) != {"schema_version", "declaration"} or body["schema_version"] != RECIPE_VERSION:
        raise CollectionEvidenceError("collection_scorecard_recipe_invalid")
    return CollectionScorecardRequest(operation="collection_scorecard", workspace_revision=catalog["workspace_revision"],
                                      declaration=CollectionScorecardDeclaration.model_validate(body["declaration"]))
