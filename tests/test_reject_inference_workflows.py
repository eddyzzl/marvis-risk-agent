"""Typed review -> explicit start -> confirmation -> actual ToolRunner and result."""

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
from tests.test_reviewed_reject_inference import request_for


@pytest.fixture
def scenario(tmp_path, monkeypatch, request):
    mode = getattr(request, "param", "manual")
    client = TestClient(create_app(tmp_path / "workspace"))
    source = tmp_path / "workspace" / "source"
    source.mkdir()
    path = source / "reject-source.parquet"
    pd.DataFrame({"x": np.arange(40) / 40, "y": [0., 1.] * 14 + [np.nan] * 12,
                  "reject_flag": ["A"] * 28 + ["R"] * 12,
                  "split": ["train"] * 20 + ["test"] * 4 + ["oot"] * 4 + ["train"] * 10 + ["oot"] * 2}).to_parquet(path, index=False)
    created = client.post("/api/tasks", json={"model_name": "拒绝推断合成验收", "validator": "qa",
        "source_dir": str(source), "task_type": "modeling", "run_mode": mode, "target_col": "y"})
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
    return scenario[0].post(f"/api/tasks/{scenario[1]}/agent/messages", json=body)


def plans(scenario):
    result = scenario[0].get(f"/api/tasks/{scenario[1]}/plans")
    assert result.status_code == 200, result.text
    return result.json()["plans"]


def review(scenario, method="parceling"):
    result = post(scenario, {"content": "发起拒绝推断，先审阅假设", "reject_inference_request":
                            request_for(scenario[3], method).model_dump(exclude_none=True)})
    assert result.status_code == 202, result.text
    assert result.json().get("status") != "clarification_required", result.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "reviewed_reject_inference"
    overview = next(m for m in result.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 3 and not scenario[4]
    return plan


def start(scenario, plan):
    result = post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                            **plan["confirmation_snapshot"]})
    assert result.status_code == 202, result.text
    plan = plans(scenario)[0]
    assert plan["status"] == "awaiting_confirm" and not scenario[4]
    return plan


def confirm(scenario, plan, **overrides):
    step = plan["steps"][0]
    return post(scenario, {"content": "确认推断假设与训练范围", "ui_action": "confirm_gate",
        "expected_plan_id": plan["id"], "expected_step_id": step["id"], **step["confirmation_snapshot"], **overrides})


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
def test_both_methods_modes_execute_once_after_confirmation(scenario, method):
    client, task_id, registry, _, calls = scenario
    plan = start(scenario, review(scenario, method))
    response = confirm(scenario, plan)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(calls) == 1 and calls[0][0] == "modeling.reject_inference"
    assert len(registry.list_for_task(task_id)) == 2
    message = next(m for m in response.json()["messages"] if any(
        t.get("title") == "拒绝推断结果" for t in m["metadata"].get("tables", [])))
    assert "原标签保持不变" in message["content"]
    assert message["metadata"].get("result_dataset")
    duplicate = confirm(scenario, plan)
    assert duplicate.status_code == 409 and len(calls) == 1
    assert DataWorkspaceRepository(client.app.state.settings.db_path).get_or_default(task_id).active_dataset_id is None


@pytest.mark.parametrize("damage", ["workspace", "source", "stale", "withheld"])
def test_invalid_confirmation_publishes_nothing(scenario, damage):
    client, task_id, registry, dataset, calls = scenario
    plan = start(scenario, review(scenario))
    overrides = {}
    if damage == "workspace":
        DataWorkspaceRepository(client.app.state.settings.db_path).save(task_id, DataWorkspaceDraft(page="history"), expected_revision=0)
    elif damage == "source":
        registry.resolve_path(dataset.id).write_bytes(b"changed")
    elif damage == "stale":
        overrides["expected_plan_revision"] = -1
    else:
        overrides["content"] = "暂不确认，请先不要执行"
    response = confirm(scenario, plan, **overrides)
    assert response.status_code in {202, 409, 422}, response.text
    assert plans(scenario)[0]["status"] != "done"
    assert len(registry.list_for_task(task_id)) == 1
    if damage in {"stale", "withheld"}:
        assert not calls


@pytest.mark.parametrize("extra", [{"selection": []}, {"business_objective": None}, {"content": "不要执行拒绝推断"},
                                  {"content": "我拒绝推断"}, {"content": "发起拒绝推断，但是我拒绝执行"}])
def test_mixed_or_withheld_request_creates_no_plan(scenario, extra):
    response = post(scenario, {"content": "发起拒绝推断", "reject_inference_request":
        request_for(scenario[3]).model_dump(exclude_none=True), **extra})
    assert response.status_code == 422, response.text
    assert not plans(scenario) and not scenario[4]


def test_source_changed_during_publication_creates_no_plan(scenario, monkeypatch):
    from marvis.agent.turn_handlers import reject_inference
    original = reject_inference.prepare_reject_inference
    calls = []
    def prepare(*args):
        calls.append(1)
        if len(calls) == 2:
            scenario[2].resolve_path(scenario[3].id).write_bytes(b"changed before publication")
        return original(*args)
    monkeypatch.setattr(reject_inference, "prepare_reject_inference", prepare)
    response = post(scenario, {"content": "发起拒绝推断", "reject_inference_request": request_for(scenario[3]).model_dump(exclude_none=True)})
    assert response.status_code in {409, 422}, response.text
    assert not plans(scenario) and not scenario[4]
