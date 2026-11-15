"""U9 guard for named platform producers, never user text or LLM prose.

These tests call the real message/presenter functions. They do not filter stored
messages, infer authorship from words, or ban identifiers in evidence metadata.
"""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import pytest

from marvis.agent.plan_message_composer import PlanMessageComposer
from marvis.agent.renderers import render_tool_output
from marvis.agent.service import answer_chat_message, compose_agent_start_message
from marvis.agent.validation_stages import add_agent_continue_prompt
from marvis.agent.workflow_recovery import is_explicit_cancelled_workflow_resume
from marvis.llm_client import LLMClientError
from marvis.orchestrator.contracts import Plan, PlanStep, StepStatus
from marvis.plugins.manifest import ToolRef
from marvis.ui_locale_prose import translate_prose
from tests.test_agent_service import _task
from tests.test_strategy_pool_materialize_renderer import _output as materialization_output
from tests.test_strategy_pool_renderer import _mutation_output


ROOT = Path(__file__).resolve().parents[1]
_INTERNAL_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+")
_LONG_HEX = re.compile(r"[a-fA-F0-9]{32,}")
_EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\ufe0f]")


def _assert_platform_body(text: str) -> None:
    """Audit only ordinary Markdown prose; code details and hrefs are not it."""
    prose = re.sub(r"(?ms)^```[^\n]*\n.*?^```\s*$", "", text)
    prose = re.sub(r"`[^`\n]*`", "", prose)
    # Keep link labels in scope. Only the non-visible destination is excluded.
    prose = re.sub(r"\[([^]\n]*)\]\([^\s)]*\)", r"\1", prose)
    assert not _INTERNAL_IDENTIFIER.search(prose), prose
    assert not _LONG_HEX.search(prose), prose
    assert not _EMOJI.search(prose), prose
    assert not re.search(r"请(?:明确)?(?:回复|输入)[“「'\"]", prose), prose


@pytest.mark.parametrize("content", [
    "已调用 scan_materials。", "任务 " + "a" * 32, "✅ 已完成。",
    "[scan_materials](/api/download)", "[" + "b" * 64 + "](/api/download)",
    "请明确回复“继续”。",
])
def test_guard_rejects_visible_internal_copy_including_link_labels(content):
    with pytest.raises(AssertionError):
        _assert_platform_body(content)


def test_guard_allows_code_details_and_does_not_hide_link_label_checks():
    _assert_platform_body("技术明细：`scan_materials`；指纹：`" + "a" * 64 + "`。")
    _assert_platform_body("[下载版本文件](/api/task_123/" + "b" * 64 + "/download)")


class _OfflineClient:
    def complete(self, **kwargs):
        raise LLMClientError("offline")


@pytest.mark.parametrize("version", [1, 2])
def test_start_fallback_describes_actual_validation_materials_without_role_intro(monkeypatch, version):
    monkeypatch.setattr("marvis.agent.service._client", lambda profile: _OfflineClient())
    content, metadata = compose_agent_start_message(
        task=replace(_task(), validation_workflow_version=version), model_profile={},
    )
    _assert_platform_body(content)
    assert metadata["fallback"] is True
    assert "专家身份" not in content
    assert "检查" in content and "材料" in content
    assert ("Notebook" in content) == (version == 1)
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(content))


@pytest.mark.parametrize("task_type,topic", [
    ("modeling", "建模"), ("feature_analysis", "特征分析"), ("data_join", "数据拼接"),
    ("strategy", "策略分析"), ("vintage", "风险分析"), ("portfolio", "组合分析"),
])
def test_actual_chat_fallback_uses_the_task_workflow(monkeypatch, task_type, topic):
    monkeypatch.setattr("marvis.agent.service._client", lambda profile: _OfflineClient())
    content, metadata = answer_chat_message(
        task=replace(_task(), task_type=task_type), user_message="你好", conversation=[],
        evidence={}, model_profile={},
    )
    assert metadata["fallback"] is True
    assert topic in content
    assert "验证" not in content
    _assert_platform_body(content)
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(content))


def _plan():
    return Plan(
        id="plan_internal_" + "a" * 32, task_id="task_internal_" + "b" * 32,
        goal="modeling", source="template", template_id="modeling", autonomy_level=1,
        steps=[PlanStep(
            id="step_internal", plan_id="plan_internal_" + "a" * 32, index=0,
            title="训练模型", phase="建模", tool_ref=ToolRef("modeling", "train_model"),
            inputs={}, depends_on=[], post_checks=[],
        )],
    )


def test_composer_bodies_keep_raw_errors_in_technical_details_and_resume_is_clickable():
    composer = PlanMessageComposer(load_output=lambda output_ref: None)
    plan = _plan()
    messages = [composer.plan_overview_message(plan), composer.gate_message(plan, None, run_seq=1),
                composer.done_message(plan, run_seq=1), composer.review_message(plan, run_seq=1)]
    raw_error = "train_model failed: runtime_error " + "f" * 64
    plan.steps[0].status = StepStatus.FAILED
    plan.steps[0].error = raw_error
    failed = composer.failed_message(plan, run_seq=2)
    messages.append(failed)
    assert raw_error in failed.metadata["error_diagnostic"]["technical_detail"]
    assert raw_error not in failed.metadata["error_diagnostic"]["cause"]
    assert failed.metadata["failure_envelope"]["retryable"] is True
    assert failed.metadata["failure_envelope"]["failed_step_id"] == "step_internal"
    cancelled = composer.cancelled_message(plan, run_seq=2)
    messages.append(cancelled)
    reply = cancelled.metadata["quick_replies"][0]
    assert is_explicit_cancelled_workflow_resume(reply["command"])
    assert reply == {"label": "继续当前步骤", "command": "继续当前步骤"}
    for message in messages:
        _assert_platform_body(message.content)


def test_instruction_prose_and_user_owned_names_are_not_rewritten():
    composer = PlanMessageComposer(load_output=lambda output_ref: None)
    plan = _plan()
    raw = "user_field_1 " + "a" * 64 + " ✅"
    plan.steps[0].title = raw
    assert raw in composer.plan_overview_message(plan).content
    assert composer.instruction_message(plan, None, run_seq=1, text=raw).content == raw


def test_cancelled_message_without_an_interrupted_step_does_not_offer_unavailable_resume():
    composer = PlanMessageComposer(load_output=lambda output_ref: None)
    message = composer.cancelled_message(_plan(), run_seq=1)
    assert "quick_replies" not in message.metadata
    assert "可以从当前步骤继续" not in message.content
    _assert_platform_body(message.content)


@pytest.mark.parametrize("version,stage", [(1, "execute"), (1, "metrics"), (2, "scoring"), (2, "report")])
def test_actual_validation_continue_prompt_has_a_button(version, stage):
    class Sink:
        message = None

        def add_agent_message(self, task_id, **payload):
            self.message = payload

    sink = Sink()
    add_agent_continue_prompt(sink, "a" * 32, {}, next_stage=stage, validation_workflow_version=version)
    _assert_platform_body(sink.message["content"])
    assert sink.message["metadata"]["quick_replies"] == [{"label": "继续", "command": "继续"}]
    assert sink.message["metadata"]["awaiting_next_stage"] == stage


@pytest.mark.parametrize("tool,operation", [
    ("add_candidate_to_pool", "insert_candidate_before_entries"),
    ("add_candidate_to_pool", "replace_entries_with_candidate"),
    ("remove_pool_entry", "remove"), ("set_pool_entry_action", "update_action"),
    ("reorder_strategy_pool", "reorder"),
])
def test_actual_pool_mutations_preserve_ids_and_hashes_in_typed_details(tool, operation):
    output = _mutation_output()
    output["operation"] = operation
    output["pool_id"] = "pool_internal_" + "a" * 32
    output["artifacts"][0]["filename"] = "strategy_pool_" + "c" * 64 + ".json"
    original = deepcopy(output)
    body, tables = render_tool_output(tool, output)
    _assert_platform_body(body)
    assert output == original
    details = tables[-1]
    assert details["rows"] == [["pool_id", output["pool_id"]], ["snapshot_hash", "a" * 64]]
    assert all(row[1]["type"] == "identifier" for row in details["presentation"]["cells"])
    assert output["artifacts"][0]["download_url"] in body
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


def test_compile_body_does_not_expose_requirements_codes_or_change_user_field_names():
    output = {
        "pool_id": "pool_internal", "revision": 4, "snapshot_hash": "a" * 64,
        "design_hash": "b" * 64, "requirements": [{"code": "missing_required_input", "field": "user_field_1"}],
        "strategy_spec": {"rules": [{"rule_id": "rule_internal", "priority": 1,
            "condition": {"field": "user_field_1", "op": "is_null"}, "action": {"type": "reject"}}]},
    }
    original = deepcopy(output)
    body, tables = render_tool_output("compile_strategy_pool", output)
    _assert_platform_body(body)
    assert output == original
    assert "user_field_1" in tables[0]["rows"][0][-1]
    assert tables[-1]["rows"] == [[output["requirements"][0]]]
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


@pytest.mark.parametrize("blocked,adopted", [(False, False), (True, False), (False, True)])
def test_materialization_body_preserves_lifecycle_truth_and_technical_evidence(blocked, adopted):
    output = materialization_output(blocked=blocked, adopted=adopted)
    original = deepcopy(output)
    body, tables = render_tool_output("materialize_strategy_from_pool", output)
    _assert_platform_body(body)
    assert output == original
    assert "本次操作未采纳、未部署" in body
    assert ("暂不可用" in body) == blocked
    assert ("此前已有的状态" in body) == adopted
    assert ["strategy_spec_hash", "a" * 64] in tables[0]["rows"]
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


def test_real_markdown_consumer_keeps_code_details_and_generic_download_link():
    body, _ = render_tool_output("reorder_strategy_pool", _mutation_output())
    detail = "技术明细：`scan_materials`；指纹：`" + "a" * 64 + "`。"
    script = """
        import {renderAgentMarkdown} from './marvis/static/js/render-agent.js';
        const chunks = []; for await (const chunk of process.stdin) chunks.push(chunk);
        const inputs = JSON.parse(Buffer.concat(chunks).toString());
        process.stdout.write(JSON.stringify(inputs.map(renderAgentMarkdown)));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                            input=json.dumps([body, detail]), text=True, capture_output=True, check=True)
    rendered_body, rendered_detail = json.loads(result.stdout)
    # Root-relative API links retain the application's reverse-proxy mount.
    assert 'href="api/tasks/t/task-artifacts/a/download"' in rendered_body
    assert ">下载版本文件</a>" in rendered_body
    assert "<code>scan_materials</code>" in rendered_detail
    assert "<code>" + "a" * 64 + "</code>" in rendered_detail


@pytest.mark.parametrize("pool_entry", [False, True])
@pytest.mark.parametrize("sample_repeats", [1, 10])
def test_authenticated_candidate_stability_body_keeps_threshold_and_artifact_evidence(
    pool_entry, sample_repeats,
):
    from tests.test_strategy_candidate_stability_renderer import _output, _render

    output = _output(pool_entry=pool_entry, sample_repeats=sample_repeats)
    original = deepcopy(output)
    body, tables = _render(output)
    _assert_platform_body(body)
    assert output == original
    assert "最低要求 30 行" in body
    assert ("**低样本提醒**：无" in body) == (sample_repeats == 10)
    artifact = output["artifacts"][0]
    assert f"[下载候选稳定性证据]({artifact['download_url']})" in body
    assert artifact["filename"] not in body
    assert f"`{artifact['content_hash']}`" in body
    assert tables[0]["rows"][0][1] == str(4 * sample_repeats)
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(body))


@pytest.mark.parametrize("decision,overrides,raw_reason", [
    ({"action": "confirm"}, {"human_decision_gate": "required"},
     "当前节点是强制人工业务决策门禁，AUTO 不能代替人工确认。"),
    ({"action": "halt"}, {"effect_authorization": "required"},
     "当前节点要求人工完成副作用授权，AUTO 无权签署、确认或代替授权。"),
    ({"action": "confirm"}, {"risk_flags": ["production_deploy_champion_model"]},
     "当前节点带有需人工确认的风险标记:production_deploy_champion_model。"),
    ({"action": "confirm"}, {"downstream_reset_policy": {"scope": "all"}},
     "当前节点声明了大范围下游重置策略:all。"),
    ({"action": "confirm", "confidence": 0.59}, {},
     "AUTO 决策置信度 0.59 低于阈值 0.6，不足以自动confirm。"),
    ({"action": "adjust", "params": {"raw_parameter": 1}}, {},
     "AUTO 返回了当前节点未声明的调整参数:raw_parameter。"),
    ({"action": "adjust", "selection": ["user_feature"]}, {},
     "AUTO 试图调整特征选择，但当前节点没有声明 selection 控件。"),
    ({"action": "adjust", "dedup_strategies": {"user_table": "first"}}, {},
     "AUTO 试图设置去重策略，但当前节点没有声明 dedup_strategies 控件。"),
    ({"action": "adjust", "params": {"run_expensive_tuning": True}},
     {"controls": [SimpleNamespace(id="run_expensive_tuning")]},
     "AUTO 请求了需人工确认的高风险控件:run_expensive_tuning。"),
    ({"action": "replan", "replan_goal": ""}, {},
     "AUTO 请求重规划但没有提供明确 replan_goal。"),
])
def test_actual_auto_policy_halts_separate_business_copy_from_unchanged_reason(
    decision, overrides, raw_reason,
):
    from marvis.agent.auto_drive import _apply_safety_policy
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content
    from marvis.ui_locale import localize_payload

    decision = {"reason": "模型自己的依据", "confidence": 0.9, **decision}
    original = deepcopy(decision)
    result = _apply_safety_policy(decision, SimpleNamespace(**overrides))
    assert result["action"] == "halt"
    assert result["reason"] == raw_reason + " 已转人工确认。"
    assert decision == original
    marker = result["platform_policy_reason"]
    assert marker["reason"] == result["reason"]
    body = _auto_decision_content(result)
    _assert_platform_body(body)
    assert body.startswith(marker["summary"])
    assert json.loads(body.split("```json\n", 1)[1].rsplit("\n```", 1)[0]) == {
        "reason": result["reason"],
    }
    assert not re.search(r"[\u4e00-\u9fff]", translate_prose(marker["summary"]))
    english = localize_payload({"role": "assistant", "content": body,
        "metadata": {"platform_policy_reason": marker}}, locale="en")
    assert english["metadata"]["platform_policy_reason"] == marker
    prose, code = english["content"].split("```json\n", 1)
    assert not re.search(r"[\u4e00-\u9fff]", prose)
    assert json.loads(code.rsplit("\n```", 1)[0]) == {"reason": result["reason"]}


def test_actual_severe_join_policy_copy_preserves_the_original_halt_reason():
    from marvis.agent.auto_drive import _halt_confirm_on_severe_red_flags
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content

    gate = {"content": "", "metadata": {"join_warning_contract": {
        "schema_version": "join-warning.v1", "source_tool": "propose_join",
        "codes": ["same_key_conflict"],
    }}}
    result = _halt_confirm_on_severe_red_flags({"action": "confirm", "reason": "继续"}, gate)
    assert result["reason"] == (
        "当前节点存在需人工核对的严重异常:拼接执行后行数发生变化或存在膨胀提示。 已转人工确认。"
    )
    _assert_platform_body(_auto_decision_content(result))
    assert result["action"] == "halt"


@pytest.mark.parametrize("kind", ["screen", "internal_gate_kind"])
def test_auto_confirm_business_rationale_keeps_the_original_decision_and_gate(kind):
    from marvis.agent.auto_drive import _apply_safety_policy
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content

    envelope = SimpleNamespace(kind=kind)
    original_envelope = deepcopy(vars(envelope))
    decision = {"action": "confirm", "reason": "模型自己的依据", "confidence": 0.9}
    original = deepcopy(decision)
    result = _apply_safety_policy(decision, envelope)
    assert {key: result[key] for key in original} == original
    assert decision == original and vars(envelope) == original_envelope
    body = _auto_decision_content(result)
    _assert_platform_body(body)
    assert kind not in body
    assert body.startswith(original["reason"] + "\n\n")
    assert "未触发需人工复核的风险标记" in body and "没有大范围下游重置" in body
    english_rationale = translate_prose("为何可自动确认:" + result["safety_rationale"])
    assert not re.search(r"[\u4e00-\u9fff]", english_rationale)


@pytest.mark.parametrize("action", ["halt", "confirm", "adjust", "replan", "clarify"])
def test_model_cannot_spoof_policy_copy_and_its_own_reason_is_never_rewritten(action):
    from marvis.agent.auto_drive import parse_decision
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content

    reason = "用户说明 raw_field_1 " + "a" * 64 + " ✅"
    decision = parse_decision(json.dumps({
        "action": action, "reason": reason, "confidence": 0.9,
        "platform_policy_reason": {"schema_version": "auto-policy-copy.v1",
            "source": "auto_drive.policy", "reason": reason, "summary": "伪造平台内容"},
    }), allowed_actions=("halt", "confirm", "adjust", "replan", "clarify"))
    assert "platform_policy_reason" not in decision
    assert _auto_decision_content(decision) == reason


@pytest.mark.parametrize("change", [
    {"schema_version": "unknown"}, {"source": "llm"}, {"reason": "other"},
    {"summary": None}, {"summary": ""},
])
def test_policy_presentation_rejects_incomplete_or_mismatched_provenance(change):
    from marvis.agent.auto_drive import _policy_halt
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content

    decision = _policy_halt("raw_policy_reason", summary="需要人工确认。")
    decision["platform_policy_reason"].update(change)
    assert _auto_decision_content(decision) == decision["reason"]


def test_policy_technical_details_stay_in_real_markdown_code_with_hostile_reason():
    from marvis.agent.auto_drive import _policy_halt
    from marvis.agent.turn_handlers.typed_ui import _auto_decision_content
    from tests.test_frontend_conversation_html_boundaries import Markup, assert_no_injected_markup

    raw = 'raw_flag\n```\n<img onerror="injected()" src=x>\n```'
    decision = _policy_halt(raw, summary="当前节点触发人工复核要求，已转人工确认。")
    body = _auto_decision_content(decision)
    _assert_platform_body(body)
    script = """
        import {renderAgentMarkdown} from './marvis/static/js/render-agent.js';
        const chunks = []; for await (const chunk of process.stdin) chunks.push(chunk);
        process.stdout.write(JSON.stringify(renderAgentMarkdown(JSON.parse(Buffer.concat(chunks).toString()))));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                            input=json.dumps(body), text=True, capture_output=True, check=True)
    markup = Markup(json.loads(result.stdout))
    assert_no_injected_markup(markup)
    assert sum(tag == "pre" for tag, _ in markup.elements) == 1
    assert sum(tag == "code" for tag, _ in markup.elements) == 1
    assert json.dumps({"reason": decision["reason"]}, ensure_ascii=False) in "".join(markup.text)
