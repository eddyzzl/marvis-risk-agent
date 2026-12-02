"""Risk intake replies carry the platform question, never arbitrary prior text."""

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from marvis.agent.turn_handlers.semantic import _semantic_intent_route_contract
from marvis.app import create_app
from test_semantic_join_intent import _install_semantic_client, _intent_reply


def test_risk_intake_context_projects_only_known_business_choices():
    state = {
        "phase": "request_materials",
        "analysis_kind": "standard_vintage",
        "label_semantics": "incremental",
        "analysis_scope": "PRIVATE_SCOPE",
        "raw_sample": "PRIVATE_SAMPLE",
    }
    messages = [
        {"role": "assistant", "metadata": {"risk_analysis_intake": state}},
        {
            "role": "user",
            "metadata": {
                "risk_analysis_intake": {
                    "phase": "ready",
                    "analysis_kind": "profitability",
                }
            },
        },
    ]
    repo = SimpleNamespace(list_agent_messages=lambda task_id: messages)
    task = SimpleNamespace(id="risk", task_type="vintage")
    context, allowed, pending = _semantic_intent_route_contract(None, repo, task)
    assert context["risk_setup_phase"] == "request_materials"
    assert context["analysis_kind"] == "standard_vintage"
    assert context["label_semantics"] == "incremental"
    assert "材料" in context["pending_question"]
    assert "PRIVATE" not in json.dumps(context)
    assert "current_workflow" in allowed and pending is None
    state["label_semantics"] = "PRIVATE_UNKNOWN"
    assert "label_semantics" not in _semantic_intent_route_contract(None, repo, task)[0]
    state["analysis_kind"] = "PRIVATE_UNKNOWN"
    assert _semantic_intent_route_contract(None, repo, task)[0] == {
        "risk_setup_phase": "request_materials"
    }


@pytest.mark.parametrize("phase", ["request_materials", "await_materials"])
@pytest.mark.parametrize(("instruction", "intent", "withholds_action", "requests_change", "expected_kind"), [
    ("算了不看账龄了，改成算利润", "risk_profitability", False, False, "profitability"),
    ("算了不看账龄了，改成算利润", "risk_profitability", True, True, "profitability"),
    ("换一下，直接做终值不良吧", "risk_vtg_terminal", False, True, "vtg_terminal"),
    ("先别改成利润", "risk_profitability", True, False, "standard_vintage"),
    ("暂时不要算利润", "risk_profitability", True, False, "standard_vintage"),
    ("改成算利润，另外阈值改成 30", "risk_profitability", False, True, "standard_vintage"),
    ("改成算利润，另外阈值改成 30", "risk_profitability", False, False, "standard_vintage"),
    ("请检查材料“切换到收益测算.xlsx”", "current_workflow", False, False, "standard_vintage"),
])
def test_agent_risk_analysis_switch_respects_new_request_authorization(
    tmp_path, monkeypatch, phase, instruction, intent, withholds_action, requests_change, expected_kind,
):

    class Client:
        def __init__(self):
            self.requests = []

        def complete(self, **kwargs):
            assert kwargs["caller"] in {"semantic_intent_router", "semantic_intent_reviewer"}
            request = json.loads(kwargs["user_prompt"])
            self.requests.append(request)
            if request["instruction"] == instruction:
                assert request["current_context"]["risk_setup_phase"] == phase
                assert request["current_context"]["analysis_kind"] == "standard_vintage"
                quote = ("改成算利润" if expected_kind == "profitability" and kwargs["caller"] == "semantic_intent_reviewer"
                         else instruction)
                return _intent_reply(instruction, intent=intent, evidence_quote=quote,
                                     requests_change=requests_change, withholds_action=withholds_action)
            pending_intent = ("risk_standard_vintage"
                              if request["current_context"]["risk_setup_phase"] == "ask_goal"
                              else "current_workflow")
            return _intent_reply(request["instruction"], intent=pending_intent)

    llm = Client()
    _install_semantic_client(monkeypatch, llm)
    source = tmp_path / "workspace" / "materials"
    source.mkdir(parents=True)
    with TestClient(create_app(tmp_path / "workspace")) as client:
        created = client.post("/api/tasks", json={
            "model_name": "risk-switch", "validator": "qa", "source_dir": str(source),
            "task_type": "vintage", "run_mode": "agent",
        })
        assert created.status_code == 200, created.text
        task_id = created.json()["id"]
        url = f"/api/tasks/{task_id}/agent"
        assert client.post(url + "/start", json={}).status_code == 202
        selected = client.post(url + "/messages", json={"content": "做标准 Vintage 账龄分析"})
        assert selected.status_code == 202, selected.text
        if phase == "await_materials":
            waiting = client.post(url + "/messages", json={"content": "请检查材料是否齐全"})
            assert waiting.status_code == 202, waiting.text
        switched = client.post(url + "/messages", json={"content": instruction})
        assert switched.status_code == 202, switched.text
        last = [message for message in switched.json()["messages"] if message["role"] == "assistant"][-1]
        if withholds_action and expected_kind == "standard_vintage":
            assert last["metadata"]["semantic_diagnostics"]["failure_code"] == "semantic_intent_unsafe_decision"
        if requests_change and expected_kind == "standard_vintage":
            assert last["metadata"]["kind"] == "clarification"
            assert "单独" in last["content"]
            assert "risk_analysis_intake" not in last["metadata"]
            assert [m["content"] for m in switched.json()["messages"] if m["role"] == "user"].count(instruction) == 1
        states = [message["metadata"]["risk_analysis_intake"] for message in switched.json()["messages"]
                  if message["role"] == "assistant" and "risk_analysis_intake" in (message.get("metadata") or {})]
        assert states[-1]["analysis_kind"] == expected_kind
        if expected_kind == "profitability":
            assert states[-1]["phase"] == "request_materials"
        assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []
        assert len(llm.requests[-2:]) == 2
        assert all(request["instruction"] == instruction for request in llm.requests[-2:])


@pytest.mark.parametrize(
    "blocked_flag",
    ["withholds_action", "requests_change", "is_question", "is_conditional"],
)
def test_actual_api_intake_context_never_overrides_independent_review_flags(
    tmp_path, monkeypatch, blocked_flag
):
    class Client:
        def __init__(self):
            self.requests = []

        def complete(self, **kwargs):
            request = json.loads(kwargs["user_prompt"])
            self.requests.append((kwargs["caller"], request))
            context = request["current_context"]
            intent = (
                "risk_standard_vintage"
                if context["risk_setup_phase"] == "ask_goal"
                else "current_workflow"
            )
            overrides = {}
            if (
                context["risk_setup_phase"] != "ask_goal"
                and kwargs["caller"] == "semantic_intent_reviewer"
            ):
                overrides[blocked_flag] = True
            return _intent_reply(request["instruction"], intent=intent, **overrides)

    llm = Client()
    _install_semantic_client(monkeypatch, llm)
    source = tmp_path / "workspace" / "materials"
    source.mkdir(parents=True)
    with TestClient(create_app(tmp_path / "workspace")) as client:
        created = client.post(
            "/api/tasks",
            json={
                "model_name": "intake",
                "model_version": "v1",
                "validator": "qa",
                "source_dir": str(source),
                "task_type": "vintage",
                "run_mode": "agent",
                "target_col": "bad",
                "time_col": "cohort",
            },
        )
        assert created.status_code == 200, created.text
        task = created.json()
        url = f"/api/tasks/{task['id']}/agent"
        assert client.post(url + "/start", json={}).status_code == 202
        first = client.post(
            url + "/messages",
            json={"content": "做标准 Vintage，bad 是 incremental，不是 snapshot。"},
        )
        assert first.status_code == 202, first.text
        # The panel arrives only after the goal turn, so the second message is
        # a real materials-phase answer judged by the independent reviewer.
        pd.DataFrame(
            {
                "cohort": ["2025-01", "2025-01", "2025-02", "2025-02"],
                "mob": [0, 1, 0, 1],
                "bad": [0, 1, 0, 0],
            }
        ).to_csv(source / "panel.csv", index=False)
        before = client.get(f"/api/tasks/{task['id']}/plans").json()["plans"]
        second = client.post(
            url + "/messages",
            json={
                "content": "材料已上传，覆盖全部 cohort 和 MOB；bad 是 incremental 当期新增，不是 snapshot。"
            },
        )
        assert second.status_code == 202, second.text
        last = [m for m in second.json()["messages"] if m["role"] == "assistant"][-1]
        diagnostic = last["metadata"]["semantic_diagnostics"]
        assert diagnostic["failure_code"] == "semantic_intent_unsafe_decision"
        assert diagnostic["passes"][1]["attempts"][0]["decision"][blocked_flag] is True
        contexts = [r["current_context"] for _, r in llm.requests[-2:]]
        assert contexts[0] == contexts[1]
        assert contexts[0]["analysis_kind"] == "standard_vintage"
        assert contexts[0]["label_semantics"] == "incremental"
        assert contexts[0]["pending_question"]
        assert (
            client.get(f"/api/tasks/{task['id']}/plans").json()["plans"] == before == []
        )
