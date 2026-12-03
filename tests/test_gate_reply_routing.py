"""Gate replies that mention a reviewed-entry keyword still reach the task driver."""
from types import SimpleNamespace

import pytest

from marvis.agent.turn_handlers import dispatch
from marvis.agent.turn_handlers.contracts import DriverTurnRuntime


@pytest.fixture
def routed(monkeypatch):
    calls = []

    def driver(_runtime, _repo, _task, **kwargs):
        calls.append(kwargs["user_text"])
        return {"status": "ok"}

    for task_type in ("modeling", "feature_analysis", "data_join"):
        monkeypatch.setitem(dispatch._registry_lane.DRIVER_TURN_FUNCS, task_type, driver)
    active = SimpleNamespace(id="plan", status="awaiting_confirm", steps=[])
    monkeypatch.setattr(dispatch.shared_lane, "_active_plan", lambda *_: active)
    monkeypatch.setattr("marvis.agent.turn_handlers.workflow_repair_turn.maybe_handle_command", lambda *a, **k: None)
    monkeypatch.setattr(dispatch.recovery_lane, "_maybe_handle_workflow_recovery_turn", lambda *a, **k: None)
    monkeypatch.setattr(dispatch.labeling_lane, "_maybe_handle_labeling_preplan_confirmation_turn", lambda *a, **k: None)
    for name in ("_maybe_handle_dataset_transform_turn", "_maybe_handle_dataset_export_turn",
                 "_maybe_handle_dataset_analysis_turn"):
        monkeypatch.setattr(dispatch.dataset_turns_lane, name, lambda *a, **k: None)
    monkeypatch.setattr(dispatch.strategy_request_lane, "_maybe_handle_strategy_request_turn", lambda *a, **k: None)
    monkeypatch.setattr(dispatch.adhoc_lane, "_maybe_handle_adhoc_turn", lambda *a, **k: None)
    monkeypatch.setattr(dispatch.semantic_lane, "_maybe_answer_result_question", lambda *a, **k: None)
    return calls


RUNTIME = DriverTurnRuntime(settings=None, plan_repo=None, plan_executor=None, planner=None, plan_validator=None,
                            llm_client=None, tier="test", require_semantic_text_authorization=True)
REPO = SimpleNamespace(list_agent_messages=lambda _task_id: [])


@pytest.mark.parametrize("task_type,text", [
    ("modeling", "确认"),
    ("modeling", "缺失填补改用中位数，其余确认"),
    ("modeling", "先不要做标准化"),
    ("modeling", "这个模型需要校准吗？"),
    ("modeling", "流水特征先不用"),
    ("modeling", "拒绝推断先不做，确认"),
    ("feature_analysis", "相关性诊断以后再看，先确认"),
    ("data_join", "分箱诊断不用，继续"),
])
def test_gate_reply_goes_to_driver(routed, task_type, text):
    task = SimpleNamespace(id="t", task_type=task_type, run_mode="agent")
    dispatch._dispatch_driver_turn(RUNTIME, REPO, task, user_text=text, agent_client=None)
    assert routed == [text]


def test_full_diagnostic_request_with_an_active_plan_is_refused_clearly(routed):
    from marvis.agent.feature_diagnostic_setup import is_feature_diagnostic_start
    from marvis.agent.plan_driver import DriverError

    text = "发起两总体PSI；数据：当前数据；特征：x"
    assert is_feature_diagnostic_start(text)
    task = SimpleNamespace(id="t", task_type="feature_analysis", run_mode="agent")
    with pytest.raises(DriverError, match="特征诊断"):
        dispatch._dispatch_driver_turn(RUNTIME, REPO, task, user_text=text, agent_client=None)
    assert routed == []
