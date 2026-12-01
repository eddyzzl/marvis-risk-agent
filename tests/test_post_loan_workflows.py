"""Ordinary servicing intake must review, gate, and deliver only task-owned rows."""
import json

import pytest

from tests.test_post_loan_reviewed_tools import scenario
from tests.test_preprocessing_workflows import confirm, plans, post, start


def command(op, dataset):
    if op == "early_warning":
        return (f"发起贷后预警；数据：{dataset}；账户字段：account；观察时间列：as_of；可知时间列：known_at；"
                "时点依据：snapshot；分数列：score；评分来源：external sample；分数方向：高分高风险；"
                "阈值：80；行为规则：missed-payments|missed >= 2")
    return (f"发起额度调整测算；数据：{dataset}；账户字段：account；观察时间列：observation；可知时间列：available；"
            "时点依据：snapshot；观察时点：2026-07-01T00:00:00Z；币种列：ccy；当前额度列：line；已用余额列：drawn；"
            "金额单位：主单位；余额下限处理：以已用余额为下限；币种定义：CNY|2|schedule；币种定义：JPY|0|schedule；"
            "调额规则：raise|CNY|grade >= 7|20000")


class ServicingLLM:
    def __init__(self, authorize=True):
        self.calls = []
        self.authorize = authorize

    def complete(self, *, caller, user_prompt, **kwargs):
        assert caller in {"semantic_intent_router", "semantic_intent_reviewer"}
        self.calls.append(caller)
        return json.dumps({
            "intent": "post_loan" if self.authorize or caller.endswith("router") else "none",
            "evidence_quote": json.loads(user_prompt)["instruction"], "reason": "明确要求测算", "confidence": "high",
            "is_question": False, "is_conditional": False, "requests_change": False, "withholds_action": False,
        })


@pytest.mark.parametrize("op", ["early_warning", "limit_adjustment"])
@pytest.mark.parametrize("entry", ["typed", "natural"])
def test_servicing_intake_delivers_reviewed_outputs(tmp_path, monkeypatch, op, entry):
    client, settings, task_id, dataset, prepared = scenario(tmp_path, op, run_mode="agent" if entry == "natural" else "manual")
    context = (client, task_id, None, dataset, [])
    llm = ServicingLLM()
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **kw: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **kw: llm)
    text = command(op, dataset.id)
    body = ({"content": text.split("；", 1)[0], "post_loan_request": prepared["slots"]["post_loan_review"]["request"]}
            if entry == "typed" else {"content": text})
    response = post(context, body)
    assert response.status_code == 202, response.text
    assert len(plans(context)) == 1, response.text
    assert llm.calls == ([] if entry == "typed" else ["semantic_intent_router", "semantic_intent_reviewer"])
    overview = next(m for m in response.json()["messages"] if m["metadata"].get("kind") == "plan_overview")
    assert dataset.content_hash in json.dumps(overview["metadata"]["tables"])
    plan = start(context, plans(context)[0])
    response = confirm(context, plan, content="确认执行")
    assert response.status_code == 202, response.text
    assert plans(context)[0]["status"] == "done", response.text
    done = next(m["metadata"] for m in response.json()["messages"] if m["metadata"].get("post_loan_downloads"))
    titles = [t["title"] for t in done["tables"]]
    assert ("贷后预警结果" if op == "early_warning" else "额度调整测算") in titles
    handle, = done["post_loan_downloads"]
    doc = client.get(handle["download_url"]).json()
    assert doc["operation"] == op and doc["rows"] and doc["provenance"]["dataset_content_hash"] == dataset.content_hash
    assert confirm(context, plan, content="确认执行").status_code == 409


@pytest.mark.parametrize("reason", ["withheld", "mixed", "mismatch", "disagreement", "incomplete"])
def test_unapproved_servicing_input_cannot_create_plan(tmp_path, monkeypatch, reason):
    client, _, task_id, dataset, prepared = scenario(tmp_path, "early_warning", run_mode="agent")
    context = (client, task_id, None, dataset, [])
    llm = ServicingLLM(authorize=False)
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda *a, **kw: llm)
    monkeypatch.setattr("marvis.agent.validation_app_service.driver_llm_client", lambda *a, **kw: llm)
    body = {"content": "发起贷后预警", "post_loan_request": prepared["slots"]["post_loan_review"]["request"]}
    if reason == "withheld":
        body["content"] = "不要发起贷后预警"
    elif reason == "mixed":
        body["selection"] = []
    elif reason == "mismatch":
        body["content"] = "发起额度调整测算"
    elif reason == "incomplete":
        del body["post_loan_request"]["declaration"]["score_source"]
    else:
        body = {"content": command("early_warning", dataset.id)}
    response = post(context, body)
    assert response.status_code in {202, 422}, response.text
    assert not plans(context)
