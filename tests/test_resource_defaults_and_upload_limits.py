"""Default ceilings apply without overriding an explicit unlimited setting."""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.execution_environment import load_execution_environment
from marvis.routers.materials import _save_upload_file


def test_notebook_defaults_to_half_physical_memory_across_settings_and_api(tmp_path, monkeypatch):
    import psutil
    from marvis.api_schemas import ExecutionEnvironmentRequest
    from marvis.execution_environment import ExecutionEnvironmentSettings
    from marvis.pipeline import PipelineSettings

    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(total=16 * 1024**3))
    assert ExecutionEnvironmentSettings().notebook_memory_limit_mb == 8192
    assert load_execution_environment(tmp_path).notebook_memory_limit_mb == 8192
    assert ExecutionEnvironmentRequest().notebook_memory_limit_mb == 8192
    assert PipelineSettings(workspace=tmp_path, db_path=tmp_path / "db", report_template_path=tmp_path / "report").notebook_memory_limit_mb == 8192
    path = tmp_path / "settings" / "execution_environment.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"kernel_name": "python3"}))
    assert load_execution_environment(tmp_path).notebook_memory_limit_mb == 8192
    path.write_text(json.dumps({"notebook_memory_limit_mb": None}))
    assert load_execution_environment(tmp_path).notebook_memory_limit_mb is None


@pytest.mark.asyncio
async def test_upload_stops_before_writing_over_limit_and_removes_partial_file(tmp_path, monkeypatch):
    monkeypatch.setenv("MARVIS_MAX_MATERIAL_FILE_BYTES", "4")
    monkeypatch.setattr("marvis.routers.materials.MATERIAL_UPLOAD_CHUNK_SIZE", 3)
    upload = UploadFile(io.BytesIO(b"abcdef"), filename="large.csv")
    destination = tmp_path / "large.csv"
    with pytest.raises(HTTPException) as error:
        await _save_upload_file(upload, destination)
    assert error.value.status_code == 413
    assert error.value.detail["code"] == "material_file_too_large"
    assert not destination.exists()
    assert upload.file.closed


@pytest.mark.asyncio
async def test_exact_limit_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("MARVIS_MAX_MATERIAL_FILE_BYTES", "4")
    upload = UploadFile(io.BytesIO(b"abcd"), filename="small.csv")
    destination = tmp_path / "small.csv"
    assert await _save_upload_file(upload, destination) == 4
    assert destination.read_bytes() == b"abcd"


def test_material_upload_rejection_cleans_whole_new_upload(tmp_path, monkeypatch):
    monkeypatch.setenv("MARVIS_MAX_MATERIAL_FILE_BYTES", "4")
    unrelated = tmp_path / "material_uploads" / "validation-batches"
    unrelated.mkdir(parents=True)
    (unrelated / "keep.txt").write_text("keep")
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/material-uploads", files=[("files", ("first.csv", b"ok")), ("files", ("large.csv", b"large"))])
    assert response.status_code == 413
    assert list((tmp_path / "material_uploads").iterdir()) == [unrelated]
    assert (unrelated / "keep.txt").read_text() == "keep"
