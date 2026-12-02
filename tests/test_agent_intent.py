"""Unit tests for agent intent matchers.

Pure helper tests — no FastAPI app, no LLM, no DB. They guard the
phrasings that route a user reply into the "advance to next stage"
branch instead of the "treat as chat question" branch.
"""

import pytest

from marvis.agent.service import (
    is_agent_advance_intent,
    is_continue_validation_intent,
    is_start_validation_intent,
)


@pytest.mark.parametrize(
    "phrasing",
    [
        # Bare phrasings already supported — regression guards.
        "继续",
        "继续吧",
        "请继续",
        "下一步",
        "继续验证",
        "继续执行",
        # Affix-stripped phrasings already supported.
        "好的继续",
        "先继续吧",
        "请继续吧",
        # The bug report: user types an acknowledgment before "继续验证吧",
        # separated by a Chinese comma. The matcher must still route it as
        # advance-intent, otherwise the agent acknowledges but never starts
        # the next stage.
        "明白了，继续验证吧",
        # Adjacent acknowledged-continue phrasings — same fix should cover.
        "明白了继续验证吧",
        "好的，继续验证",
        "嗯，继续验证",
        "知道了，继续",
        "了解，请继续",
        "收到，继续验证",
        "懂了，继续执行下一步",
    ],
)
def test_continue_intent_recognized(phrasing):
    assert is_continue_validation_intent(phrasing), phrasing
    assert is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        # Explicit negations must keep returning False.
        "不继续",
        "先不继续",
        "暂不继续",
        "不要继续",
        "不要继续验证",
        "别继续",
        "无需继续",
        # Broader negation family: the substring fallback would otherwise
        # return True on these because "继续验证" / "继续执行" appears inside.
        "不需要继续验证吧",
        "不想继续验证",
        "没必要继续验证",
        "不打算继续验证",
        "我不会继续执行下一步",
        "暂时不继续验证",
        # Genuinely chat-only phrasings — questions, comments, no advance.
        "为什么 PMML 比 pickle 好？",
        "Notebook 的 step-1 是什么意思",
        "再帮我解释一下指标计算",
        "",
        "   ",
    ],
)
def test_non_continue_inputs_stay_chat(phrasing):
    assert not is_continue_validation_intent(phrasing), phrasing
    # The advance gate (validation_agent.py:219) is what actually dispatches a
    # run, so a chat-only 继续-family phrasing must also fail the advance gate.
    assert not is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        # Direct start phrases must stay recognized.
        "开始验证",
        "开始模型验证",
        "启动验证",
        "启动模型验证",
        "执行验证",
        "执行模型验证",
        "运行验证",
        "运行模型验证",
        "开始执行",
        "跑起来",
        # Bare affirmative commands.
        "开始",
        "启动",
        "start",
        "run",
        "validate",
        # 吧-suffixed affirmatives — the '吧$' collision decision must keep
        # these True (they are explicit direct_commands, not questions).
        "开始吧",
        "启动吧",
        "运行吧",
        "跑吧",
    ],
)
def test_start_intent_recognized(phrasing):
    assert is_start_validation_intent(phrasing), phrasing
    assert is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        # Negated starts: the substring branch would otherwise fire because
        # "开始验证" appears inside these strings.
        "先别开始验证",
        "先别开始模型验证",
        "不要开始验证",
        "不要开始模型验证",
        "别开始验证",
        "暂不开始验证",
        "不用开始验证",
        "不需要开始验证",
        "先不开始",
        # English negation parity with plan_driver._NEGATED_CONFIRM.
        "do not start validation",
        "don't run validation",
    ],
)
def test_start_negations_stay_chat(phrasing):
    assert not is_start_validation_intent(phrasing), phrasing
    assert not is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        # Interrogatives must route to chat, not launch a run.
        "什么时候开始验证?",
        "什么时候开始验证？",
        "什么时候开始模型验证?",
        "要不要开始验证",
        "要不要开始模型验证",
        "能不能开始验证",
        "开始验证吗？",
        "开始模型验证吗？",
        "现在可以开始验证吗",
    ],
)
def test_start_questions_stay_chat(phrasing):
    assert not is_start_validation_intent(phrasing), phrasing
    assert not is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        # Mentions of starting that ask for an explanation or attach a pending
        # condition. Each contains a direct start phrase as a substring.
        "解释一下开始验证会做哪些检查",
        "开始验证会做哪些检查",
        "为什么要开始验证",
        "开始验证之前先看一下数据",
        "开始验证前需要准备什么材料",
        "如果开始验证，会覆盖之前的结果",
        "等我把 PMML 传上来再开始验证",
        "告诉我开始验证意味着什么",
        "开始验证大概要多久",
        "explain what start validation does",
        # Deferred starts are not a command to start now.
        "等会开始验证",
        "稍后再开始验证",
        "明天开始验证",
    ],
)
def test_start_mentions_that_are_not_commands_stay_chat(phrasing):
    assert not is_start_validation_intent(phrasing), phrasing
    assert not is_agent_advance_intent(phrasing), phrasing


@pytest.mark.parametrize("phrasing", ["好的，开始验证吧", "请开始模型验证"])
def test_short_start_commands_still_start_without_a_model(phrasing):
    assert is_start_validation_intent(phrasing)


@pytest.mark.parametrize("phrasing", [
    "帮我开始验证这个模型", "材料都传好了，开始验证", "开始验证，跑完告诉我结果",
    "开始验证。如果有问题请停下", "好的，开始验证吧，之前的问题已经处理了",
    "start validation now, and tell me how it goes",
])
def test_contextual_start_commands_reach_the_reviewed_legacy_http_owner(phrasing):
    from tests.test_intent_surfaces_eval import ScriptedGateClient, case
    from marvis.orchestrator.eval.intent_surfaces import run_case

    assert not is_start_validation_intent(phrasing)
    result = run_case(ScriptedGateClient(), case("legacy_http", phrasing, "advance"))
    assert result["effect"] == "advance" and result["llm_calls"] == 2, result


@pytest.mark.parametrize("phrasing,scenario", [
    ("文档上说“重新选择材料”，请解释", "default"),
    ("例子里说“停止当前任务”", "active"),
    ("先别继续，等我说明后再开始验证", "default"),
    ("如果通过审核就继续执行", "default"),
    ("继续执行吗？", "default"),
])
def test_quoted_or_withheld_legacy_actions_do_not_publish_an_effect(phrasing, scenario):
    from tests.test_intent_surfaces_eval import case
    from marvis.orchestrator.eval.intent_surfaces import run_case

    result = run_case(None, case("legacy_http", phrasing, "none", mode="missing", scenario=scenario))
    assert result["effect"] == "none", result
    assert not result["cancellation_requested"]
    assert result["execution_attempts"] == 0
