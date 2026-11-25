"""Bounded Chinese intake and independent semantic authorization, real tools."""
# ruff: noqa: F811 - imported pytest fixture is injected by argument name

import json

import pytest

from tests.test_preprocessing_workflows import scenario, post, plans, start, confirm  # noqa: F401
from tests.test_reviewed_preprocessing import TRANSFORMS


COMMANDS = {
    "woe_encode": "执行数值WOE编码；特征：x；方法：equal_frequency；最多分箱：3；标签列：y；标签编码：1坏0好；标签性质：观察；标签来源：合成观察标签；缺失标签：拒绝",
    "woe_encode_categorical": "执行类别WOE编码；特征：cat；最小类别频数：1；平滑系数：0.5；标签列：y；标签编码：1坏0好；标签性质：观察；标签来源：合成观察标签；缺失标签：拒绝",
    "onehot_encode": "执行One-hot编码；特征：cat；最多类别：5",
    "normalize": "执行标准化；特征：x；方法：minmax；输出范围：0、1",
    "impute_missing": "执行缺失填补；特征：x；填补策略：median；缺失指示列：是",
    "cap_outliers": "执行异常值截尾；特征：x；方法：quantile；下分位点：0.1；上分位点：0.9",
}


def text(operation):
    return COMMANDS[operation] + "；数据：preprocessing.csv；拟合范围：训练；分区列：split；训练分区：train；评估分区：oot"


class PreprocessingLLM:
    def __init__(self, reviewer="feature_preprocessing"):
        self.calls, self.reviewer = [], reviewer

    def complete(self, **kwargs):
        caller = kwargs["caller"]
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        instruction = json.loads(kwargs["user_prompt"])["instruction"]
        return json.dumps({"intent": self.reviewer if caller.endswith("reviewer") else "feature_preprocessing",
            "evidence_quote": instruction, "reason": "合成验收：明确的可回放预处理请求", "confidence": "high",
            "is_question": False, "is_conditional": False, "requests_change": False, "withholds_action": False}, ensure_ascii=False)


@pytest.mark.parametrize("transform", TRANSFORMS, ids=lambda t: t["operation"])
def test_six_natural_requests_reach_exact_confirmed_tool(scenario, transform, monkeypatch):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: None)
    response = post(scenario, {"content": text(transform["operation"])})
    assert response.status_code == 202, response.text
    assert response.json().get("status") != "clarification_required", response.text
    plan = plans(scenario)[0]
    assert plan["template_id"] == "feature_preprocessing_" + transform["operation"]
    assert not scenario[4]
    response = confirm(scenario, start(scenario, plan))
    assert response.status_code == 202, response.text
    assert plans(scenario)[0]["status"] == "done", response.text
    assert len(scenario[4]) == 1 and scenario[4][0][0] == "feature." + transform["operation"]


@pytest.mark.parametrize("scenario", [("data_join", "agent"), ("modeling", "agent"), ("feature_analysis", "agent")], indirect=True)
@pytest.mark.parametrize("reviewer", ["feature_preprocessing", "none"])
def test_agent_preprocessing_needs_independent_two_pass_agreement(scenario, monkeypatch, reviewer):
    llm = PreprocessingLLM(reviewer)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *args, **kwargs: llm)
    response = post(scenario, {"content": text("normalize")})
    assert response.status_code == 202, response.text
    assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]
    assert not scenario[4]
    if reviewer == "none":
        assert not plans(scenario) and response.json()["status"] == "clarification_required"
    else:
        plan = plans(scenario)[0]
        assert plan["template_id"] == "feature_preprocessing_normalize"
        response = confirm(scenario, start(scenario, plan))
        assert response.status_code == 202 and plans(scenario)[0]["status"] == "done", response.text
        assert llm.calls == ["semantic_intent_router", "semantic_intent_reviewer"]


@pytest.mark.parametrize("utterance", [
    "执行标准化", "不要执行标准化", "请解释标准化", "如何执行标准化？", "假设执行标准化", '引用：“执行标准化”',
    text("normalize").replace("；训练分区：train", ""),
    text("normalize") + "；方法：zscore",
    text("woe_encode").replace("；标签性质：观察", ""),
    text("woe_encode").replace("标签性质：观察", "标签性质：推断"),
])
def test_missing_ambiguous_or_nonaction_requests_make_no_plan(scenario, monkeypatch, utterance):
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *args, **kwargs: None)
    response = post(scenario, {"content": utterance})
    assert response.status_code == 202, response.text
    assert not plans(scenario) and not scenario[4]
