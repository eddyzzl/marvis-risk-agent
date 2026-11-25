"""Real HTTP review -> confirmation -> ToolRunner, with synthetic intent only."""
# ruff: noqa: F811 - imported fixture is intentional

import copy
import json

import pytest
from fastapi.testclient import TestClient

from marvis.app import create_app
from marvis.db_schema import connect
from marvis.plugins.runner import ToolRunner
from tests.test_reviewed_bad_definition import source  # noqa: F401


@pytest.fixture
def scenario(source, monkeypatch, request):
    _, registry, settings, task, dataset, repo, req, output = source
    with connect(settings.db_path) as conn:
        conn.execute("UPDATE tasks SET task_type='data_join', run_mode=? WHERE id=?", (getattr(request, "param", "manual"), task.id))
        conn.execute("UPDATE plans SET status='done' WHERE id='plan-1'")
    client, calls = TestClient(create_app(settings.workspace)), []
    invoke = ToolRunner.invoke

    def tracked(self, ref, inputs, **kwargs):
        calls.append((ref.label(), copy.deepcopy(inputs)))
        return invoke(self, ref, inputs, **kwargs)

    monkeypatch.setattr(ToolRunner, "invoke", tracked)
    return client, task.id, registry, dataset, req, calls, output


class SuggestionLLM:
    def __init__(self, reviewer="bad_definition_suggestion"):
        self.reviewer, self.calls = reviewer, []

    def complete(self, **kwargs):
        caller = kwargs["caller"]
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        return json.dumps({"intent": self.reviewer if caller.endswith("reviewer") else "bad_definition_suggestion",
            "evidence_quote": json.loads(kwargs["user_prompt"])["instruction"], "reason": "合成测试：明确请求候选建议",
            "confidence": "high", "is_question": False, "is_conditional": False, "requests_change": False,
            "withholds_action": False}, ensure_ascii=False)


def text(scenario):
    r = scenario[4]
    return (f"生成坏定义建议；来源计划：{r.source_plan_id}；来源步骤：{r.source_step_id}；输出版本：{r.source_output_ref}；"
            "账龄列：mob；候选账龄：2；回滚阈值：0.4；最小转移样本量：2；账龄来源：合成数据从放款起算；"
            "状态语义：首桶为好，其余为逾期且从轻到重；用途声明：仅供建议，采用另行确认")


def post(scenario, body):
    return scenario[0].post(f"/api/tasks/{scenario[1]}/agent/messages", json=body)


def plans(scenario):
    response = scenario[0].get(f"/api/tasks/{scenario[1]}/plans")
    assert response.status_code == 200, response.text
    return [p for p in response.json()["plans"] if p["id"] != "plan-1"]


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("natural", [False, True])
def test_review_then_confirm_suggestion_without_adoption(scenario, natural, monkeypatch):
    llm = SuggestionLLM()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    source_bytes = scenario[2].resolve_path(scenario[3].id).read_bytes()
    response = post(scenario, {"content": text(scenario)} if natural else {
        "content": "发起坏定义建议", "bad_definition_request": scenario[4].model_dump()})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "reviewed_bad_definition" and not scenario[5]
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert len(overview["metadata"]["tables"]) == 4
    response = post(scenario, {"content": "开始执行当前计划", "ui_action": "start_plan", "expected_plan_id": plan["id"],
                               **plan["confirmation_snapshot"]})
    assert response.status_code == 202, response.text
    plan = plans(scenario)[0]
    assert plan["status"] == "awaiting_confirm" and not scenario[5]
    step = plan["steps"][0]
    body = {"content": "确认仅生成候选建议", "ui_action": "confirm_gate", "expected_plan_id": plan["id"],
            "expected_step_id": step["id"], **step["confirmation_snapshot"]}
    response = post(scenario, body)
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(scenario[5]) == 1 and scenario[5][0][0] == "labeling.suggest_bad_definition"
    assert post(scenario, body).status_code == 409 and len(scenario[5]) == 1
    assert source_bytes == scenario[2].resolve_path(scenario[3].id).read_bytes()
    messages = response.json()["messages"]
    assert any("M2" in m["content"] and "未采用" in m["content"] for m in messages)
    if not natural:
        assert not llm.calls


@pytest.mark.parametrize("extra", [{"selection": []}, {"business_objective": None},
    {"content": "不要生成坏定义建议"}, {"content": "生成坏定义建议；不要生成"}])
def test_mixed_controls_rejected(scenario, extra):
    response = post(scenario, {"content": "生成坏定义建议", "bad_definition_request": scenario[4].model_dump(), **extra})
    assert response.status_code == 422, response.text
    assert not scenario[5] and not plans(scenario)


@pytest.mark.parametrize("content", ["不要生成坏定义建议", "如何生成坏定义建议？", "生成坏定义建议"])
def test_negative_question_and_missing_scope_never_execute(scenario, content):
    response = post(scenario, {"content": content})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "clarification_required"
    assert not scenario[5] and not plans(scenario)


@pytest.mark.parametrize("scenario", ["agent"], indirect=True)
def test_two_pass_disagreement_never_creates_plan(scenario, monkeypatch):
    llm = SuggestionLLM(reviewer="none")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **k: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **k: llm)
    response = post(scenario, {"content": text(scenario)})
    assert response.status_code == 202, response.text
    assert not scenario[5] and not plans(scenario)


def test_source_change_during_review_publication_does_not_create_plan(scenario, monkeypatch):
    import marvis.agent.turn_handlers.bad_definition as handler
    original = handler.prepare_bad_definition
    reads = []

    def changed(*args):
        reads.append(True)
        if len(reads) == 2:
            scenario[2].resolve_path(scenario[3].id).write_bytes(b"changed before review publication")
        return original(*args)

    monkeypatch.setattr(handler, "prepare_bad_definition", changed)
    response = post(scenario, {"content": "发起坏定义建议", "bad_definition_request": scenario[4].model_dump()})
    assert response.status_code == 409, response.text
    assert not scenario[5] and not plans(scenario)
