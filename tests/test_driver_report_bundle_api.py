from __future__ import annotations

import hashlib
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from marvis.api_report_helpers import driver_report_id
from marvis.app import create_app
from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep, StepStatus
from marvis.plugins.manifest import ToolRef
from marvis.repositories.task_artifacts import TaskArtifactRepository


def _create_task(client: TestClient, *, task_type: str = "modeling") -> str:
    materials = client.app.state.settings.workspace / "materials"
    materials.mkdir(exist_ok=True)
    response = client.post("/api/tasks", json={
        "model_name": "用户的模型名",
        "validator": "qa",
        "source_dir": str(materials),
        "task_type": task_type,
        "run_mode": "manual",
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _publish_reports(client: TestClient, task_id: str, paths, *, registered: bool = False):
    plan_id = f"reports-{task_id}"
    step_id = f"step-{task_id}"
    tool = ToolRef("feature", "generate_feature_report") if registered else ToolRef("modeling", "generate_model_reports")
    step = PlanStep(
        id=step_id, plan_id=plan_id, index=0, title="生成分析报告", tool_ref=tool,
        inputs={}, depends_on=[], post_checks=[], status=StepStatus.DONE,
    )
    plan = Plan(
        id=plan_id, task_id=task_id, goal="reports", source="template",
        template_id="modeling", steps=[step], autonomy_level=1, status=PlanStatus.DONE,
    )
    rows = []
    for index, path in enumerate(paths):
        row = {"report_path": str(path), "experiment_id": f"experiment-{index}", "recipe": "lr"}
        if registered:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            artifact = TaskArtifactRepository(client.app.state.settings.db_path).register(
                task_id=task_id, kind="feature_report_xlsx", path=str(path),
                content_hash=digest, origin_tool="feature.generate_feature_report",
                provenance={"schema_version": "feature-report-artifact.v1"},
            )
            row.update(artifact_id=artifact["id"], artifact_content_hash=digest)
        rows.append(row)
    repo = client.app.state.plan_repo
    repo.create_plan(plan)
    step.output_ref = repo.store_step_output(step_id, {"reports": rows})
    repo.update_step(step)
    return [driver_report_id(plan_id, step_id, index) for index in range(len(rows))]


def _fixture(client: TestClient, *, count=5, registered=False):
    task_id = _create_task(client, task_type="feature_analysis" if registered else "modeling")
    directory = client.app.state.settings.tasks_dir / task_id / ("feature_reports" if registered else "outputs")
    directory.mkdir(parents=True, exist_ok=True)
    paths = [directory / f"model_{index}.xlsx" for index in range(count)]
    for index, path in enumerate(paths):
        path.write_bytes(f"PK-report-{index}".encode())
    ids = _publish_reports(client, task_id, paths, registered=registered)
    return task_id, paths, ids


def _download(client, task_id, ids):
    return client.get(
        f"/api/tasks/{task_id}/driver-reports/download",
        params=[("report_id", value) for value in ids],
    )


@pytest.mark.parametrize("registered", [False, True], ids=["fixed-outputs", "registered-artifacts"])
@pytest.mark.parametrize("count", [5, 101])
def test_report_bundle_matches_individual_task_downloads(tmp_path, registered, count):
    client = TestClient(create_app(tmp_path / "workspace"))
    task_id, paths, ids = _fixture(client, count=count, registered=registered)
    response = _download(client, task_id, ids)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert int(response.headers["content-length"]) == len(response.content)
    assert ".zip" in response.headers["content-disposition"]
    with ZipFile(BytesIO(response.content)) as bundle:
        assert bundle.namelist() == [f"{index:02d}_{path.name}" for index, path in enumerate(paths, start=1)]
        for name, report_id in zip(bundle.namelist(), ids, strict=True):
            individual = client.get(f"/api/tasks/{task_id}/driver-reports/{report_id}/download")
            assert individual.status_code == 200
            assert bundle.read(name) == individual.content
            assert "/" not in name and "\\" not in name


@pytest.mark.parametrize("kind", ["outside", "file-symlink", "outputs-symlink"])
def test_report_bundle_rejects_external_or_symlinked_sources_without_partial_zip(tmp_path, kind):
    client = TestClient(create_app(tmp_path / "workspace"))
    task_id = _create_task(client)
    output_dir = client.app.state.settings.tasks_dir / task_id / "outputs"
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.xlsx"
    secret.write_bytes(b"EXTERNAL_SECRET_NOT_FOR_DOWNLOAD")
    if kind == "outputs-symlink":
        output_dir.parent.mkdir(parents=True, exist_ok=True)
        output_dir.symlink_to(outside, target_is_directory=True)
        paths = [output_dir / secret.name]
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        safe = output_dir / "safe.xlsx"
        safe.write_bytes(b"SAFE_REPORT")
        if kind == "file-symlink":
            link = output_dir / "linked.xlsx"
            link.symlink_to(secret)
            paths = [safe, link]
        else:
            paths = [safe, secret]
    ids = _publish_reports(client, task_id, paths)
    response = _download(client, task_id, ids)
    assert response.status_code == 404
    assert "application/zip" not in response.headers["content-type"]
    assert b"SAFE_REPORT" not in response.content
    assert b"EXTERNAL_SECRET" not in response.content


def test_report_bundle_rejects_other_task_unknown_duplicate_and_path_ids(tmp_path):
    client = TestClient(create_app(tmp_path / "workspace"))
    first, _paths, ids = _fixture(client)
    _second, _other_paths, other_ids = _fixture(client)
    for selection in ([ids[0], other_ids[0]], [ids[0], "f" * 24]):
        response = _download(client, first, selection)
        assert response.status_code == 404
        assert "application/zip" not in response.headers["content-type"]
    for selection in ([ids[0], ids[0]], ["../../outside.xlsx"], []):
        assert _download(client, first, selection).status_code == 422


def test_report_bundle_closes_prior_snapshots_if_later_report_changes(tmp_path, monkeypatch):
    from marvis.routers import reports

    client = TestClient(create_app(tmp_path / "workspace"))
    task_id, paths, ids = _fixture(client, registered=True)
    original = reports._driver_report_snapshot
    retained = []

    def snapshot(request, selected_task, artifact):
        if artifact.report_id == ids[1]:
            paths[1].write_bytes(b"CHANGED_AFTER_REPORT_SELECTION")
        result = original(request, selected_task, artifact)
        retained.append(result.stream)
        return result

    monkeypatch.setattr(reports, "_driver_report_snapshot", snapshot)
    response = _download(client, task_id, ids)
    assert response.status_code == 409
    assert len(retained) == 1 and retained[0].closed
    assert "application/zip" not in response.headers["content-type"]
    assert b"PK-report-0" not in response.content
    assert b"CHANGED_AFTER_REPORT_SELECTION" not in response.content


def test_report_bundle_obeys_newer_report_attempt_freshness_barrier(tmp_path):
    client = TestClient(create_app(tmp_path / "workspace"))
    task_id, _paths, ids = _fixture(client)
    repo = client.app.state.plan_repo
    plan = repo.list_plans_for_task(task_id)[-1]
    step = plan.steps[0]
    step.status = StepStatus.FAILED
    repo.update_step(step)
    assert _download(client, task_id, ids).status_code == 404
