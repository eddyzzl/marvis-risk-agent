"""Reviewed source -> fixed native Plan -> human gate -> protected account detail."""

from copy import deepcopy
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from marvis.app import create_app
from marvis.data.workspace import DataWorkspaceDraft
from marvis.orchestrator.contracts import PlanStatus
from marvis.orchestrator.templates import get_template
from marvis.packs.strategy.post_loan_tools import tool_post_loan_early_warning
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.risk_context.post_loan_review import (
    PostLoanAssessmentRequest, _registry, prepare_post_loan_assessment, validate_post_loan_review,
)
from tests.test_post_loan_early_warning import example
from tests.test_post_loan_limits import _declaration, _frame


def scenario(tmp_path, operation, *, run_mode="manual"):
    app = create_app(tmp_path / "workspace")
    client = TestClient(app)
    source = tmp_path / "workspace" / "inputs"
    source.mkdir()
    frame, declaration = example() if operation == "early_warning" else (_frame(), _declaration())
    if operation == "limit_adjustment":
        for col in ("line", "drawn"):
            frame[col] = frame[col].map(str)
    path = source / "synthetic.parquet"
    frame.to_parquet(path, index=False)
    response = client.post("/api/tasks", json={"model_name": "Servicing", "validator": "qa",
        "task_type": "strategy", "run_mode": run_mode, "source_dir": str(source)})
    assert response.status_code == 200, response.text
    task_id = response.json()["id"]
    settings = app.state.settings
    registry = _registry(settings)
    ds = registry.register_from_upload(task_id, path, role="sample")
    request = PostLoanAssessmentRequest(operation=operation, declaration=declaration, workspace_revision=0,
                                        dataset_id=ds.id, content_hash=ds.content_hash)
    prepared = prepare_post_loan_assessment(settings, task_id, request)
    return client, settings, task_id, ds, prepared


def gated(client, task_id, prepared):
    state = client.app.state
    plan = state.planner.from_template(get_template(prepared["template_id"]), prepared["slots"], task_id)
    assert not state.plan_validator.validate(plan)
    plan.status = PlanStatus.VALIDATED
    state.plan_repo.create_plan(plan)
    url = f"/api/plans/{plan.id}"
    snapshot = client.get(url).json()["plan"]["confirmation_snapshot"]
    response = client.post(url + "/confirm", json=snapshot)
    assert response.status_code == 200, response.text
    response = client.post(url + "/run")
    assert response.status_code == 202, response.text
    read = client.get(url).json()["plan"]
    assert read["status"] == "awaiting_confirm", read
    return url, read["steps"][0]


@pytest.mark.parametrize("operation", ["early_warning", "limit_adjustment"])
def test_native_servicing_output_protects_account_rows(tmp_path, operation):
    client, settings, task, ds, prepared = scenario(tmp_path, operation)
    url, step = gated(client, task, prepared)
    response = client.post(url + f"/steps/{step['id']}/decisions", json={
        "decision": "approve", "reason": "Reviewed source and declaration", **step["confirmation_snapshot"],
    })
    assert response.status_code == 202, response.text
    plan = client.get(url).json()["plan"]
    assert plan["status"] == "done", plan
    output = client.app.state.plan_repo.load_step_output(step["id"])
    assert "rows" not in output and output["summary"]["evaluation_independence"] == "not_established"
    response = client.get(output["download_url"])
    assert response.status_code == 200, response.text
    doc = response.json()
    assert len(doc["rows"]) == output["row_count"] > 0
    assert doc["provenance"]["dataset_content_hash"] == ds.content_hash
    assert doc["counts"] == output["counts"]
    assert client.get(output["download_url"].replace(task, "unknown-task")).status_code in (403, 404)
    assert DataWorkspaceRepository(settings.db_path).get_or_default(task).revision == 0


def test_review_rejects_forged_changed_and_unconfirmed_sources(tmp_path):
    _, settings, task, ds, prepared = scenario(tmp_path, "early_warning")
    review = prepared["slots"]["post_loan_review"]
    changed = deepcopy(review)
    changed["request"]["declaration"]["threshold"] = 0
    with pytest.raises(ValueError, match="review_invalid"):
        validate_post_loan_review(settings, task, changed)
    with pytest.raises(ValueError, match="dispatch_required"):
        tool_post_loan_early_warning(prepared["slots"], SimpleNamespace(workspace=settings.workspace, task_id=task))
    DataWorkspaceRepository(settings.db_path).save(task, DataWorkspaceDraft(page="history"), expected_revision=0)
    with pytest.raises(ValueError, match="workspace_changed"):
        validate_post_loan_review(settings, task, review)
    assert not TaskArtifactRepository(settings.db_path).list_for_task(task)


def test_recorded_temporal_lineage_blocks_a_backdated_warning(tmp_path):
    from marvis.settings import build_settings
    from tests.test_fitted_input_time import scenario as asof_scenario

    earlier = "2026-01-01T00:00:00Z"
    _, registry, _, joined, _ = asof_scenario(tmp_path, decision_extra={"at": [earlier] * 40})
    _, declaration = example()
    declaration.pop("evaluation")
    declaration.update(account_col="subject", observation_at_col="at", known_at_col="decision", score_col="asof__amount")
    declaration["rules"][0]["condition"]["field"] = "x"
    request = PostLoanAssessmentRequest(operation="early_warning", declaration=declaration, workspace_revision=0,
                                        dataset_id=joined.dataset.id, content_hash=joined.dataset.content_hash)
    before = registry.get(joined.dataset.id)
    with pytest.raises(ValueError, match="recorded_input_after_observation"):
        prepare_post_loan_assessment(build_settings(tmp_path / "workspace"), "task-feature", request)
    assert registry.get(joined.dataset.id) == before


def test_registration_failure_rolls_back_private_file_and_artifact(tmp_path, monkeypatch):
    from marvis.artifacts import ArtifactUnitOfWork
    from marvis.packs.strategy import post_loan_tools
    from marvis.packs.strategy.post_loan_warning import assess_early_warnings
    from marvis.risk_context.post_loan_review import authenticated_assessment

    _, settings, task, _, prepared = scenario(tmp_path, "early_warning")
    slots = prepared["slots"]
    request, frame, binding = authenticated_assessment(settings, task, slots["post_loan_review"])
    result = assess_early_warnings(frame, request.declaration)
    # Exercise publication failure after promotion. Native invocation checks are covered separately.
    monkeypatch.setattr(post_loan_tools, "_require_step", lambda *args: None)
    promote = ArtifactUnitOfWork.promote_all
    def fail_after_promote(uow):
        promote(uow)
        raise OSError("injected failure after promotion")
    monkeypatch.setattr(ArtifactUnitOfWork, "promote_all", fail_after_promote)
    with pytest.raises(OSError, match="after promotion"):
        post_loan_tools._publish(settings, SimpleNamespace(task_id=task), slots, request.operation, request, binding, result)
    assert not list((settings.tasks_dir / task / "post_loan").rglob("*.json"))
    assert TaskArtifactRepository(settings.db_path).list_for_task(task) == []
