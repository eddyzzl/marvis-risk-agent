"""Actual reviewed HTTP calibration and semantic agreement, no automatic mutation."""
# ruff: noqa: F811 - pytest fixture imports are intentional

import json

import pytest

from tests.test_model_diagnostic_workflows import model_scenario  # noqa: F401
from tests.test_reviewed_calibration import request_for
from marvis.repositories.modeling import ModelingRepository


def post(scenario, body):
    return scenario[0].post(f"/api/tasks/{scenario[1]}/agent/messages", json=body)


def plans(scenario):
    response = scenario[0].get(f"/api/tasks/{scenario[1]}/plans")
    assert response.status_code == 200, response.text
    return response.json()["plans"]


def text(scenario, method="sigmoid", mode="separate"):
    return (f"执行模型校准；实验：{scenario[4]['experiment_id']}；数据：{scenario[3].id}；标签列：y；标签编码：1坏0好；"
            "标签性质：观察；标签来源：合成观察结果；缺失标签：拒绝；输入空间：模型特征；数据来源：合成校准数据；分区列：split；"
            f"拟合分区：test；评估方式：{'分离样本' if mode == 'separate' else '拟合样本'}；评估分区：{'oot' if mode == 'separate' else '无'}；"
            f"方法：{method}；最小样本量：15；分箱数：5；评分口径：模型输出为1坏概率；"
            "独立性声明：校准不证明模型独立性；更新声明：更新现有模型，PMML不变")


class CalibrationLLM:
    def __init__(self, reviewer="model_calibration"):
        self.reviewer, self.calls = reviewer, []

    def complete(self, **kwargs):
        caller = kwargs["caller"]
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        return json.dumps({"intent": self.reviewer if caller.endswith("reviewer") else "model_calibration",
            "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"], "reason": "合成验收：明确请求校准并声明范围",
            "confidence": "high", "is_question": False, "is_conditional": False, "requests_change": False,
            "withholds_action": False}, ensure_ascii=False)


def start_and_confirm(scenario, plan):
    response = post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                               **plan["confirmation_snapshot"]})
    assert response.status_code == 202, response.text
    plan = plans(scenario)[0]
    assert plan["status"] == "awaiting_confirm" and not scenario[5]
    step = plan["steps"][0]
    body = {"content": "确认拟合与评估范围并更新模型校准", "ui_action": "confirm_gate", "expected_plan_id": plan["id"],
            "expected_step_id": step["id"], **step["confirmation_snapshot"]}
    response = post(scenario, body)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(scenario[5]) == 1 and scenario[5][0][0] == "modeling.calibrate_model"
    assert post(scenario, body).status_code == 409 and len(scenario[5]) == 1
    return response


@pytest.mark.parametrize("model_scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("method,mode,natural", [("sigmoid", "separate", False), ("isotonic", "fit_sample", True)])
def test_review_confirmation_actual_update(model_scenario, method, mode, natural, monkeypatch):
    scenario = model_scenario
    llm = CalibrationLLM()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    request = request_for(scenario[3], scenario[4], method=method, evaluation_mode=mode,
                          evaluation_values=["oot"] if mode == "separate" else [])
    response = post(scenario, {"content": text(scenario, method, mode)} if natural else {
        "content": "发起模型校准", "calibration_request": request.model_dump()})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "reviewed_model_calibration" and not scenario[5]
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 3 and "PMML" in overview["content"]
    repo = ModelingRepository(scenario[0].app.state.settings.db_path)
    assert not repo.get_model_artifact(scenario[4]["artifact_id"]).params.get("calibration")
    response = start_and_confirm(scenario, plan)
    artifact = repo.get_model_artifact(scenario[4]["artifact_id"])
    assert artifact.params["calibration"]["pmml_includes_calibration"] is False
    result = next(m for m in response.json()["messages"] if any(t.get("title") == "校准结果" for t in m["metadata"].get("tables", [])))
    assert "不证明" in result["content"]
    curve = next(t for t in result["metadata"]["tables"] if t["title"] == "校准评估分箱")
    assert all(isinstance(row[3], float) and isinstance(row[4], float) for row in curve["rows"])
    if not natural:
        assert not llm.calls


@pytest.mark.parametrize("extra", [{"selection": []}, {"business_objective": None}, {"content": "不要执行校准"}])
def test_mixed_request_is_rejected(model_scenario, extra):
    response = post(model_scenario, {"content": "发起模型校准", "calibration_request": request_for(model_scenario[3], model_scenario[4]).model_dump(), **extra})
    assert response.status_code == 422, response.text
    assert not plans(model_scenario) and not model_scenario[5]


@pytest.mark.parametrize("model_scenario", ["agent"], indirect=True)
def test_semantic_disagreement_cannot_publish(model_scenario, monkeypatch):
    llm = CalibrationLLM("none")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    result = post(model_scenario, {"content": text(model_scenario)})
    assert result.status_code == 202 and result.json()["status"] == "clarification_required", result.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not plans(model_scenario) and not model_scenario[5]


@pytest.mark.parametrize("change", ["missing", "question", "negation", "duplicate"])
def test_natural_incomplete_or_nonaction_never_publishes(model_scenario, change, monkeypatch):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: None)
    value = text(model_scenario)
    value = {"missing": value.replace("；更新声明：更新现有模型，PMML不变", ""),
             "question": "如何" + value + "？", "negation": "不要" + value,
             "duplicate": value + "；方法：isotonic"}[change]
    response = post(model_scenario, {"content": value})
    assert response.status_code == 202, response.text
    assert not plans(model_scenario) and not model_scenario[5]


@pytest.mark.parametrize("damage", ["workspace", "source", "withheld"])
def test_changed_sources_or_withheld_confirmation_cannot_update(model_scenario, damage):
    from marvis.data.workspace import DataWorkspaceDraft
    from marvis.repositories.data_workspace import DataWorkspaceRepository
    scenario = model_scenario
    req = request_for(scenario[3], scenario[4]).model_dump()
    response = post(scenario, {"content": "发起模型校准", "calibration_request": req})
    assert response.status_code == 202, response.text
    plan = plans(scenario)[0]
    response = post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"], **plan["confirmation_snapshot"]})
    assert response.status_code == 202
    plan = plans(scenario)[0]
    step = plan["steps"][0]
    assert plan["status"] == "awaiting_confirm" and not scenario[5]
    settings = scenario[0].app.state.settings
    if damage == "workspace":
        DataWorkspaceRepository(settings.db_path).save(scenario[1], DataWorkspaceDraft(page="history"), expected_revision=0)
    elif damage == "source":
        scenario[2].resolve_path(scenario[3].id).write_bytes(b"changed calibration source")
    response = post(scenario, {"content": "暂不确认，请不要执行" if damage == "withheld" else "确认模型校准",
        "ui_action": "confirm_gate", "expected_plan_id": plan["id"], "expected_step_id": step["id"], **step["confirmation_snapshot"]})
    assert response.status_code in {202, 409, 422}, response.text
    assert plans(scenario)[0]["status"] != "done"
    assert not ModelingRepository(settings.db_path).get_model_artifact(scenario[4]["artifact_id"]).params.get("calibration")
    if damage == "withheld":
        assert not scenario[5]
