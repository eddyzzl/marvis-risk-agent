"""Read-only compatibility for validation tasks completed before status split.

Older report writers used review_required for findings or missing narrative
metadata even after producing both final files. Execution completion says
nothing about the model's risk findings or business acceptance.
"""

from functools import lru_cache
from datetime import datetime
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

from marvis.domain import TASK_TYPE_VALIDATION, TASK_TYPE_VALIDATION_BATCH, TaskRecord, TaskStatus
from marvis.repositories.plans import PlanRepository
from marvis.repositories.tasks import AGENT_REPORT_CONCLUSION_KEYS, TaskRepository
from marvis.repositories.validation_batches import ValidationBatchRepository
from marvis.repositories.validation_contracts import ValidationContractRepository
from marvis.safe_paths import resolve_fixed_task_output
from marvis.validation.results import validation_results_from_dict

_LEGACY_DELIVERED_MESSAGES = frozenset({
    "报告已生成，需人工复核", "验证已完成，需人工复核报告",
})


def legacy_validation_delivery_complete(
    repo: TaskRepository,
    task: TaskRecord,
    tasks_dir: Path | None,
    *,
    active_job_kind: str | None,
    workflow_status: str | None,
    awaiting_input_confirmation: bool,
) -> bool:
    if (
        task.task_type != TASK_TYPE_VALIDATION
        or task.status is not TaskStatus.REVIEW_REQUIRED
        or task.status_message not in _LEGACY_DELIVERED_MESSAGES
        or task.status_reason_code
        or tasks_dir is None
        or active_job_kind
        or workflow_status not in {None, "done"}
        or awaiting_input_confirmation
    ):
        return False
    if task.run_mode == "agent":
        values, _revision = repo.get_report_values(task.id)
        if not all(str(values.get(key) or "").strip() for key in AGENT_REPORT_CONCLUSION_KEYS):
            return False
        if repo.latest_agent_report_stage(task.id) not in {None, "word_report_ready"}:
            return False
    return _validation_files_complete(tasks_dir, task.id)


def _validation_files_complete(tasks_dir: Path, task_id: str) -> bool:
    fingerprints = []
    for filename in ("validation_report.docx", "validation.xlsx", "validation_results.json"):
        path = resolve_fixed_task_output(tasks_dir, task_id, filename)
        if path is None:
            return False
        try:
            stat = path.stat()
        except OSError:
            return False
        if not stat.st_size:
            return False
        fingerprints.append((str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
    return _delivery_files_valid(tuple(fingerprints))


def _legacy_batch_generated_report_complete(repo: TaskRepository, task: TaskRecord, tasks_dir: Path) -> bool:
    """Old batch writers emitted generated, then final files, without ready.

    This narrow historical marker does not accept ordinary pending drafts or
    a new generated narrative whose final files have not yet been written.
    """
    messages = [message for message in repo.list_agent_messages(task.id)
                if message["role"] == "assistant" and message["stage"] in {
                    "word_conclusion_draft", "word_conclusion_confirmed",
                    "word_conclusion_generated", "word_report_ready",
                }]
    if not messages:
        return False
    message = messages[-1]
    metadata = message.get("metadata") or {}
    if (message["stage"] != "word_conclusion_generated" or metadata.get("batch") is not True
            or metadata.get("awaiting_confirmation")
            or not str(metadata.get("narrative_source") or "").startswith("agent_generated")):
        return False
    try:
        generated_at = datetime.fromisoformat(message["created_at"].replace("Z", "+00:00")).timestamp()
        for filename in ("validation_report.docx", "validation.xlsx"):
            path = resolve_fixed_task_output(tasks_dir, task.id, filename)
            if path is None or path.stat().st_mtime < generated_at:
                return False
    except (KeyError, OSError, ValueError, TypeError):
        return False
    return True


def validation_batch_child_delivery_complete(
    repo: TaskRepository, task: TaskRecord, tasks_dir: Path | None, *,
    allow_legacy_batch_generation: bool = False,
) -> bool:
    if (tasks_dir is None or task.task_type != TASK_TYPE_VALIDATION
            or task.status not in {TaskStatus.SUCCEEDED, TaskStatus.REVIEW_REQUIRED}
            or task.status_reason_code or repo.get_active_job_kind(task.id)):
        return False
    if task.status is TaskStatus.REVIEW_REQUIRED and task.status_message not in _LEGACY_DELIVERED_MESSAGES:
        return False
    if ValidationContractRepository(repo.db_path).pending_confirmation_task_ids([task.id]):
        return False
    if PlanRepository(repo.db_path).latest_workflow_statuses_for_tasks([task.id]).get(task.id) not in {None, "done"}:
        return False
    if task.run_mode == "agent":
        values, _revision = repo.get_report_values(task.id)
        if not all(str(values.get(key) or "").strip() for key in AGENT_REPORT_CONCLUSION_KEYS):
            return False
        stage = repo.latest_agent_report_stage(task.id)
        if stage not in {None, "word_report_ready"} and not (
            allow_legacy_batch_generation and task.status is TaskStatus.REVIEW_REQUIRED
            and stage == "word_conclusion_generated"
            and _legacy_batch_generated_report_complete(repo, task, tasks_dir)
        ):
            return False
    return _validation_files_complete(tasks_dir, task.id)


def validation_batch_delivery_complete(
    repo: TaskRepository, task: TaskRecord, tasks_dir: Path | None, *,
    active_job_kind: str | None, workflow_status: str | None,
) -> bool:
    if (task.task_type != TASK_TYPE_VALIDATION_BATCH or tasks_dir is None
            or task.status not in {TaskStatus.SUCCEEDED, TaskStatus.REVIEW_REQUIRED}
            or task.status_reason_code or active_job_kind or workflow_status not in {None, "done"}):
        return False
    if task.status is TaskStatus.REVIEW_REQUIRED and task.status_message != "批次模型验证已完成，存在需人工复核的模型":
        return False
    batches = ValidationBatchRepository(repo.db_path)
    try:
        batch = batches.get_batch(task.id)
    except KeyError:
        return False
    items = batches.list_items(task.id)
    if (batch.status != "completed" or not items or len(items) != batch.item_count
            or any(item.status not in {"succeeded", "review_required"} or not item.report_complete for item in items)):
        return False
    summary = resolve_fixed_task_output(tasks_dir, task.id, "validation_batch_summary.xlsx")
    if summary is None or Path(batch.summary_path) != tasks_dir / task.id / "outputs/validation_batch_summary.xlsx":
        return False
    try:
        stat = summary.stat()
    except OSError:
        return False
    if not _batch_summary_valid(str(summary), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size):
        return False
    for item in items:
        try:
            child = repo.get_task(item.child_task_id)
        except KeyError:
            return False
        if not validation_batch_child_delivery_complete(repo, child, tasks_dir, allow_legacy_batch_generation=True):
            return False
    return True


@lru_cache(maxsize=128)
def _batch_summary_valid(path: str, _mtime: int, _ctime: int, size: int) -> bool:
    if not size:
        return False
    try:
        with ZipFile(path) as archive:
            for member, tag, limit in (
                ("xl/workbook.xml", "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}workbook", 32_000_000),
                ("[Content_Types].xml", "{http://schemas.openxmlformats.org/package/2006/content-types}Types", 1_000_000),
            ):
                if archive.getinfo(member).file_size > limit or fromstring(archive.read(member), forbid_dtd=True).tag != tag:
                    return False
    except (OSError, BadZipFile, KeyError, ValueError, TypeError, ParseError,
            RuntimeError, NotImplementedError, CompressionError, DefusedXmlException):
        return False
    return True


@lru_cache(maxsize=128)
def _delivery_files_valid(fingerprints: tuple[tuple[str, int, int, int], ...]) -> bool:
    """Cache by file identity so task polling doesn't repeatedly parse OOXML."""
    try:
        packages = (
            ("word/document.xml", "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document"),
            ("xl/workbook.xml", "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}workbook"),
        )
        for fingerprint, (member, root_tag) in zip(fingerprints, packages):
            with ZipFile(fingerprint[0]) as archive:
                if archive.getinfo(member).file_size > 32_000_000 or archive.getinfo("[Content_Types].xml").file_size > 1_000_000:
                    return False
                if fromstring(archive.read(member), forbid_dtd=True).tag != root_tag:
                    return False
                if fromstring(archive.read("[Content_Types].xml"), forbid_dtd=True).tag != (
                    "{http://schemas.openxmlformats.org/package/2006/content-types}Types"
                ):
                    return False
        payload = json.loads(Path(fingerprints[2][0]).read_text(encoding="utf-8"))
        validation_results_from_dict(payload)
    except (
        OSError, BadZipFile, KeyError, ValueError, TypeError, ParseError,
        RuntimeError, NotImplementedError, CompressionError, DefusedXmlException,
    ):
        return False
    return True
