"""Typed user request -> review -> gate -> real ToolRunner -> result message."""

import copy

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.data.workspace import DataWorkspaceDraft
from marvis.plugins.runner import ToolRunner
from marvis.repositories.data_workspace import DataWorkspaceRepository
from marvis.repositories.datasets import DatasetRepository
from tests.test_reviewed_preprocessing import TRANSFORMS, request_for


@pytest.fixture
def scenario(tmp_path, monkeypatch, request):
    task_type, mode = getattr(request, "param", ("feature_analysis", "manual"))
    client = TestClient(create_app(tmp_path / "workspace"))
    source = tmp_path / "workspace" / "source"
    source.mkdir()
    path = source / "preprocessing.csv"
    pd.DataFrame({"x": [1., 2., np.nan, 4., 5., 6., 7., 8., 1000., np.nan],
                  "cat": ["a", "b", "a", "b", "a", "b", "a", "b", "unseen", None],
                  "y": [0, 1] * 5, "split": ["train"] * 8 + ["oot"] * 2}).to_csv(path, index=False)
    created = client.post("/api/tasks", json={"model_name": "预处理合成验收", "validator": "qa",
        "source_dir": str(source), "task_type": task_type, "run_mode": mode, "target_col": "y"})
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    settings = client.app.state.settings
    registry = DatasetRegistry(DatasetRepository(settings.db_path), DataBackend(settings.datasets_dir), settings.datasets_dir)
    dataset = registry.register_from_upload(task_id, path, role="sample")
    calls = []
    original = ToolRunner.invoke
    def invoke(self, ref, inputs, **kwargs):
        calls.append((ref.label(), copy.deepcopy(inputs)))
        return original(self, ref, inputs, **kwargs)
    monkeypatch.setattr(ToolRunner, "invoke", invoke)
    def forbidden(*args, **kwargs):
        raise AssertionError("Typed review must not resolve an LLM")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", forbidden)
    return client, task_id, registry, dataset, calls


def post(scenario, body):
    client, task_id, *_ = scenario
    return client.post(f"/api/tasks/{task_id}/agent/messages", json=body)


def plans(scenario):
    client, task_id, *_ = scenario
    response = client.get(f"/api/tasks/{task_id}/plans")
    assert response.status_code == 200, response.text
    return response.json()["plans"]


def review(scenario, transform):
    response = post(scenario, {"content": "发起预处理审阅", "feature_preprocessing_request":
                              request_for(scenario[3], transform).model_dump(exclude_none=True)})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "feature_preprocessing_" + transform["operation"]
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 3
    assert not scenario[4]
    return plan


def start(scenario, plan):
    response = post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                              **plan["confirmation_snapshot"]})
    assert response.status_code == 202, response.text
    actual = plans(scenario)[0]
    assert actual["status"] == "awaiting_confirm", actual
    assert not scenario[4]
    return actual


def confirm(scenario, plan, **overrides):
    step = plan["steps"][0]
    return post(scenario, {"content": "确认拟合口径与参数", "ui_action": "confirm_gate", "expected_plan_id": plan["id"],
                          "expected_step_id": step["id"], **step["confirmation_snapshot"], **overrides})


@pytest.mark.parametrize("transform", TRANSFORMS, ids=lambda t: t["operation"])
def test_all_six_typed_reviews_execute_once_after_confirm(scenario, transform):
    client, task_id, registry, dataset, calls = scenario
    plan = start(scenario, review(scenario, transform))
    response = confirm(scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(calls) == 1 and calls[0][0] == "feature." + transform["operation"]
    assert len(registry.list_for_task(task_id)) == 2
    output = client.app.state.plan_repo.load_step_output(plan["steps"][0]["id"])
    assert output["preprocessing_context"]["request"]["content_hash"] == dataset.content_hash
    assert any(m["metadata"].get("tables") and m["metadata"]["tables"][0]["title"] == "预处理结果"
               for m in response.json()["messages"])
    duplicate = confirm(scenario, plan)
    assert duplicate.status_code == 409, duplicate.text
    assert len(calls) == 1 and len(registry.list_for_task(task_id)) == 2


@pytest.mark.parametrize("scenario", [("data_join", "agent"), ("modeling", "agent"), ("feature_analysis", "agent")], indirect=True)
def test_typed_request_in_agent_mode_needs_no_llm_and_waits_for_confirmation(scenario):
    plan = start(scenario, review(scenario, TRANSFORMS[3]))
    response = confirm(scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text


@pytest.mark.parametrize("damage", ["stale_confirmation", "workspace", "source", "withheld"])
def test_rejected_or_changed_confirmation_publishes_no_dataset(scenario, damage):
    client, task_id, registry, dataset, calls = scenario
    plan = start(scenario, review(scenario, TRANSFORMS[3]))
    overrides = {}
    if damage == "stale_confirmation":
        overrides["expected_plan_revision"] = -1
    elif damage == "workspace":
        DataWorkspaceRepository(client.app.state.settings.db_path).save(task_id, DataWorkspaceDraft(page="history"), expected_revision=0)
    elif damage == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    else:
        overrides["content"] = "暂不确认，请先不要执行"
    response = confirm(scenario, plan, **overrides)
    assert response.status_code in {202, 409, 422}, response.text
    assert len(registry.list_for_task(task_id)) == 1
    if damage in {"stale_confirmation", "withheld"}:
        assert not calls
    assert plans(scenario)[0]["status"] != "done"


@pytest.mark.parametrize("extra", [{"selection": []}, {"business_objective": None}, {"content": "不要执行预处理"}])
def test_mixed_or_withheld_intake_creates_no_plan(scenario, extra):
    response = post(scenario, {"content": "发起预处理", "feature_preprocessing_request":
                              request_for(scenario[3], TRANSFORMS[3]).model_dump(exclude_none=True), **extra})
    assert response.status_code == 422, response.text
    assert not plans(scenario) and not scenario[4]
