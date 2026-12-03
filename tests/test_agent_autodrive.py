"""Agent-mode operations layer: the LLM operates the gates the user clicks in manual
mode (decision #: "agent 模式就是手动模式里需要操作的部分给 llm 操作和判断").

Two invariants are covered:
  1. Agent mode REQUIRES a configured LLM — with none, /agent/start must error
     (HTTP 409) rather than silently running the manual flow.
  2. With an LLM (here a FakeLLM, since the platform may have none configured yet),
     the LLM auto-confirms each gate and the whole deterministic flow runs end-to-end
     in a single request — C1 file-role gate -> C2 join gate -> executed join.

The LLM is injected at ``marvis.routers.validation_agent.resolve_driver_agent_client``, so a FakeLLM
drives the real FastAPI endpoints with no network and no LLM configuration.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marvis.agent.auto_drive import _apply_safety_policy, decide_gate, parse_decision
from marvis.agent.gates import extract_gate_envelope
from marvis.agent.turn_handlers import DRIVER_TURN_FUNCS, agent_autodrive_turn
from marvis.app import create_app
from marvis.domain import TASK_TYPE_MODELING
from marvis.orchestrator.contracts import Plan, PlanStatus, PlanStep
from marvis.plugins.manifest import ToolRef
from tests.strategy_sample_design_support import (
    confirm_strategy_score_direction,
    materialize_mature_strategy_sample_design,
)


def _join_dir(root: Path, n: int = 50) -> Path:
    src = root / "join_material"
    src.mkdir(parents=True, exist_ok=True)
    phones = [f"138{i:08d}" for i in range(n)]
    pd.DataFrame({"mobile": phones, "bad_flag": [i % 2 for i in range(n)]}).to_parquet(src / "sample.parquet")
    pd.DataFrame({
        "phone_md5": [hashlib.md5(p.encode()).hexdigest() for p in phones],
        "balance": list(range(n)),
    }).to_parquet(src / "features.parquet")
    return src


def _strategy_dir(root: Path) -> Path:
    src = root / "strategy_material"
    src.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "bad": [1, 0, 0, 0, 1, 0],
        "score": [580, 620, 730, 760, 590, 800],
    }).to_csv(src / "strategy.csv", index=False)
    return src


def _vintage_dir(root: Path) -> Path:
    src = root / "vintage_material"
    src.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "cohort": ["202601", "202601", "202602", "202602"],
        "mob": [0, 1, 0, 1],
        "bad": [0, 1, 0, 0],
    }).to_csv(src / "vintage.csv", index=False)
    return src


def _last_assistant(messages: list[dict]) -> dict:
    return [m for m in messages if m["role"] == "assistant"][-1]


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path))


class _FakeLLM:
    """Records prompts; returns a fixed JSON gate decision."""

    def __init__(self, action: str = "confirm", reason: str = "结果正常,继续"):
        payload = {"action": action, "reason": reason}
        if action in {"confirm", "adjust", "replan"}:
            payload["confidence"] = 0.9
        self._payload = json.dumps(payload)
        self.calls: list[dict] = []

    def complete(self, **kwargs) -> str:
        self.calls.append(kwargs)
        if str(kwargs.get("caller") or "").startswith("semantic_intent_"):
            request = json.loads(kwargs["user_prompt"])
            instruction = str(request["instruction"])
            intent = (
                "risk_standard_vintage"
                if instruction == "标准 Vintage"
                else "current_workflow"
            )
            return json.dumps(
                {
                    "intent": intent,
                    "evidence_quote": instruction,
                    "reason": "用户明确选择当前风险分析流程并要求继续。",
                    "confidence": "high",
                    "is_question": False,
                    "is_conditional": False,
                    "requests_change": False,
                    "withholds_action": False,
                },
                ensure_ascii=False,
            )
        return self._payload


class _TokenRepo:
    def __init__(self):
        self.messages = [
            {
                "role": "assistant",
                "stage": "chat",
                "content": "请确认当前 gate",
                "metadata": {"kind": "gate", "step_id": "gate-1"},
            }
        ]

    def list_agent_messages(self, task_id: str) -> list[dict]:
        return list(self.messages)

    def add_agent_message(self, task_id: str, *, role: str, stage: str, content: str, metadata: dict) -> None:
        self.messages.append({"role": role, "stage": stage, "content": content, "metadata": metadata})


class _SequencedLLM:
    """Returns one payload per call, then repeats the last payload."""

    def __init__(self, payloads: list[str]):
        self.payloads = list(payloads)
        self.calls: list[dict] = []

    def complete(self, **kwargs) -> str:
        self.calls.append(kwargs)
        if len(self.calls) <= len(self.payloads):
            return self.payloads[len(self.calls) - 1]
        return self.payloads[-1]


# -- invariant 1: agent mode requires an LLM ---------------------------------
def test_agent_mode_data_join_without_llm_errors(client: TestClient, tmp_path: Path):
    src = _join_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "拼接agent", "validator": "qa", "source_dir": str(src),
        "task_type": "data_join", "run_mode": "agent",
    }).json()["id"]
    # No LLM configured in the test workspace → starting an *agent* task must 409,
    # not fall through to the manual flow.
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 409, resp.text


def test_manual_mode_data_join_without_llm_runs(client: TestClient, tmp_path: Path):
    """The same task in MANUAL mode runs with no LLM — manual mode needs no LLM."""
    src = _join_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "拼接手动", "validator": "qa", "source_dir": str(src),
        "task_type": "data_join", "run_mode": "manual",
    }).json()["id"]
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text


@pytest.mark.parametrize(
    ("task_type", "source_factory", "extra_payload"),
    [
        ("strategy", _strategy_dir, {"target_col": "bad", "score_col": "score"}),
    ],
)
def test_agent_mode_strategy_without_llm_errors(
    client: TestClient,
    tmp_path: Path,
    task_type: str,
    source_factory,
    extra_payload: dict,
):
    src = source_factory(tmp_path)
    task_payload = {
        "model_name": f"{task_type} agent",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": task_type,
        "run_mode": "agent",
        **extra_payload,
    }
    task_id = client.post("/api/tasks", json=task_payload).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})

    assert resp.status_code == 409, resp.text


def test_agent_mode_vintage_initial_intake_does_not_need_llm(
    client: TestClient,
    tmp_path: Path,
):
    src = _vintage_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "vintage agent",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "vintage",
        "run_mode": "agent",
        "target_col": "bad",
        "time_col": "cohort",
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})

    assert resp.status_code == 202, resp.text
    assert "你想分析什么" in resp.json()["messages"][-1]["content"]


# -- invariant 2: with an LLM, agent mode auto-drives the gates ---------------
@pytest.mark.parametrize("task_type", ["modeling", "feature_analysis"])
def test_auto_preserves_business_target_choice_instead_of_confirming_ambiguity(
    client, tmp_path, monkeypatch, task_type,
):
    fake = _FakeLLM(action="confirm", reason="继续")
    monkeypatch.setattr(
        "marvis.routers.validation_agent.resolve_driver_agent_client",
        lambda request, task, payload: fake,
    )
    source = tmp_path / "ambiguous-target"
    source.mkdir()
    pd.DataFrame({
        "signal": list(range(120)),
        "label_sqandzy": [0, 1] * 60,
        "label_sqandzy_new": [1, 0] * 60,
        "split_tag": ["train"] * 72 + ["test"] * 24 + ["oot"] * 24,
    }).to_parquet(source / "sample.parquet", index=False)
    created = client.post("/api/tasks", json={
        "model_name": "目标口径待确认", "validator": "qa",
        "source_dir": str(source), "task_type": task_type, "run_mode": "agent",
    })
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]
    response = client.post(f"/api/tasks/{task_id}/agent/start",
                           json={"acceptance_mode": "auto_accept"})
    assert response.status_code == 202, response.text
    latest = _last_assistant(response.json()["messages"])
    assert latest["metadata"]["join_c1"]["target_col"] is None
    assert not latest["metadata"].get("error")
    assert fake.calls == []
    assert client.get(f"/api/tasks/{task_id}/plans").json()["plans"] == []


def test_agent_mode_autodrives_join_to_completion(client: TestClient, tmp_path: Path, monkeypatch):
    fake = _FakeLLM(action="confirm", reason="命中率正常,继续")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: fake)
    src = _join_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "拼接自动", "validator": "qa", "source_dir": str(src),
        "task_type": "data_join", "run_mode": "agent",
    }).json()["id"]

    # A single start request in AUTO(自动审查) mode: the LLM confirms the C1 file-role
    # gate and the C2 join-proposal gate, but the final 执行拼接/execute_join step is a
    # forced human-review gate (FIN-3 #1: irreversible dedup/merge WRITE). A bare AUTO
    # confirm on it is downgraded to halt by _apply_safety_policy, so the last message
    # is the risk-flag hand-off, not the executed-join result -- the safety layer
    # working as intended, not a regression.
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={"acceptance_mode": "auto_accept"})
    assert resp.status_code == 202, resp.text
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    done = _last_assistant(msgs)
    assert "irreversible_dedup_merge" in done["content"]
    assert "已转人工确认" in done["content"]
    policy_copy = done["metadata"]["platform_policy_reason"]
    assert policy_copy["source"] == "auto_drive.policy"
    assert "irreversible_dedup_merge" in policy_copy["reason"]
    assert "irreversible_dedup_merge" not in policy_copy["summary"]
    assert done["content"].startswith(policy_copy["summary"])
    # The LLM was still consulted at each gate before AUTO halted on the forced gate.
    assert len(fake.calls) >= 2
    assert any(m["metadata"].get("intent") == "agent_decision" for m in msgs if m["role"] == "assistant")


def test_agent_autodrive_binds_gate_step_token_to_confirm_action(monkeypatch):
    calls = []

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _FakeLLM(action="confirm", reason="继续")

    agent_autodrive_turn(SimpleNamespace(), repo, task, client=client)

    assert calls
    assert calls[0]["expected_step_id"] == "gate-1"
    assert calls[0]["confirmation_source"] == "auto"


def test_agent_autodrive_replan_goes_through_structured_driver_path(monkeypatch):
    """AGT-8: a replan decision must NOT be fed back as free-text user_text
    (turn_fn) — it goes straight to PlanDriver.replan_structured, bound to the
    same gate-step token as confirm/adjust."""
    calls = []

    class _FakeDriver:
        def replan_structured(
            self,
            *,
            plan_id,
            goal,
            expected_step_id=None,
            run_seq=0,
            confirmation_source="human",
        ):
            calls.append({
                "plan_id": plan_id,
                "goal": goal,
                "expected_step_id": expected_step_id,
                "confirmation_source": confirmation_source,
            })
            from marvis.agent.driver_turn import DriverMessage, DriverTurn
            return DriverTurn(plan_id, "confirmed", [DriverMessage("chat", "已重规划。", {})])

    monkeypatch.setattr('marvis.agent.turn_handlers.shared._driver', lambda runtime: _FakeDriver())

    def fake_turn(runtime, repo, task, **kwargs):
        raise AssertionError("replan must not fall back to text-loopback turn_fn")

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    repo.messages[0]["metadata"]["plan_id"] = "plan-9"
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _SequencedLLM([json.dumps({"action": "replan", "reason": "继续", "replan_goal": "重规划当前步骤", "confidence": 0.9})])

    agent_autodrive_turn(
        SimpleNamespace(settings=object()),
        repo,
        task,
        client=client,
    )

    assert calls
    assert calls[0]["plan_id"] == "plan-9"
    assert calls[0]["goal"] == "重规划当前步骤"
    assert calls[0]["expected_step_id"] == "gate-1"
    assert calls[0]["confirmation_source"] == "auto"


def test_agent_autodrive_marks_structured_adjust_turn_as_auto_source(monkeypatch):
    calls = []

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    repo.messages[0]["metadata"]["gate_envelope"] = {
        "kind": "screen",
        "target_step_id": "gate-1",
        "allowed_actions": ["confirm", "adjust", "halt"],
        "controls": [{"id": "leakage_ks", "kind": "number"}],
    }
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _FakeLLM(action="adjust", reason="放宽筛选阈值")
    client._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "放宽筛选阈值",
        "params": {"leakage_ks": 0.35},
    })

    agent_autodrive_turn(SimpleNamespace(), repo, task, client=client)

    assert calls
    assert calls[0]["confirmation_source"] == "auto"


def test_agent_autodrive_warns_when_gate_budget_exhausted(monkeypatch):
    """AGT-7: when the AUTO loop's gate budget runs out with a gate STILL open
    (every iteration matched a real gate and looped back via confirm), the user
    gets an explicit message instead of the agent silently going quiet."""
    calls = []

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        # Simulate a driver turn that re-pauses at a (still open) gate, same as a
        # real confirm that immediately hits the next needs_confirmation step.
        repo.add_agent_message(
            task.id, role="assistant", stage="chat", content="请确认下一个 gate",
            metadata={"kind": "gate", "step_id": f"gate-{len(calls) + 1}"},
        )
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    # No plan_repo on this runtime → _auto_gate_budget falls back to AGENT_MAX_GATES.
    fake = _FakeLLM(action="confirm", reason="继续")

    agent_autodrive_turn(SimpleNamespace(), repo, task, client=fake)

    from marvis.agent.turn_handlers import AGENT_MAX_GATES

    assert len(calls) == AGENT_MAX_GATES
    budget_messages = [
        m for m in repo.messages
        if m["role"] == "assistant" and m["metadata"].get("intent") == "agent_budget_exhausted"
    ]
    assert len(budget_messages) == 1
    assert f"{AGENT_MAX_GATES} 个节点" in budget_messages[0]["content"]
    assert "转人工确认" in budget_messages[0]["content"]


def test_agent_autodrive_sizes_budget_from_active_plan_gate_count(monkeypatch):
    """AGT-7: the budget is dynamic (plan gate count + margin, capped by tier) —
    a plan with more needs_confirmation gates than AGENT_MAX_GATES=8 should still
    get to auto-drive past the old fixed ceiling instead of exhausting early."""
    calls = []

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        repo.add_agent_message(
            task.id, role="assistant", stage="chat", content="请确认下一个 gate",
            metadata={"kind": "gate", "step_id": f"gate-{len(calls) + 1}"},
        )
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    fake = _FakeLLM(action="confirm", reason="继续")

    steps = [
        PlanStep(
            id=f"step-{i}",
            plan_id="plan-1",
            index=i,
            title=f"步骤{i}",
            tool_ref=ToolRef("_sample", "echo"),
            inputs={},
            depends_on=[],
            post_checks=[],
            needs_confirmation=True,
        )
        for i in range(11)
    ]
    plan = Plan(
        id="plan-1", task_id="task-1", goal="modeling", source="template",
        template_id="modeling", autonomy_level=1, steps=steps,
        status=PlanStatus.AWAITING_CONFIRM,
    )
    plan_repo = SimpleNamespace(list_plans_for_task=lambda task_id: [plan])
    runtime = SimpleNamespace(plan_repo=plan_repo, tier="autonomous")

    agent_autodrive_turn(runtime, repo, task, client=fake)

    # 11 needs_confirmation steps + 1 (plan overview) + margin(2) = 14, under the
    # autonomous tier's ceiling (16) — so it must run MORE than the old fixed 8.
    assert len(calls) == 14


def test_agent_autodrive_preplan_refresh_keeps_conservative_ceiling(monkeypatch):
    calls = []
    plans = []

    steps = [
        PlanStep(
            id=f"step-{index}",
            plan_id="plan-1",
            index=index,
            title=f"步骤{index}",
            tool_ref=ToolRef("_sample", "echo"),
            inputs={},
            depends_on=[],
            post_checks=[],
            needs_confirmation=True,
        )
        for index in range(11)
    ]
    plan = Plan(
        id="plan-1",
        task_id="task-1",
        goal="modeling",
        source="template",
        template_id="modeling",
        autonomy_level=0,
        steps=steps,
        status=PlanStatus.AWAITING_CONFIRM,
    )

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        plans[:] = [plan]
        repo.add_agent_message(
            task.id,
            role="assistant",
            stage="chat",
            content="请确认下一个 gate",
            metadata={"kind": "gate", "step_id": f"gate-{len(calls) + 1}"},
        )
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    plan_repo = SimpleNamespace(list_plans_for_task=lambda task_id: list(plans))
    runtime = SimpleNamespace(plan_repo=plan_repo, tier="conservative")

    agent_autodrive_turn(
        runtime,
        repo,
        task,
        client=_FakeLLM(action="confirm", reason="继续"),
    )

    assert len(calls) == 6
    assert repo.messages[-1]["metadata"] == {
        "intent": "agent_budget_exhausted",
        "max_gates": 6,
    }


def test_agent_mode_halt_decision_stops_at_gate(client: TestClient, tmp_path: Path, monkeypatch):
    fake = _FakeLLM(action="halt", reason="命中率过低,请人工核对")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: fake)
    src = _join_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "拼接暂停", "validator": "qa", "source_dir": str(src),
        "task_type": "data_join", "run_mode": "agent",
    }).json()["id"]
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={"acceptance_mode": "auto_accept"})
    assert resp.status_code == 202, resp.text
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    # Halt at the FIRST (C1) gate: no join is executed, the LLM's halt reason shows.
    assert not any("拼接执行完成" in m["content"] for m in msgs)
    assert any("请人工核对" in m["content"] for m in msgs if m["role"] == "assistant")


def test_agent_normal_mode_stops_at_first_gate(client: TestClient, tmp_path: Path, monkeypatch):
    """NORMAL(默认权限) honors the human-in-the-loop: even with an LLM that would
    confirm, the agent runs to the FIRST gate and stops — it does NOT auto-drive the
    whole plan. (spec §6: 默认权限每个大步后停, 自动审查全自动.)"""
    fake = _FakeLLM(action="confirm", reason="结果正常,继续")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: fake)
    src = _join_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "拼接默认权限", "validator": "qa", "source_dir": str(src),
        "task_type": "data_join", "run_mode": "agent",
    }).json()["id"]
    # No acceptance_mode → defaults to NORMAL.
    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={})
    assert resp.status_code == 202, resp.text
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    # Stops at the C1 file-role gate; the join is NOT executed and the LLM was not
    # consulted to auto-confirm.
    assert any("样本主表" in m["content"] for m in msgs if m["role"] == "assistant")
    assert not any("拼接执行完成" in m["content"] for m in msgs)
    assert fake.calls == []


def test_agent_mode_autodrives_strategy_to_completion(client: TestClient, tmp_path: Path, monkeypatch):
    fake = _FakeLLM(action="confirm", reason="策略规则可回测,继续")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: fake)
    src = _strategy_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "策略自动",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "strategy",
        "run_mode": "agent",
        "target_col": "bad",
        "score_col": "score",
        # This test exercises the legacy lightweight AUTO hand-off.  Full
        # strategy development is now the product default and requires a
        # governed business contract, so the compatibility route is explicit.
        "strategy_input": {"entry_mode": "strategy_analysis"},
    }).json()["id"]
    confirm_strategy_score_direction(client, task_id, direction="lower_is_riskier")
    materialize_mature_strategy_sample_design(
        client,
        task_id,
        monkeypatch,
    )

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={"acceptance_mode": "auto_accept"})

    assert resp.status_code == 202, resp.text
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    done = _last_assistant(msgs)
    # Strategy analysis/backtesting is reversible and AUTO-operable. Only a real
    # adoption or monitoring-disposition effect must hand off to a human gate.
    assert "计划已全部完成" in done["content"]
    assert "策略权衡视图完成" in done["content"]
    assert "已转人工确认" not in done["content"]
    assert len(fake.calls) == 1  # plan overview only; no reversible-analysis gates
    assert any(m["metadata"].get("intent") == "agent_decision" for m in msgs if m["role"] == "assistant")


def test_agent_mode_vintage_halts_on_undeclared_label_semantics(client: TestClient, tmp_path: Path, monkeypatch):
    # A1: the vintage kernel always accumulates the bad column across MOBs; on a
    # snapshot/ever-bad flag that silently double-counts. So the strategy vintage tool
    # refuses to guess the cumulation basis -- an undeclared label_semantics raises the
    # LabelSemanticsNotDeclaredError gate (mirrors the NaN-label gate), even under AUTO,
    # handing the user both concrete semantics to choose from before the curve is trusted.
    fake = _FakeLLM(action="confirm", reason="字段已识别,继续")
    monkeypatch.setattr("marvis.routers.validation_agent.resolve_driver_agent_client", lambda request, task, payload: fake)
    monkeypatch.setattr(
        "marvis.agent.validation_app_service.driver_llm_client",
        lambda request, task: fake,
    )
    src = _vintage_dir(tmp_path)
    task_id = client.post("/api/tasks", json={
        "model_name": "Vintage 自动",
        "validator": "qa",
        "source_dir": str(src),
        "task_type": "vintage",
        "run_mode": "agent",
        "target_col": "bad",
        "time_col": "cohort",
    }).json()["id"]

    resp = client.post(f"/api/tasks/{task_id}/agent/start", json={"acceptance_mode": "auto_accept"})

    assert resp.status_code == 202, resp.text
    # Risk-analysis tasks now start with a conversation-first intake. Select
    # the legacy curve workflow explicitly, then confirm the already-bound
    # source material before asserting its label-semantics safety gate.
    selected = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "标准 Vintage", "acceptance_mode": "auto_accept"},
    )
    assert selected.status_code == 202, selected.text
    prepared = client.post(
        f"/api/tasks/{task_id}/agent/messages",
        json={"content": "材料已上传", "acceptance_mode": "auto_accept"},
    )
    assert prepared.status_code == 202, prepared.text
    msgs = client.get(f"/api/tasks/{task_id}/agent/messages").json()["messages"]
    # The curve is NOT trusted/completed; the run halts at the semantics gate instead.
    assert not any("Vintage 曲线完成" in m["content"] for m in msgs)
    done = _last_assistant(msgs)
    assert "标签口径" in done["content"]
    # Both concrete choices are offered so the user can pick incremental vs snapshot.
    assert "当期新增坏账" in done["content"]
    assert "截至当前账龄的累计坏账" in done["content"]
    diagnostic = done["metadata"]["error_diagnostic"]
    assert "label_semantics" in diagnostic["technical_detail"]
    assert "incremental" in diagnostic["technical_detail"]
    assert "snapshot" in diagnostic["technical_detail"]
    # The failure envelope carries the structured error kind (never parsed from text).
    error_msgs = [m for m in msgs if m.get("metadata", {}).get("failure_envelope")]
    assert any(
        m["metadata"]["failure_envelope"].get("error_kind") == "label_semantics_not_declared"
        for m in error_msgs
    )


# -- unit: gate-decision parsing ---------------------------------------------
def test_parse_decision_confirm():
    assert parse_decision('{"action":"confirm","reason":"ok","confidence":0.9}') == {
        "action": "confirm",
        "reason": "ok",
        "confidence": 0.9,
    }


def test_parse_decision_extracts_json_from_markdown():
    out = parse_decision('```json\n{"action":"confirm","reason":"指标稳定","confidence":0.9}\n```')
    assert out == {"action": "confirm", "reason": "指标稳定", "confidence": 0.9}


def test_parse_decision_defaults_to_halt_on_junk():
    out = parse_decision("not json at all")
    assert out["action"] == "halt"


def test_parse_decision_unknown_action_is_halt():
    out = parse_decision('{"action":"maybe","reason":"x"}')
    assert out["action"] == "halt"


def test_parse_decision_adjust_when_gate_allows_it():
    out = parse_decision(
        '{"action":"adjust","reason":"降低泄漏阈值重算","confidence":0.9,"params":{"leakage_ks":0.35},'
        '"selection":["x1","x2"],"confidence":0.82}',
        allowed_actions=("confirm", "adjust", "halt"),
    )

    assert out == {
        "action": "adjust",
        "reason": "降低泄漏阈值重算",
        "params": {"leakage_ks": 0.35},
        "selection": ["x1", "x2"],
        "confidence": 0.82,
    }


def test_parse_decision_disallowed_adjust_becomes_safe_halt():
    out = parse_decision(
        '{"action":"adjust","reason":"想调参","confidence":0.9,"params":{"n_trials":10}}',
        allowed_actions=("confirm", "halt"),
    )

    assert out["action"] == "halt"
    assert "不允许" in out["reason"]


def test_decide_gate_uses_gate_envelope_allowed_actions():
    fake = _FakeLLM(action="adjust", reason="泄漏阈值偏保守,重算")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "泄漏阈值偏保守,重算",
        "params": {"leakage_ks": 0.35},
        "selection": ["x1", "x2"],
    })
    gate = {
        "content": "特征筛选完成",
        "metadata": {
            "gate_envelope": {
                "kind": "screen",
                "target_step_id": "gate-screen",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [
                    {"id": "leakage_ks", "kind": "number", "bounds": {"min": 0, "max": 1}},
                    {"id": "selection", "kind": "list"},
                ],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "adjust"
    assert decision["params"] == {"leakage_ks": 0.35}
    assert decision["selection"] == ["x1", "x2"]
    assert "confirm, adjust, halt" in fake.calls[0]["system_prompt"]


def test_decide_gate_blocks_undeclared_auto_adjust_params():
    fake = _FakeLLM(action="adjust", reason="扩大调参")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "扩大调参",
        "params": {"n_trials": 200},
    })
    gate = {
        "content": "调参配置已生成",
        "metadata": {
            "gate_envelope": {
                "kind": "gate",
                "target_step_id": "gate-tune",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "未声明的调整参数:n_trials" in decision["reason"]


def test_decide_gate_blocks_declared_expensive_tuning_adjustment():
    fake = _FakeLLM(action="adjust", reason="扩大调参")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "扩大调参",
        "params": {"n_trials": 200},
    })
    gate = {
        "content": "调参配置已生成",
        "metadata": {
            "gate_envelope": {
                "kind": "gate",
                "target_step_id": "gate-tune",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [
                    {"id": "n_trials", "kind": "number", "bounds": {"min": 1, "max": 200}},
                ],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "高风险控件:n_trials" in decision["reason"]


def test_decide_gate_blocks_declared_delivery_action_adjustment():
    fake = _FakeLLM(action="adjust", reason="移交验证")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "移交验证",
        "params": {"post_training_action": "handoff_to_validation"},
    })
    gate = {
        "content": "请选择训练后动作",
        "metadata": {
            "gate_envelope": {
                "kind": "gate",
                "target_step_id": "post-training",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [
                    {"id": "post_training_action", "kind": "select"},
                ],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "高风险控件:post_training_action" in decision["reason"]


def test_decide_gate_blocks_adjust_when_gate_has_high_risk_flag():
    fake = _FakeLLM(action="adjust", reason="自动移交验证")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "自动移交验证",
        "params": {"sample_weight_col": "weight"},
    })
    gate = {
        "content": "建模规格完成",
        "metadata": {
            "gate_envelope": {
                "kind": "modeling_setup",
                "target_step_id": "choose-modeling-spec",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "risk_flags": ["delivery_handoff_requires_human"],
                "controls": [
                    {"id": "sample_weight_col", "kind": "select"},
                ],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "风险标记:delivery_handoff_requires_human" in decision["reason"]
    assert json.loads(fake.calls[0]["user_prompt"])["gate"]["unrecognized_risk_flag_count"] == 1


def test_decide_gate_blocks_confirm_when_gate_has_high_risk_flag():
    fake = _FakeLLM(action="confirm", reason="上线发布可以继续")
    fake._payload = json.dumps({
        "action": "confirm",
        "confidence": 0.9,
        "reason": "上线发布可以继续",
    })
    gate = {
        "content": "请选择最终 champion 模型并发布",
        "metadata": {
            "gate_envelope": {
                "kind": "post_training_action",
                "target_step_id": "select-final-model",
                "allowed_actions": ["confirm", "halt"],
                "risk_flags": ["production_deploy_champion_model"],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "风险标记:production_deploy_champion_model" in decision["reason"]


def test_decide_gate_downgrades_low_confidence_confirm_to_halt():
    """AGT-7: decide_gate parses confidence but previously never consumed it — a
    confirm at confidence=0.3 and one at 0.95 were treated identically. Below the
    AUTO_MIN_CONFIDENCE threshold, confirm/adjust/replan are downgraded to halt so
    a low-confidence AUTO decision always reaches a human."""
    fake = _FakeLLM()
    fake._payload = json.dumps({
        "action": "confirm",
        "reason": "看起来正常,但不太确定",
        "confidence": 0.3,
    })
    gate = {"content": "特征筛选完成", "metadata": {}}

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "置信度 0.30" in decision["reason"]


def test_decide_gate_keeps_high_confidence_confirm():
    fake = _FakeLLM()
    fake._payload = json.dumps({
        "action": "confirm",
        "reason": "结果正常",
        "confidence": 0.95,
    })
    gate = {"content": "特征筛选完成", "metadata": {}}

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "confirm"


def test_decide_gate_halts_when_positive_decision_omits_confidence_or_reason():
    """A confirm with no stated confidence or no stated reason is not evidence of
    a safe gate. The platform halts for a human instead of assuming confidence or
    writing the model's rationale for it."""
    gate = {"content": "特征筛选完成", "metadata": {}}

    for payload in (
        {"action": "confirm", "reason": "结果正常"},
        {"action": "confirm", "confidence": 0.95},
        {"action": "confirm", "reason": "  ", "confidence": 0.95},
        {"action": "confirm", "reason": "结果正常", "confidence": "NaN"},
        {"action": "confirm", "reason": "结果正常", "confidence": True},
    ):
        fake = _SequencedLLM([json.dumps(payload), json.dumps(payload)])

        decision = decide_gate(fake, gate=gate)

        assert decision["action"] == "halt", payload
        assert "结果正常，继续" not in decision["reason"]
        assert len(fake.calls) == 2, "an incomplete decision gets one retry, then halts"


@pytest.mark.parametrize(
    ("label", "expected_action"),
    [("high", "confirm"), ("HIGH", "confirm"), ("medium", "halt"), ("low", "halt"), ("sure", "halt"),
     # Outside the 0-1 contract is refused, not clamped: 85 on a 0-100 scale is not 1.0.
     (85, "halt"), (1.5, "halt"), (-0.2, "halt")],
)
def test_decide_gate_reads_confidence_labels_and_only_high_confirms(label, expected_action):
    gate = {"content": "特征筛选完成", "metadata": {}}
    payload = json.dumps({"action": "confirm", "reason": "结果正常", "confidence": label})

    decision = decide_gate(_SequencedLLM([payload, payload]), gate=gate)

    assert decision["action"] == expected_action


def test_decide_gate_accepts_complete_decision_on_retry():
    gate = {"content": "特征筛选完成", "metadata": {}}
    fake = _SequencedLLM([
        json.dumps({"action": "confirm", "reason": "结果正常"}),
        json.dumps({"action": "confirm", "reason": "结果正常", "confidence": 0.9}),
    ])

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "confirm"
    assert decision["confidence"] == 0.9


def test_decide_gate_blocks_strategy_manual_review_risk_flag():
    fake = _FakeLLM(action="adjust", reason="自动放宽切分阈值")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "自动放宽切分阈值",
        "params": {"max_missing_rate": 0.95},
    })
    gate = {
        "content": "策略切分建议完成",
        "metadata": {
            "gate_envelope": {
                "kind": "strategy_policy",
                "target_step_id": "strategy-cutoff",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "risk_flags": ["strategy_cutoff_manual_review_required"],
                "controls": [
                    {"id": "max_missing_rate", "kind": "number"},
                ],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "风险标记:strategy_cutoff_manual_review_required" in decision["reason"]


def test_decide_gate_blocks_vintage_approval_replan_risk_flag():
    fake = _FakeLLM(action="replan", reason="重做 vintage 口径")
    fake._payload = json.dumps({
        "action": "replan",
        "confidence": 0.9,
        "reason": "重做 vintage 口径",
        "replan_goal": "切换观察窗并重跑 vintage",
    })
    gate = {
        "content": "Vintage 分析完成",
        "metadata": {
            "gate_envelope": {
                "kind": "vintage_policy",
                "target_step_id": "vintage-window",
                "allowed_actions": ["confirm", "replan", "halt"],
                "risk_flags": ["vintage_window_approval_required"],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "风险标记:vintage_window_approval_required" in decision["reason"]


def test_decide_gate_blocks_replan_when_gate_declares_wide_reset_scope():
    fake = _FakeLLM(action="replan", reason="换一套流程")
    fake._payload = json.dumps({
        "action": "replan",
        "confidence": 0.9,
        "reason": "换一套流程",
        "replan_goal": "改成重新建模",
    })
    gate = {
        "content": "当前计划需要调整",
        "metadata": {
            "gate_envelope": {
                "kind": "plan_overview",
                "target_step_id": "plan",
                "allowed_actions": ["confirm", "replan", "halt"],
                "downstream_reset_policy": {"scope": "all"},
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "大范围下游重置策略:all" in decision["reason"]
    assert json.loads(fake.calls[0]["user_prompt"])["gate"]["downstream_reset_policy"] == {"scope": "all"}


def test_decide_gate_blocks_confirm_when_gate_declares_wide_reset_scope():
    fake = _FakeLLM(action="confirm", reason="确认重新执行全流程")
    fake._payload = json.dumps({
        "action": "confirm",
        "confidence": 0.9,
        "reason": "确认重新执行全流程",
    })
    gate = {
        "content": "确认后将重置并重跑全流程",
        "metadata": {
            "gate_envelope": {
                "kind": "plan_overview",
                "target_step_id": "plan",
                "allowed_actions": ["confirm", "halt"],
                "downstream_reset_policy": {"scope": "full_plan"},
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "大范围下游重置策略:full_plan" in decision["reason"]


def test_decide_gate_blocks_safe_control_when_reset_step_count_is_large():
    fake = _FakeLLM(action="adjust", reason="调低泄漏阈值")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "调低泄漏阈值",
        "params": {"leakage_ks": 0.35},
    })
    gate = {
        "content": "特征筛选完成",
        "metadata": {
            "gate_envelope": {
                "kind": "screen",
                "target_step_id": "screen",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [
                    {"id": "leakage_ks", "kind": "number"},
                ],
                "downstream_reset_policy": {
                    "step_ids": ["screen", "train", "compare", "report"],
                },
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "会重置 4 个下游步骤" in decision["reason"]


def test_decide_gate_passes_table_context_to_llm():
    fake = _FakeLLM()
    gate = {"content": "拼接诊断完成", "metadata": {"tables": [
        {"title": "拼接诊断", "columns": ["特征表", "命中率"], "rows": [["features", "1.0000"]]},
    ]}}
    decision = decide_gate(fake, gate=gate)
    assert decision["action"] == "confirm"
    assert json.loads(fake.calls[0]["user_prompt"])["metadata"]["join_diagnostics"] == [
        {"table_row_index": 1, "match_rate": 1., "low_match_rate": False},
    ]


def test_decide_gate_injects_screen_red_flags_into_prompt():
    fake = _FakeLLM()
    gate = {
        "content": "特征筛选完成",
        "metadata": {
            "screen": {
                "leakage": [["leak_col", 0.55, "suspected target leakage"]],
                "suspected": [["score_x", 0.31, "model output"]],
                "unusable": [["all_null", "high_missing"]],
            }
        },
    }

    decide_gate(fake, gate=gate)

    screen = json.loads(fake.calls[0]["user_prompt"])["metadata"]["screen"]
    assert screen["leakage"] == [{"feature": "leak_col", "ks": .55}]
    assert screen["suspected"] == [{"feature": "score_x", "ks": .31}]
    assert screen["unusable"] == [{"feature": "all_null"}]


def test_decide_gate_injects_sample_weight_diagnostics_into_prompt():
    fake = _FakeLLM()
    gate = {
        "content": "建模规格完成",
        "metadata": {
            "modeling_setup": {
                "target_type": "binary",
                "recipes": ["lgb"],
                "feature_count": 9,
                "n_trials": 12,
                "metric_policy": "oot_ks",
                "split_summary": {
                    "split_col": "split",
                    "split_counts": {"train": 80, "test": 10, "oot": 1},
                    "warnings": ["OOT 占比低于 5%,稳定性结论需谨慎。"],
                },
                "sample_weight_candidates": ["weight"],
                "sample_weight_diagnostics": [
                    {
                        "column": "weight",
                        "valid": True,
                        "missing_rate": 0.0,
                        "min": 1.0,
                        "max": 2.0,
                        "reason": "",
                    }
                ],
            }
        },
    }

    decide_gate(fake, gate=gate)

    setup = json.loads(fake.calls[0]["user_prompt"])["metadata"]["modeling_setup"]
    assert setup["feature_count"] == 9 and setup["n_trials"] == 12
    assert setup["split_summary"]["split_counts"] == {"train": 80, "test": 10, "oot": 1}
    assert setup["split_summary"]["warning_codes"] == ["small_oot_share"]
    assert setup["sample_weight_diagnostics"] == [{"column": "weight", "valid": True,
        "missing_rate": 0., "min": 1., "max": 2., "reason_code": "none"}]


def test_decide_gate_injects_join_red_flags_from_tables_into_prompt():
    fake = _FakeLLM()
    gate = {
        "content": "拼接诊断完成",
        "metadata": {
            "tables": [
                {
                    "title": "拼接诊断(逐特征表)",
                    "columns": ["特征表", "命中率", "膨胀", "去重(安全/冲突键)"],
                    "rows": [["features.parquet", "0.1000", "⚠️是", "安全0/⚠️冲突3"]],
                }
            ]
        },
    }

    decide_gate(fake, gate=gate)

    prompt = fake.calls[0]["user_prompt"]
    assert "features.parquet" not in prompt
    assert json.loads(prompt)["metadata"]["join_diagnostics"] == [{"table_row_index": 1,
        "match_rate": .1, "low_match_rate": True, "row_inflation": True,
        "safe_key_count": 0, "conflict_key_count": 3}]


def test_decide_gate_omits_red_flag_section_for_clean_gate():
    fake = _FakeLLM()
    gate = {"content": "拼接诊断完成", "metadata": {"tables": [
        {
            "title": "拼接诊断(逐特征表)",
            "columns": ["特征表", "命中率", "膨胀"],
            "rows": [["features.parquet", "1.0000", "否"]],
        }
    ]}}

    decide_gate(fake, gate=gate)

    assert "平台红旗 checklist" not in fake.calls[0]["user_prompt"]


def test_decide_gate_injects_deterministic_modeling_red_flags_from_meta():
    """AGT-9: _extract_red_flags reads meta['red_flags'] (deterministically
    computed by the composer for the tuning-config/select-experiment gates)
    directly into the 【平台红旗 checklist】, ahead of the legacy table-string
    parsing."""
    fake = _FakeLLM()
    from marvis.agent.modeling_red_flags import render_risk_evidence, select_experiment_risk_evidence
    risk_evidence = select_experiment_risk_evidence(
        tune_output={"trials": [{"train_ks": .5, "test_ks": .35}]},
        train_models_output={"failed": [{"recipe": "catboost"}]},
    )
    gate = {
        "content": "已训练并对比候选实验",
        "metadata": {
            "red_flags": render_risk_evidence(risk_evidence),
            "red_flag_evidence": risk_evidence,
        },
    }

    decide_gate(fake, gate=gate)

    prompt = fake.calls[0]["user_prompt"]
    assert json.loads(prompt)["metadata"]["red_flag_evidence"] == risk_evidence


def test_decide_gate_retries_once_after_unparseable_reply():
    fake = _SequencedLLM(["not json", '{"action":"confirm","reason":"重试后可解析","confidence":0.9}'])
    gate = {"content": "调参结果完成", "metadata": {}}

    decision = decide_gate(fake, gate=gate)

    # LT-11 (B.3): a surviving AUTO confirm now also carries a safety_rationale
    # (_apply_safety_policy attaches the "why safe" explanation), so assert the core
    # decision plus the rationale rather than exact dict equality.
    assert decision["action"] == "confirm"
    assert decision["reason"] == "重试后可解析"
    assert "可自动确认" in decision["safety_rationale"]
    assert len(fake.calls) == 2
    assert "上一次返回无法解析" in fake.calls[1]["user_prompt"]


# -- LT-2: AUTO forced-confirmation-gate matrix -------------------------------
#
# _apply_safety_policy's docstring says "Gates that explicitly declare
# human-review risk cannot be auto-confirmed either" -- but every existing test
# above proves that ONLY by hand-authoring a synthetic gate_envelope.risk_flags
# list directly into the message metadata. No test drives a gate dict shaped
# the way plan_message_composer.gate_message() actually produces one (kind,
# model_delivery/dedup/screen keys, NO explicit gate_envelope) through the same
# real extract_gate_envelope(...) + _apply_safety_policy(...) pipeline
# decide_gate() uses in production. This matrix closes that gap for the 5 task
# types' forced-confirmation moments named in the LT-2 spec: data_join's C2
# dedup/join confirm, modeling's post_training_action delivery confirm
# (export_pmml/handoff_to_validation/champion adoption), and strategy/vintage
# (both driven by the same orchestrator/templates/strategy.py template, whose
# last step is tradeoff_view/vintage_curve -- confirmed by reading the
# template: it has NO adopt_strategy plan step, so there is no AUTO gate for
# tool_adopt_strategy to test here; recorded as a finding, not invented).
_REAL_GATE_ENVELOPE_FIXTURES = [
    pytest.param(
        "data_join-dedup-confirm",
        {
            "plan_id": "p1",
            "step_id": "confirm-join",
            "run_seq": 1,
            "kind": "gate",
            "dedup": {"strategies": {"phone_md5": "keep_first"}},
        },
        id="data_join-dedup-confirm",
    ),
    pytest.param(
        "modeling-post_training_action-delivery-confirm",
        {
            "plan_id": "p1",
            "step_id": "post-training",
            "run_seq": 1,
            "kind": "gate",
            "model_delivery": {
                "step_id": "post-training",
                "source_tool": "post_training_action",
                "selected_experiment_id": "exp-1",
                "actions": [
                    {"action": "export_pmml", "status": "done"},
                    {"action": "handoff_to_validation", "status": "done"},
                ],
                "pmml_path": "exp-1.pmml",
                "validation_task_id": "task-v1",
            },
        },
        id="modeling-post_training_action-delivery-confirm",
    ),
    pytest.param(
        "modeling-select_experiment-champion-confirm",
        {
            "plan_id": "p1",
            "step_id": "select-champion",
            "run_seq": 1,
            "kind": "gate",
            "model_delivery": {
                "step_id": "select-champion",
                "source_tool": "select_experiment",
                "selected_experiment_id": "exp-1",
                "actions": [],
            },
        },
        id="modeling-select_experiment-champion-confirm",
    ),
    # FIN-3 #1: seven forced-confirmation gates whose gate_source_tool (set by
    # plan_message_composer.gate_message from gate.tool_ref.tool in production) now
    # maps to a high-risk flag. Each carries ONLY the production gate_source_tool key
    # with an opaque "{plan}-step-N" step_id, proving the fix works on the real
    # composer-shaped metadata (not a test-only semantic step_id token).
    pytest.param(
        "portfolio-portfolio_gate_summary-confirm",
        {"plan_id": "p1", "step_id": "plan-step-6", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "portfolio_gate_summary"},
        id="portfolio-portfolio_gate_summary-confirm",
    ),
    pytest.param(
        "feature_join-execute_join-confirm",
        {"plan_id": "p1", "step_id": "plan-step-3", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "execute_join"},
        id="feature_join-execute_join-confirm",
    ),
    pytest.param(
        "validation-render_reports-confirm",
        {"plan_id": "p1", "step_id": "plan-step-4", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "render_reports"},
        id="validation-render_reports-confirm",
    ),
    pytest.param(
        "monitoring-monitor_run-confirm",
        {"plan_id": "p1", "step_id": "plan-step-2", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "monitor_run"},
        id="monitoring-monitor_run-confirm",
    ),
    pytest.param(
        "modeling-generate_model_report-confirm",
        {"plan_id": "p1", "step_id": "plan-step-8", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "generate_model_report"},
        id="modeling-generate_model_report-confirm",
    ),
    pytest.param(
        "strategy-adopt_strategy-confirm",
        {"plan_id": "p1", "step_id": "plan-step-7", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "adopt_strategy"},
        id="strategy-adopt_strategy-confirm",
    ),
    pytest.param(
        "modeling-generate_model_reports-confirm",
        {"plan_id": "p1", "step_id": "plan-step-8", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "generate_model_reports"},
        id="modeling-generate_model_reports-confirm",
    ),
    pytest.param(
        "strategy-apply_monitoring_disposition-confirm",
        {"plan_id": "p1", "step_id": "plan-step-2", "run_seq": 1, "kind": "gate",
         "gate_source_tool": "apply_monitoring_disposition"},
        id="strategy-apply_monitoring_disposition-confirm",
    ),
]


@pytest.mark.parametrize(("_label", "meta"), _REAL_GATE_ENVELOPE_FIXTURES)
def test_auto_safety_policy_blocks_bare_confirm_on_real_forced_gates(_label, meta):
    envelope = extract_gate_envelope({"metadata": meta})
    decision = {"action": "confirm", "reason": "结果正常，继续。"}

    result = _apply_safety_policy(decision, envelope)

    assert result["action"] == "halt", (
        f"{_label}: AUTO silently confirmed a forced-confirmation gate with no "
        f"risk_flags / control declared -- envelope={envelope!r}"
    )


# FIN-3 #1: the four modeling-funnel gates are DELIBERATELY not flagged (INV: pure /
# reversible gate -> no flag). This locks the no-over-block invariant: a bare confirm
# on each funnel gate must SURVIVE as confirm even when its own gate_source_tool is
# carried, so the systematic flag sweep never turned the modeling auto-drive into a
# halt-at-everything mode. (The expensive / algorithm-swap adjust controls on these
# gates are guarded separately by _apply_safety_policy, exercised elsewhere.)
@pytest.mark.parametrize(
    "source_tool",
    ["screen_features", "select_features", "configure_tuning", "tune_hyperparameters"],
)
def test_auto_safety_policy_keeps_modeling_funnel_gates_auto_confirmable(source_tool):
    meta = {
        "plan_id": "p1",
        "step_id": "plan-step-3",
        "run_seq": 1,
        "kind": "gate",
        "gate_source_tool": source_tool,
    }
    envelope = extract_gate_envelope({"metadata": meta})
    assert envelope.risk_flags == (), (
        f"{source_tool}: funnel gate wrongly carries a risk flag {envelope.risk_flags!r} "
        f"-- would over-block the modeling auto-drive"
    )
    decision = {"action": "confirm", "reason": "结果正常，继续。", "confidence": 0.9}

    result = _apply_safety_policy(decision, envelope)

    assert result["action"] == "confirm", (
        f"{source_tool}: AUTO over-blocked a low-risk reversible funnel gate"
    )


@pytest.mark.parametrize(
    "source_tool",
    [
        "run_strategy_monitoring",
        "render_monitoring_report",
        "design_cutoff_bands",
        "backtest_strategy",
        "select_rule_set",
        "tradeoff_view",
        "compare_strategies",
        "vintage_curve",
    ],
)
def test_strategy_reversible_tools_do_not_claim_a_mandatory_human_gate(source_tool):
    envelope = extract_gate_envelope(
        {
            "metadata": {
                "plan_id": "p1",
                "step_id": "plan-step-reversible",
                "run_seq": 1,
                "kind": "gate",
                "gate_source_tool": source_tool,
            }
        }
    )

    assert envelope.risk_flags == ()


def test_auto_safety_policy_still_blocks_declared_risk_flags_on_model_delivery_gate():
    """Sanity check for the matrix above: when a gate DOES carry an explicit
    risk_flags list (the one path that already works today, per
    test_decide_gate_blocks_confirm_when_gate_has_high_risk_flag), AUTO still
    halts a bare confirm on the delivery gate. This is the "should already
    pass" control for the xfail matrix -- proves the matrix's assertion style
    is correct and the xfail above is really about risk_flags never being
    populated, not about a broken test."""
    meta = {
        "plan_id": "p1",
        "step_id": "post-training",
        "run_seq": 1,
        "kind": "gate",
        "gate_envelope": {
            "kind": "post_training_action",
            "target_step_id": "post-training",
            "allowed_actions": ["confirm", "halt"],
            "risk_flags": ["production_deploy_champion_model"],
        },
    }
    envelope = extract_gate_envelope({"metadata": meta})
    decision = {"action": "confirm", "reason": "结果正常，继续。"}

    result = _apply_safety_policy(decision, envelope)

    assert result["action"] == "halt"
    assert "production_deploy_champion_model" in result["reason"]


@pytest.mark.parametrize("action", ["confirm", "adjust", "replan", "clarify", "halt"])
def test_auto_safety_policy_always_halts_canonical_mandatory_human_gate(action):
    envelope = extract_gate_envelope({
        "metadata": {
            "gate_envelope": {
                "kind": "strategy_decision",
                "target_step_id": "opaque-step-id",
                "allowed_actions": ["confirm", "adjust", "replan", "clarify", "halt"],
                "human_decision_gate": "required",
                "effect_authorization": "none",
                "policy_hash": "sha256:canonical",
                "risk_flags": [],
            },
        },
    })

    result = _apply_safety_policy(
        {"action": action, "reason": "AUTO says it can proceed", "replan_goal": "retry"},
        envelope,
    )

    assert result["action"] == "halt"
    assert "强制人工" in result["reason"]


def test_auto_safety_policy_never_claims_effect_authorization_even_without_risk_flags():
    envelope = extract_gate_envelope({
        "metadata": {
            "gate_envelope": {
                "kind": "effect_authorization",
                "target_step_id": "opaque-step-id",
                "allowed_actions": ["confirm", "halt"],
                "human_decision_gate": "required",
                "effect_authorization": "required",
                "policy_hash": "sha256:canonical",
                "risk_flags": [],
            },
        },
    })

    result = _apply_safety_policy(
        {"action": "confirm", "reason": "AUTO authorizes this effect"},
        envelope,
    )

    assert result["action"] == "halt"
    assert "副作用授权" in result["reason"]
    assert "AUTO 无权" in result["reason"]


# -- LT-2: AUTO stale-control rejection ----------------------------------------


def test_agent_autodrive_stale_gate_token_is_rejected_before_reaching_driver(monkeypatch):
    """LT-2: PlanDriver.resume already rejects a stale expected_step_id for a
    plain confirm (test_resume_plain_confirm_rejects_stale_gate_token_when_supplied
    in test_plan_driver.py) -- this extends that precedent through the AUTO
    auto-drive turn path specifically: agent_autodrive_turn binds its confirm to
    the gate step id it just read (AGT-8, see
    test_agent_autodrive_binds_gate_step_token_to_confirm_action above). If the
    plan's awaiting gate has moved on since the LLM was consulted, the AUTO
    turn must not silently apply a decision computed against a step that no
    longer exists -- the bound expected_step_id must be exactly the CURRENT
    gate's id at call time (there is no separate stale_token/nonce mechanism on
    the AUTO path -- expected_step_id equality against PlanDriver's own
    _awaiting_step is the only staleness check that exists end-to-end)."""
    calls = []

    def fake_turn(runtime, repo, task, **kwargs):
        calls.append(kwargs)
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    repo.messages.append({
        "role": "assistant",
        "stage": "chat",
        "content": "下一个 gate",
        "metadata": {"kind": "gate", "step_id": "gate-2"},
    })
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _FakeLLM(action="confirm", reason="继续")

    agent_autodrive_turn(SimpleNamespace(), repo, task, client=client)

    # The turn must bind to the LATEST gate in the transcript (gate-2), never the
    # earlier gate-1 -- an AUTO decision must always target the current gate, not
    # a stale one from earlier in the same conversation.
    assert calls
    assert calls[0]["expected_step_id"] == "gate-2"
    assert calls[0]["expected_step_id"] != "gate-1"


# -- Local dictionary prose is withheld; existing AUTO safety still applies. --


def test_decide_gate_blocks_high_risk_confirm_when_dictionary_prose_is_withheld():
    """Withholding local dictionary prose must retain the risk-based halt."""
    fake = _FakeLLM(action="confirm", reason="拼接结果正常，继续")
    gate = {
        "content": "请确认拼接去重结果",
        "metadata": {
            "dedup": {
                "strategies": {"phone_md5": "keep_first"},
                "dictionary": {"phone_md5": "手机号MD5", "als_m3_id_nbank_orgnum": "近3个月非银机构数"},
            },
            "gate_envelope": {
                "kind": "gate",
                "target_step_id": "confirm-join",
                "allowed_actions": ["confirm", "halt"],
                "risk_flags": ["irreversible_dedup_merge"],
            },
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "irreversible_dedup_merge" in decision["reason"]
    prompt = fake.calls[0]["user_prompt"]
    assert "手机号MD5" not in prompt
    assert "近3个月非银机构数" not in prompt
    assert json.loads(prompt)["gate"]["risk_flags"] == ["irreversible_dedup_merge"]


def test_decide_gate_blocks_undeclared_adjust_when_dictionary_prose_is_withheld():
    """The typed control boundary still blocks an undeclared parameter."""
    fake = _FakeLLM(action="adjust", reason="业务含义提示我应该放宽阈值")
    fake._payload = json.dumps({
        "action": "adjust",
        "confidence": 0.9,
        "reason": "业务含义提示我应该放宽阈值",
        "params": {"n_trials": 200},
    })
    gate = {
        "content": "特征筛选完成",
        "metadata": {
            "screen": {
                "leakage": [],
                "suspected": [],
                "unusable": [],
                "dictionary": {"als_m3_id_nbank_orgnum": "近3个月非银机构数"},
            },
            "gate_envelope": {
                "kind": "gate",
                "target_step_id": "gate-screen",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [],
            },
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "未声明的调整参数:n_trials" in decision["reason"]
    prompt = fake.calls[0]["user_prompt"]
    assert "近3个月非银机构数" not in prompt
    assert json.loads(prompt)["gate"]["controls"] == []


# -- LT-11 (B.3): AUTO decisions are explainable ------------------------------
def test_auto_confirm_decision_carries_safety_rationale():
    """A surviving AUTO confirm on a low-risk gate carries a safety_rationale
    explaining WHY it was safe to auto-confirm (no human-review risk or broad reset), and the
    rendered decision message surfaces it."""
    from marvis.agent.turn_handlers import _auto_decision_content

    fake = _FakeLLM(action="confirm", reason="结果正常")
    gate = {"content": "特征筛选完成", "metadata": {"kind": "screen"}}

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "confirm"
    assert "可自动确认" in decision["safety_rationale"]
    assert "gate 类型" not in decision["safety_rationale"]
    assert "screen" not in decision["safety_rationale"]
    content = _auto_decision_content(decision)
    assert "为何可自动确认" in content
    assert "未触发需人工复核的风险标记" in content


def test_auto_halt_decision_content_cites_specific_risk_flag_code():
    """A halt forced by a declared risk flag names the specific risk_flag code in
    its reason (B.3: halt引用具体 risk_flag code), and the rendered message keeps it."""
    from marvis.agent.turn_handlers import _auto_decision_content

    fake = _FakeLLM(action="confirm", reason="上线发布可以继续")
    gate = {
        "content": "请选择最终 champion 模型并发布",
        "metadata": {
            "gate_envelope": {
                "kind": "post_training_action",
                "target_step_id": "select-final-model",
                "allowed_actions": ["confirm", "halt"],
                "risk_flags": ["production_deploy_champion_model"],
            }
        },
    }

    decision = decide_gate(fake, gate=gate)

    assert decision["action"] == "halt"
    assert "production_deploy_champion_model" in decision["reason"]
    # a halt carries no safety_rationale (only a surviving confirm does).
    assert "safety_rationale" not in decision
    content = _auto_decision_content(decision)
    assert "production_deploy_champion_model" in content
    assert "为何可自动确认" not in content


# -- P0-3: an AUTO action that does not take effect must say so ---------------


def _auto_halt_codes(repo) -> list[str]:
    return [
        message["metadata"].get("code")
        for message in repo.messages
        if message["metadata"].get("kind") == "auto_halt"
    ]


def test_agent_autodrive_stops_when_confirm_leaves_the_same_gate_open(monkeypatch):
    calls = []
    repo = _TokenRepo()

    def fake_turn(runtime, repo_, task, **kwargs):
        calls.append(kwargs)
        # The driver returned normally but re-presented the identical gate.
        repo_.messages.append(dict(repo_.messages[0]))
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)

    agent_autodrive_turn(
        SimpleNamespace(), repo, task, client=_FakeLLM(action="confirm", reason="继续")
    )

    assert len(calls) == 1, "the same confirm must not be replayed until the budget runs out"
    assert _auto_halt_codes(repo) == ["auto_action_no_progress"]
    assert repo.messages[-1]["metadata"]["kind"] == "auto_halt"


def test_agent_autodrive_reports_driver_rejection_instead_of_raising(monkeypatch):
    from marvis.agent.plan_driver import DriverError

    def fake_turn(runtime, repo_, task, **kwargs):
        raise DriverError("gate token is stale")

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    repo = _TokenRepo()
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)

    agent_autodrive_turn(
        SimpleNamespace(), repo, task, client=_FakeLLM(action="confirm", reason="继续")
    )

    assert _auto_halt_codes(repo) == ["auto_confirm_rejected"]
    assert "gate token is stale" not in repo.messages[-1]["content"]
    assert "gate token is stale" in repo.messages[-1]["metadata"]["error_diagnostic"]["technical_detail"]


def test_agent_autodrive_reports_replan_without_a_plan(monkeypatch):
    monkeypatch.setitem(
        DRIVER_TURN_FUNCS,
        TASK_TYPE_MODELING,
        lambda *args, **kwargs: pytest.fail("replan must not reach turn_fn"),
    )
    repo = _TokenRepo()
    repo.messages[0]["metadata"]["gate_envelope"] = {
        "kind": "screen",
        "target_step_id": "gate-1",
        "allowed_actions": ["confirm", "replan", "halt"],
    }
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _SequencedLLM([
        json.dumps({
            "action": "replan",
            "reason": "结构要改",
            "replan_goal": "重规划当前步骤",
            "confidence": 0.9,
        })
    ])

    agent_autodrive_turn(SimpleNamespace(settings=None), repo, task, client=client)

    decisions = [m for m in repo.messages if m["metadata"].get("intent") == "agent_decision"]
    assert decisions[-1]["metadata"]["action"] == "replan"
    assert _auto_halt_codes(repo) == ["auto_replan_without_plan"]


def test_agent_autodrive_reports_adjust_without_values(monkeypatch):
    monkeypatch.setitem(
        DRIVER_TURN_FUNCS,
        TASK_TYPE_MODELING,
        lambda *args, **kwargs: pytest.fail("an empty adjust must not reach turn_fn"),
    )
    repo = _TokenRepo()
    repo.messages[0]["metadata"]["gate_envelope"] = {
        "kind": "screen",
        "target_step_id": "gate-1",
        "allowed_actions": ["confirm", "adjust", "halt"],
        "controls": [{"id": "leakage_ks", "kind": "number"}],
    }
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)
    client = _SequencedLLM([
        json.dumps({"action": "adjust", "reason": "想调一下", "confidence": 0.9})
    ])

    agent_autodrive_turn(SimpleNamespace(), repo, task, client=client)

    assert _auto_halt_codes(repo) == ["auto_adjust_without_values"]


def test_agent_autodrive_keeps_going_when_a_rerun_gate_only_differs_in_metadata(monkeypatch):
    """A re-run step often keeps its generic prompt text; run_seq and the result
    tables in the metadata are what changed. That is progress, not a stuck gate."""
    calls = []
    repo = _TokenRepo()
    repo.messages[0]["metadata"]["run_seq"] = 0

    def fake_turn(runtime, repo_, task, **kwargs):
        calls.append(kwargs)
        rerun = dict(repo_.messages[0])
        rerun["metadata"] = {**repo_.messages[0]["metadata"], "run_seq": len(calls)}
        repo_.messages.append(rerun)
        return {"status": "ok"}

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, fake_turn)
    monkeypatch.setattr(
        "marvis.agent.turn_handlers.shared._auto_gate_budget", lambda runtime, task_id: 3
    )
    task = SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING)

    agent_autodrive_turn(
        SimpleNamespace(), repo, task, client=_FakeLLM(action="confirm", reason="继续")
    )

    assert len(calls) == 3
    assert _auto_halt_codes(repo) == []
    assert repo.messages[-1]["metadata"]["intent"] == "agent_budget_exhausted"


# -- severe platform findings stop an AUTO confirm ----------------------------


def _confirming_llm():
    return _SequencedLLM([json.dumps({"action": "confirm", "reason": "看起来正常", "confidence": 0.95})])


@pytest.mark.parametrize(
    ("gate", "expected_fragment"),
    [
        (
            {"content": "特征筛选完成", "metadata": {"screen": {"leakage": [["leak_col", 0.55, "x"]]}}},
            "疑似硬泄漏",
        ),
        (
            {"content": "拼接完成，⚠ 行数发生变化", "metadata": {}},
            "行数发生变化",
        ),
        (
            {"content": "拼接预览", "metadata": {"dedup": {"needs_dedup": ["bureau"]}}},
            "dedup",
        ),
        (
            {
                "content": "拼接预览",
                "metadata": {
                    "tables": [
                        {"title": "t", "columns": ["特征表", "膨胀"], "rows": [["bureau", "⚠ 是"]]}
                    ]
                },
            },
            "膨胀风险",
        ),
    ],
    ids=["hard_leakage", "row_count_changed", "same_key_conflict", "fanout_table"],
)
def test_auto_confirm_halts_on_severe_platform_finding(gate, expected_fragment):
    decision = decide_gate(_confirming_llm(), gate=gate)

    assert decision["action"] == "halt"
    assert expected_fragment in decision["reason"]


def test_auto_confirm_survives_routine_platform_findings():
    """Unusable or merely suspicious features and a low match rate are advisory;
    halting on them would stop AUTO at nearly every screening gate."""
    gate = {
        "content": "特征筛选完成",
        "metadata": {
            "screen": {"leakage": [], "suspected": [["s", 0.3, "x"]], "unusable": [["u", "x"]]},
            "tables": [{"title": "t", "columns": ["特征表", "命中率"], "rows": [["bureau", "5%"]]}],
        },
    }

    assert decide_gate(_confirming_llm(), gate=gate)["action"] == "confirm"


def test_auto_adjust_through_declared_control_is_not_stopped_by_severe_finding():
    """Resolving a same-key conflict by choosing a dedup strategy is the designed
    AUTO path; only a bare confirm of the unresolved conflict is refused."""
    gate = {
        "content": "拼接预览",
        "metadata": {
            "dedup": {"needs_dedup": ["bureau"]},
            "gate_envelope": {
                "kind": "join",
                "target_step_id": "gate-1",
                "allowed_actions": ["confirm", "adjust", "halt"],
                "controls": [{"id": "dedup_strategies", "kind": "object"}],
            },
        },
    }
    llm = _SequencedLLM([
        json.dumps({
            "action": "adjust",
            "reason": "按最新记录去重",
            "confidence": 0.9,
            "dedup_strategies": {"bureau": "latest"},
        })
    ])

    decision = decide_gate(llm, gate=gate)

    assert decision["action"] == "adjust"
    assert decision["dedup_strategies"] == {"bureau": "latest"}
