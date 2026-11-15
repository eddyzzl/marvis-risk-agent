"""U9 follow-up: real Pool impact and JOIN/AUTO safety consumers."""

from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import pytest

from marvis.agent.auto_drive import _extract_red_flags, _halt_confirm_on_severe_red_flags
from marvis.agent.plan_driver import DriverError
from marvis.agent.plan_message_composer import PlanMessageComposer
from marvis.agent.renderers import render_tool_output
from marvis.agent.turn_handlers import DRIVER_TURN_FUNCS, agent_autodrive_turn
from marvis.agent.workflow_insights import build_workflow_insight_context
from marvis.domain import TASK_TYPE_DATA_JOIN, TASK_TYPE_MODELING
from marvis.llm_client import LLMClientError
from marvis.orchestrator.contracts import StepStatus
from marvis.packs.strategy.pool_impact_tools import run_measure_pool_impact
from marvis.ui_locale_prose import translate_prose
from tests.test_agent_autodrive import _FakeLLM, _TokenRepo
from tests.test_agent_platform_copy import _assert_platform_body, _plan
from tests.test_strategy_pool_impact_tools import _setup as impact_setup


def test_canonical_pool_impact_body_keeps_runtime_flags_and_hashes_in_details(tmp_path):
    fixture = impact_setup(tmp_path)
    output = run_measure_pool_impact(fixture["request"], fixture["ctx"], fixture["runtime"])
    original = deepcopy(output)
    body, tables = render_tool_output("measure_pool_impact", output)
    assert "策略池影响测算完成" in body
    _assert_platform_body(body)
    assert output == original
    details = tables[-1]
    assert details["title"] == "影响测算来源明细"
    rows = dict(details["rows"])
    assert rows["content_hash"] == output["assessment"]["content_hash"]
    assert rows["lifecycle"] == output["assessment"]["lifecycle"]
    assert rows["lifecycle"]["creates_strategy"] is False
    assert "尚未完成独立验证" in body
    assert "未创建或修改策略、未采纳、未部署" in body
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


@pytest.mark.parametrize("joined_rows", [100, 125])
def test_join_execute_body_remains_truthful_and_auto_keeps_row_change_halt(joined_rows):
    body, tables = render_tool_output("execute_join", {
        "anchor_rows": 100, "joined_rows": joined_rows,
        "per_table": [{"feature_name": "user_feature_table", "match_rate": 0.9,
                       "new_columns": 1, "new_columns_null_rate": 0.1}],
    })
    _assert_platform_body(body)
    gate = {"content": body, "metadata": {"tables": tables}}
    decision = _halt_confirm_on_severe_red_flags({"action": "confirm"}, gate)
    assert decision["action"] == ("confirm" if joined_rows == 100 else "halt")
    context = build_workflow_insight_context(TASK_TYPE_DATA_JOIN, stage="done",
                                             metadata=gate["metadata"], content=body)
    assert context is not None
    assert any("125" in risk for risk in context["risks"]) == (joined_rows == 125)
    assert tables[0]["rows"][0][0] == "user_feature_table"


def test_join_key_alternatives_and_reconciliation_keep_words_without_decorative_emoji():
    body, _ = render_tool_output("propose_join", {
        "joins": [{"feature_id": "user_feature", "diagnostics": {
            "feature_key_unique": True, "fan_out_detected": False,
            "key_alternatives": [{"key_pairs": [["mobile", "phone"]]}],
        }}],
        "reconcile_summary": {"red_flags": [{"message": "两条独立核对路径的结果存在分歧。"}]},
    })
    _assert_platform_body(body)
    assert "多种候选" in body and "分歧" in body


@pytest.mark.parametrize("warning", ["conflict", "fingerprint", "dtype"])
def test_join_warning_body_uses_structured_contract_without_losing_its_safety_halt(warning):
    diagnostics = {"match_rate": 0.9, "feature_key_unique": True, "fan_out_detected": False}
    keys = [{"anchor_col": "id", "feature_col": "id", "transform_side": "both"}]
    if warning == "conflict":
        diagnostics["conflict_report"] = {"n_conflict_keys": 1}
    elif warning == "fingerprint":
        keys[0]["transform_side"] = "feature"
    else:
        diagnostics["key_dtype_divergences"] = [{"level": "red"}]
    body, tables = render_tool_output("propose_join", {
        "joins": [{"feature_name": "特征表", "key_pairs": keys, "diagnostics": diagnostics}],
    })
    _assert_platform_body(body)
    gate = {"content": body, "metadata": {"tables": tables,
        "join_warning_contract": tables[0]["join_warning_contract"]}}
    assert "拼接执行后行数发生变化或存在膨胀提示" in _extract_red_flags(gate)
    assert _halt_confirm_on_severe_red_flags({"action": "confirm"}, gate)["action"] == "halt"


@pytest.mark.parametrize("field", ["needs_dtype_ack", "needs_dedup"])
def test_join_confirmation_warning_preserves_user_names_and_pending_choice(field):
    output = {field: ["user_field_1"]}
    original = deepcopy(output)
    body, _ = render_tool_output("confirm_join", output)
    _assert_platform_body(body)
    assert output == original
    assert "`user_field_1`" in body
    assert "回复" not in body
    if field == "needs_dtype_ack":
        assert "下方可用的修复操作" in body
        assert "无法安全确认" in body and "按字符串重新导入" in body
    else:
        assert "为每张特征表选择去重策略" in body
        assert "点击「应用去重并确认」" in body
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


def test_auto_rejection_body_keeps_raw_driver_error_only_in_diagnostic_details(monkeypatch):
    raw_error = "stale_gate_token " + "f" * 64
    calls = []

    def reject(*args, **kwargs):
        calls.append(kwargs)
        raise DriverError(raw_error)

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING, reject)
    repo = _TokenRepo()
    agent_autodrive_turn(SimpleNamespace(), repo, SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING),
                        client=_FakeLLM())
    message = repo.messages[-1]
    _assert_platform_body(message["content"])
    assert len(calls) == 1
    assert message["metadata"]["code"] == "auto_confirm_rejected"
    assert message["metadata"]["error_diagnostic"]["technical_detail"] == raw_error


def test_auto_llm_failure_does_not_execute_and_keeps_diagnostic_details(monkeypatch):
    raw_error = "model_request_failed " + "a" * 32

    class FailingClient:
        def complete(self, **kwargs):
            raise LLMClientError(raw_error)

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING,
                        lambda *args, **kwargs: pytest.fail("a failed decision cannot execute"))
    repo = _TokenRepo()
    agent_autodrive_turn(SimpleNamespace(), repo, SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING),
                        client=FailingClient())
    message = repo.messages[-1]
    _assert_platform_body(message["content"])
    assert message["metadata"]["intent"] == "agent_error"
    assert message["metadata"]["error_diagnostic"]["technical_detail"] == raw_error


def test_auto_audit_failure_keeps_the_same_governance_halt_without_emoji(monkeypatch, tmp_path):
    from marvis.agent.turn_handlers import dispatch

    monkeypatch.setitem(DRIVER_TURN_FUNCS, TASK_TYPE_MODELING,
                        lambda *args, **kwargs: pytest.fail("an unaudited decision cannot execute"))
    monkeypatch.setattr(dispatch, "build_memory_anchor", lambda *args, **kwargs: {"lines": [], "references": []})
    monkeypatch.setattr(dispatch, "AgentMemoryStore", lambda *args, **kwargs: object())

    def fail_audit(*args, **kwargs):
        raise OSError("audit_store_unavailable")

    monkeypatch.setattr(dispatch, "audit_agent_memory_use_from_store", fail_audit)
    repo = _TokenRepo()
    agent_autodrive_turn(SimpleNamespace(settings=SimpleNamespace(db_path=tmp_path / "db")), repo,
                        SimpleNamespace(id="task-1", task_type=TASK_TYPE_MODELING), client=_FakeLLM())
    message = repo.messages[-1]
    _assert_platform_body(message["content"])
    assert message["metadata"]["code"] == "memory_use_audit_failed"
    assert message["metadata"]["kind"] == "governance_block"
    assert "无审计执行" in message["content"]


@pytest.mark.parametrize("raw_error,shown_cause", [
    ("PMML 导出环境不兼容：不支持 Scikit-Learn 1.9.1；internal_error /tmp/private_path", "模型库、转换器或 Java 环境"),
    ("PMML 导出需要 Java，但 PATH 上找不到 java 可执行文件。JAVA_HOME=/private_path", "找不到可用的 Java"),
    ("PMML 导出所用的 Java 版本过旧，unsupported_class_version /private_path", "Java 版本过旧"),
])
def test_pmml_failure_real_card_keeps_raw_error_only_in_code_details(raw_error, shown_cause):
    raw_error += " " + "a" * 64
    plan = _plan()
    plan.steps[0].title = "导出 PMML"
    plan.steps[0].status = StepStatus.FAILED
    plan.steps[0].error = raw_error
    composer = PlanMessageComposer(load_output=lambda ref: None,
        latest_failed_step_run_error_kind=lambda step_id: "pmml_export_environment")
    message = composer.failed_message(plan, run_seq=1)
    diagnostic = message.metadata["error_diagnostic"]
    _assert_platform_body(message.content)
    assert shown_cause in diagnostic["cause"]
    assert raw_error in diagnostic["technical_detail"]
    assert message.metadata["failure_envelope"]["error_kind"] == "pmml_export_environment"
    assert diagnostic["auto_recoverable"] is False
    script = """
        import {workflowErrorDiagnosticHtml} from './marvis/static/js/v2/workflow_error_card.js';
        const chunks = []; for await (const chunk of process.stdin) chunks.push(chunk);
        process.stdout.write(workflowErrorDiagnosticHtml(JSON.parse(Buffer.concat(chunks).toString())));
    """
    rendered = subprocess.run(["node", "--input-type=module", "-e", script],
        cwd=Path(__file__).resolve().parents[1], input=json.dumps(diagnostic), text=True,
        capture_output=True, check=True).stdout
    primary, technical = rendered.split('<details class="workflow-error-card__technical">', 1)
    assert shown_cause in primary
    _assert_platform_body(re.sub(r"<[^>]+>", "", primary))
    assert raw_error not in primary
    assert "<pre><code>" in technical and raw_error in technical
