"""Task-scoped human trust for Notebook execution without OS network isolation.

No Agent/AUTO path calls ``confirm``. Consent is bound to the exact Notebook
bytes and recorded with its audit event in one transaction; editing the file
requires a new explicit confirmation. This is consent, not code isolation.
"""
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path

from marvis.db_schema import connect
from marvis.domain import FileRole, TASK_TYPE_VALIDATION
from marvis.files import scan_source_dir
from marvis.institution.policy import authorize_on_connection
from marvis.local_execution import notebook_execution_disclosure, preflight_execution
from marvis.repositories.audit import _write_audit_row

TRUST_REQUIRED_MESSAGE = "当前平台不隔离 Notebook，仅运行你信任的 Notebook。请先人工确认本任务的 Notebook；自动审查不能代为确认。"


class NotebookTrustRequired(ValueError):
    def __init__(self):
        super().__init__(TRUST_REQUIRED_MESSAGE)


def executes_user_notebook(task) -> bool:
    return task.task_type == TASK_TYPE_VALIDATION and task.validation_workflow_version == 1


def _notebook_path(task) -> Path:
    root = Path(task.source_dir).expanduser()
    selected = str(task.notebook_path or "").strip()
    if selected:
        path = Path(selected).expanduser()
        return path if path.is_absolute() else root / path
    candidates = [Path(item.path) for item in scan_source_dir(root) if item.role == FileRole.NOTEBOOK]
    if len(candidates) != 1:
        raise ValueError("请先明确选择本任务的 Notebook。")
    return candidates[0]


def _sha256(path: Path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class NotebookTrustStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def status(self, task, *, mode: str) -> dict:
        capability = notebook_execution_disclosure(mode)
        applicable = executes_user_notebook(task)
        required = bool(applicable and capability["trust_confirmation_required"])
        result = {"required": required, "confirmed": False, "capability": capability,
                  "reason": "human_confirmation_required" if required else "network_boundary" if applicable else "static_notebook_only",
                  "message": TRUST_REQUIRED_MESSAGE if required else capability["warning"]}
        if not required:
            return result
        try:
            digest = _sha256(_notebook_path(task))
        except (OSError, ValueError) as exc:
            return {**result, "reason": "notebook_unavailable", "message": str(exc), "notebook_sha256": None}
        with connect(self.db_path) as conn:
            authorize_on_connection(conn, "task", task.id, "read")
            row = conn.execute("SELECT actor, confirmed_at FROM notebook_trust_confirmations WHERE task_id=? AND notebook_sha256=?",
                               (task.id, digest)).fetchone()
        return {**result, "confirmed": row is not None, "notebook_sha256": digest,
                **({"actor": row["actor"], "confirmed_at": row["confirmed_at"], "reason": "confirmed"} if row else {})}

    def confirm(self, task, *, expected_sha256: str, actor: str, source: str, confirmed: bool, mode: str = "trusted_local") -> dict:
        if confirmed is not True or source not in {"ui", "cli"} or not str(actor).strip():
            raise ValueError("Notebook trust requires explicit human confirmation")
        if not executes_user_notebook(task):
            raise ValueError("This task only reads Notebook metadata and needs no execution trust")
        capability = preflight_execution(mode)
        if capability["network_restricted"]:
            raise ValueError("The selected network boundary requires no additional trust confirmation")
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            authorize_on_connection(conn, "task", task.id, "approve")
            current = conn.execute("SELECT notebook_path, source_dir, validation_workflow_version FROM tasks WHERE id=?", (task.id,)).fetchone()
            if (current is None or current["notebook_path"] != task.notebook_path or current["source_dir"] != task.source_dir
                    or current["validation_workflow_version"] != 1):
                raise ValueError("Notebook selection changed; review the current task")
            try:
                digest = _sha256(_notebook_path(task))
            except OSError as exc:
                raise ValueError("Notebook file is unavailable; review and confirm the current file") from exc
            if digest != expected_sha256:
                raise ValueError("Notebook content changed; review and confirm the current file")
            now = datetime.now(UTC).isoformat()
            inserted = conn.execute("""INSERT OR IGNORE INTO notebook_trust_confirmations
                (task_id, notebook_sha256, actor, source, capability_json, confirmed_at) VALUES(?,?,?,?,?,?)""",
                (task.id, digest, str(actor), source, json.dumps(capability, ensure_ascii=False), now)).rowcount
            if inserted:
                _write_audit_row(conn, kind="notebook.trust.confirmed", target_ref=task.id, actor=str(actor),
                                 inputs_hash=digest, outcome="confirmed", detail={"task_id": task.id, "source": source,
                                     "notebook_sha256": digest, "mode": mode, "platform": capability["platform"],
                                     "network_restricted": False, "filesystem_isolated": False})
        return self.status(task, mode=mode)

    def require(self, task, *, notebook_path: Path, mode: str) -> dict:
        capability = preflight_execution(mode)
        if capability["network_restricted"]:
            return {"required": False, "reason": "network_boundary"}
        digest = _sha256(notebook_path)
        with connect(self.db_path) as conn:
            authorize_on_connection(conn, "task", task.id, "execute")
            row = conn.execute("SELECT actor, confirmed_at FROM notebook_trust_confirmations WHERE task_id=? AND notebook_sha256=?",
                               (task.id, digest)).fetchone()
        if row is None:
            raise NotebookTrustRequired()
        return {"required": True, "confirmed": True, "notebook_sha256": digest,
                "actor": row["actor"], "confirmed_at": row["confirmed_at"]}
