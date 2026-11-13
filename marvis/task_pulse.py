"""Small read-only invalidation snapshots for the selected workbench task."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time

from marvis.db_schema import connect
from marvis.errors import not_found
from marvis.institution.policy import authorize_on_connection
from marvis.modeling_holdout.guards import require_http_developer


_EVIDENCE_FILES = (
    "execution/notebook_steps.json",
    "execution/metrics_steps.json",
    "execution/scan_result.json",
    "execution/runtime_contract.json",
    "execution/notebook_execution.json",
    "outputs/reproducibility_result.json",
    "outputs/validation_results.json",
    "outputs/pmml_scoring_result.json",
)
_DELIVERY_FILES = ("validation_report.docx", "validation.xlsx", "validation_results.json")


def _version(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:24]


def _file_version(path: Path) -> tuple[int, ...] | None:
    try:
        value = path.stat()
    except OSError:
        return None
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def task_pulse(settings, task_id: str, *, child_task_id: str | None = None, actor_id: str = "") -> dict:
    resource_id = child_task_id or task_id
    with connect(settings.db_path) as conn:
        # All counters come from one read snapshot. No revision is initialized
        # lazily here; migration and source-table writes own every mutation.
        conn.execute("BEGIN")
        for selected_id in dict.fromkeys((task_id, resource_id)):
            authorize_on_connection(conn, "task", selected_id)
            if conn.execute("SELECT id FROM tasks WHERE id=?", (selected_id,)).fetchone() is None:
                raise not_found("Task not found")
            require_http_developer(settings.db_path, selected_id, actor_id)
        if resource_id != task_id and conn.execute(
            "SELECT 1 FROM validation_batch_items WHERE parent_task_id=? AND child_task_id=?",
            (task_id, resource_id),
        ).fetchone() is None:
            raise not_found("Task not found")
        rows = {
            row["task_id"]: dict(row) for row in conn.execute(
                "SELECT task_id, task, messages, report_fields, contract, plans, batch "
                "FROM task_pulse_revisions WHERE task_id IN (?, ?)", (task_id, resource_id),
            )
        }
        list_revision = conn.execute(
            "SELECT revision FROM task_pulse_list_revision WHERE singleton=1"
        ).fetchone()[0]
        # Read every child ID. Existing API/repository limits and the schema's
        # unique ordinal CHECK(1..10) bound this set without silently truncating.
        batch_child_ids = [row[0] for row in conn.execute(
            "SELECT child_task_id FROM validation_batch_items WHERE parent_task_id=? ORDER BY ordinal",
            (task_id,),
        )]
        next_grant_expiry = conn.execute(
            "SELECT MIN(expires_at) FROM institution_resource_grants "
            "WHERE subject_id=? AND revoked_at IS NULL AND expires_at>?",
            (actor_id, time.time()),
        ).fetchone()[0]
    parent = rows[task_id]
    resource = rows[resource_id]
    task_dir = settings.tasks_dir / resource_id
    file_cache: dict[Path, tuple[int, ...] | None] = {}

    def file_version(path: Path) -> tuple[int, ...] | None:
        if path not in file_cache:
            file_cache[path] = _file_version(path)
        return file_cache[path]

    def delivery_files(owner_id: str) -> tuple:
        return tuple(file_version(settings.tasks_dir / owner_id / "outputs" / name) for name in _DELIVERY_FILES)

    evidence_files = tuple(file_version(task_dir / name) for name in _EVIDENCE_FILES)
    results_file = evidence_files[_EVIDENCE_FILES.index("outputs/validation_results.json")]
    parent_delivery = delivery_files(task_id)
    resource_delivery = delivery_files(resource_id)
    batch_delivery = tuple((child_id, delivery_files(child_id)) for child_id in batch_child_ids)
    batch_summary = file_version(settings.tasks_dir / task_id / "outputs" / "validation_batch_summary.xlsx") if batch_child_ids else None
    parent_version = _version(task_id, parent["task"], parent_delivery, batch_delivery, batch_summary)
    resource_version = parent_version if task_id == resource_id else _version(
        resource_id, resource["task"], resource_delivery,
    )
    return {
        "task_id": task_id,
        "resource_task_id": resource_id,
        "versions": {
            "task": parent_version,
            "model_task": resource_version,
            "messages": _version(resource_id, resource["messages"], resource["plans"],
                                 file_version(task_dir / "repairs" / "workflow_repairs.json"),
                                 file_version(task_dir / "repairs" / "execution_environment.json")),
            "evidence": _version(resource_id, resource["task"], evidence_files,
                                 file_version(settings.workspace / "settings" / "execution_environment.json")),
            "report_fields": _version(resource_id, resource["report_fields"], resource["task"], results_file),
            "contract": _version(resource_id, resource["contract"]),
            "plans": _version(resource_id, resource["plans"]),
            "batch": _version(task_id, parent["batch"], batch_delivery, batch_summary),
            # A conservative global invalidator: it conveys no task identities
            # or counts. The existing list endpoint still applies visibility.
            "task_list": _version(list_revision, parent_version, resource_version, next_grant_expiry),
        },
    }
