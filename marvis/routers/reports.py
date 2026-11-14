from __future__ import annotations

from contextlib import ExitStack
import re
from shutil import copyfileobj
from tempfile import SpooledTemporaryFile
from typing import Annotated
from urllib.parse import quote
from zipfile import ZIP_STORED, ZipFile

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from marvis.errors import conflict, not_found, unprocessable

from marvis.api_report_helpers import (
    driver_report_artifact,
    latest_driver_report_artifacts,
    report_preview_unavailable_html,
    require_confirmed_agent_conclusions,
)
from marvis.api_task_helpers import get_task_or_404
from marvis.api_task_payloads import task_report_download_filename
from marvis.repositories.tasks import TaskRepository
from marvis.domain import TaskStatus
from marvis.download_snapshot import (
    SNAPSHOT_CHUNK_BYTES,
    SNAPSHOT_MEMORY_LIMIT_BYTES,
    attachment_response,
)
from marvis.output.word_preview import docx_to_html_preview
from marvis.pipeline import REPORT_STAGE_FAILURE_PREFIX
from marvis.routers.artifacts import (
    TaskArtifactSnapshot,
    _ArtifactSnapshotFailure,
    _verified_artifact_snapshot,
    snapshot_task_artifact,
)
from marvis.safe_paths import resolve_fixed_task_output, safe_filename_component


router = APIRouter(prefix="/api", tags=["reports"])


def _repo(request: Request) -> TaskRepository:
    return TaskRepository(request.app.state.settings.db_path)


@router.get("/tasks/{task_id}/report/download")
def download_task_report(task_id: str, request: Request) -> FileResponse:
    repo = _repo(request)
    task = get_task_or_404(repo, task_id)
    require_confirmed_agent_conclusions(repo, task)
    if task.status not in {TaskStatus.SUCCEEDED, TaskStatus.REVIEW_REQUIRED}:
        raise not_found("report not generated")
    report_path = resolve_fixed_task_output(
        request.app.state.settings.tasks_dir,
        task_id,
        "validation_report.docx",
    )
    if report_path is None:
        raise not_found("report not generated")
    return FileResponse(
        report_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=task_report_download_filename(task, ".docx"),
    )


@router.get("/tasks/{task_id}/report/preview")
def preview_task_report(task_id: str, request: Request) -> HTMLResponse:
    # The preview renders inside an iframe, so a refusal must be a readable
    # page (same status code) rather than a raw JSON body.
    repo = _repo(request)
    task = get_task_or_404(repo, task_id)
    try:
        require_confirmed_agent_conclusions(repo, task)
    except HTTPException as exc:
        return HTMLResponse(report_preview_unavailable_html(exc.detail), status_code=exc.status_code)
    report_path = (
        resolve_fixed_task_output(
            request.app.state.settings.tasks_dir,
            task_id,
            "validation_report.docx",
        )
        if task.status in {TaskStatus.SUCCEEDED, TaskStatus.REVIEW_REQUIRED}
        else None
    )
    if report_path is None:
        return HTMLResponse(
            report_preview_unavailable_html("报告尚未生成，请先确认报告结论并等待生成完成。"),
            status_code=404,
        )
    return HTMLResponse(docx_to_html_preview(report_path))


@router.get("/tasks/{task_id}/analysis/download")
def download_task_analysis(task_id: str, request: Request) -> FileResponse:
    repo = _repo(request)
    task = get_task_or_404(repo, task_id)
    if task.status not in {
        TaskStatus.WRITING_ARTIFACTS,
        TaskStatus.SUCCEEDED,
        TaskStatus.REVIEW_REQUIRED,
    } and not (
        task.status == TaskStatus.FAILED
        and task.status_message.startswith(REPORT_STAGE_FAILURE_PREFIX)
    ):
        raise not_found("analysis not generated")
    analysis_path = resolve_fixed_task_output(
        request.app.state.settings.tasks_dir,
        task_id,
        "validation.xlsx",
    )
    if analysis_path is None:
        raise not_found("analysis not generated")
    return FileResponse(
        analysis_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=task_report_download_filename(task, ".xlsx"),
    )


def _registered_report_redirect(
    *,
    task_id: str,
    artifact_id: str,
    content_hash: str,
) -> RedirectResponse:
    target = (
        f"/api/tasks/{quote(task_id, safe='')}/task-artifacts/"
        f"{quote(artifact_id, safe='')}/download"
        f"?expected_content_hash={quote(content_hash, safe='')}"
    )
    return RedirectResponse(target, status_code=307)


@router.get("/tasks/{task_id}/driver-report/download")
def download_driver_report(task_id: str, request: Request) -> Response:
    repo = _repo(request)
    task = get_task_or_404(repo, task_id)
    artifacts = latest_driver_report_artifacts(request.app.state, task_id)
    if not artifacts:
        raise not_found("report not generated")
    artifact = artifacts[0]
    if artifact.artifact_id and artifact.content_hash:
        return _registered_report_redirect(
            task_id=task_id,
            artifact_id=artifact.artifact_id,
            content_hash=artifact.content_hash,
        )
    safe_path = resolve_fixed_task_output(
        request.app.state.settings.tasks_dir,
        task_id,
        artifact.path.name,
    )
    if safe_path is None or safe_path != artifact.path:
        raise not_found("report not generated")
    return FileResponse(
        safe_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=task_report_download_filename(task, ".xlsx"),
    )


@router.get("/tasks/{task_id}/driver-reports/{report_id}/download")
def download_driver_report_artifact(
    task_id: str,
    report_id: str,
    request: Request,
) -> Response:
    get_task_or_404(_repo(request), task_id)
    artifact = driver_report_artifact(request.app.state, task_id, report_id)
    if artifact is None:
        raise not_found("report not generated")
    if artifact.artifact_id and artifact.content_hash:
        return _registered_report_redirect(
            task_id=task_id,
            artifact_id=artifact.artifact_id,
            content_hash=artifact.content_hash,
        )
    safe_path = resolve_fixed_task_output(
        request.app.state.settings.tasks_dir,
        task_id,
        artifact.path.name,
    )
    if safe_path is None or safe_path != artifact.path:
        raise not_found("report not generated")
    return FileResponse(
        safe_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=safe_path.name,
    )


def _driver_report_snapshot(request: Request, task_id: str, artifact) -> TaskArtifactSnapshot:
    settings = request.app.state.settings
    if artifact.artifact_id and artifact.content_hash:
        return snapshot_task_artifact(
            settings=settings,
            task_id=task_id,
            artifact_id=artifact.artifact_id,
            expected_content_hash=artifact.content_hash,
        )
    safe_path = resolve_fixed_task_output(settings.tasks_dir, task_id, artifact.path.name)
    if safe_path is None or safe_path != artifact.path:
        raise not_found("report not generated")
    try:
        snapshot, content_length = _verified_artifact_snapshot(
            settings=settings,
            task_id=task_id,
            candidate=safe_path,
        )
    except _ArtifactSnapshotFailure as exc:
        raise conflict("task artifact integrity check failed") from exc
    return TaskArtifactSnapshot(safe_path, "", snapshot, content_length)


@router.get("/tasks/{task_id}/driver-reports/download")
def download_driver_report_bundle(
    task_id: str,
    request: Request,
    report_id: Annotated[list[str], Query(min_length=1)],
) -> Response:
    """Bundle exactly the requested task report handles, never client paths."""
    task = get_task_or_404(_repo(request), task_id)
    if len(set(report_id)) != len(report_id) or any(
        re.fullmatch(r"[a-f0-9]{24}", value) is None for value in report_id
    ):
        raise unprocessable("invalid report download selection")
    available = {
        item.report_id: item
        for item in latest_driver_report_artifacts(request.app.state, task_id)
    }
    if any(value not in available for value in report_id):
        raise not_found("report not generated")
    archive = SpooledTemporaryFile(max_size=SNAPSHOT_MEMORY_LIMIT_BYTES, mode="w+b")
    try:
        with ExitStack() as sources:
            snapshots = []
            for value in report_id:
                artifact = _driver_report_snapshot(request, task_id, available[value])
                sources.callback(artifact.stream.close)
                snapshots.append(artifact)
            # Do not expose a partial ZIP if any selected report fails its
            # freshness, task containment, domain, or content-hash checks.
            with ZipFile(archive, "w", compression=ZIP_STORED, allowZip64=True) as bundle:
                for index, artifact in enumerate(snapshots, start=1):
                    stem = safe_filename_component(artifact.path.stem, max_length=96, fallback="report")
                    filename = f"{index:02d}_{stem}{artifact.path.suffix.lower()}"
                    with bundle.open(filename, "w", force_zip64=True) as target:
                        copyfileobj(artifact.stream, target, length=SNAPSHOT_CHUNK_BYTES)
        content_length = archive.tell()
        archive.seek(0)
        return attachment_response(
            archive,
            filename=task_report_download_filename(task, ".zip"),
            media_type="application/zip",
            content_length=content_length,
            range_header=request.headers.get("range"),
        )
    except BaseException:
        archive.close()
        raise
