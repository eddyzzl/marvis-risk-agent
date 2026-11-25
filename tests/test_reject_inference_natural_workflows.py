"""Bounded commands require independent semantic agreement before any execution."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name

import json

import pytest

from tests.test_reject_inference_workflows import scenario, post, plans, start, confirm  # noqa: F401


def text(method="parceling"):
    fallback = "按来源顺序分配" if method == "parceling" else "全局统一概率"
    return ("执行拒绝推断；数据：reject-source.parquet；标签列：y；标签编码：1坏0好；标签性质：观察；标签来源：合成观察标签；"
            "决策列：reject_flag；通过取值：A；拒绝取值：R；决策来源：合成决策日志；分区列：split；训练分区：train；评估分区：test、oot；"
            f"方法：{method}；拒绝坏率：0.4；拒绝权重：0.5；评分方式：不使用；无评分口径：{fallback}；"
            "评估拒绝样本：排除未观察样本；推断用途：仅训练，不作为观察标签")


class RejectInferenceLLM:
    def __init__(self, reviewer="reject_inference"):
        self.reviewer, self.calls = reviewer, []

    def complete(self, **kwargs):
        caller = kwargs["caller"]
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        instruction = json.loads(kwargs["user_prompt"])["instruction"]
        return json.dumps({"intent": self.reviewer if caller.endswith("reviewer") else "reject_inference",
            "evidence_quote": instruction, "reason": "合成验收：明确请求审阅拒绝推断假设", "confidence": "high",
            "is_question": False, "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)


@pytest.mark.parametrize("scenario", ["manual", "agent"], indirect=True)
@pytest.mark.parametrize("method", ["parceling", "fuzzy_augmentation"])
def test_natural_methods_reach_review_then_confirmed_tool(scenario, method, monkeypatch):
    llm = RejectInferenceLLM()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *args, **kwargs: llm)
    response = post(scenario, {"content": text(method)})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "reviewed_reject_inference" and not scenario[4]
    response = confirm(scenario, start(scenario, plan))
    assert response.status_code == 202 and plans(scenario)[0]["status"] == "done", response.text
    assert len(scenario[4]) == 1
    from marvis.repositories.tasks import TaskRepository
    mode = TaskRepository(scenario[0].app.state.settings.db_path).get_task(scenario[1]).run_mode
    assert llm.calls == (["semantic_intent_router", "semantic_intent_reviewer"] if mode == "agent" else [])


@pytest.mark.parametrize("scenario", ["agent"], indirect=True)
def test_semantic_disagreement_does_not_make_plan(scenario, monkeypatch):
    llm = RejectInferenceLLM("none")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *args, **kwargs: llm)
    response = post(scenario, {"content": text()})
    assert response.status_code == 202 and response.json()["status"] == "clarification_required", response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not plans(scenario) and not scenario[4]


@pytest.mark.parametrize("utterance", ["执行拒绝推断", "不要执行拒绝推断", "我拒绝推断", "如何执行拒绝推断？", "假如执行拒绝推断", '引用：“执行拒绝推断”',
    text().replace("；拒绝坏率：0.4", ""), text().replace("标签性质：观察", "标签性质：推断"),
    text().replace("；推断用途：仅训练，不作为观察标签", ""), text()+"；自动部署：是"])
def test_missing_or_nonaction_natural_request_never_executes(scenario, utterance, monkeypatch):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: None)
    response = post(scenario, {"content": utterance})
    assert response.status_code == 202, response.text
    assert not plans(scenario) and not scenario[4]
