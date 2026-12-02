"""Whole-text commands accepted without model review, scoped by the current operation."""

from __future__ import annotations

import re


# Embedded quotes, question marks and sentence terminators are meaningful. A
# trailing non-question terminator is conventional in a direct command.
_SEPARATORS = re.compile(r"[\s，,、]+")
_CONFIRM = frozenset({
    "好的", "好", "可以", "确认", "确定", "没问题", "同意", "就这样", "继续", "开始",
    "对的", "对", "行", "ok", "okay", "yes", "y", "go", "proceed", "ok继续",
    "okay继续", "好的继续", "好继续", "可以继续", "确认继续", "同意继续", "没问题继续",
})
_START = frozenset({
    "开始", "启动", "运行", "执行", "跑吧", "开始验证", "开始模型验证", "启动验证", "启动模型验证",
    "执行验证", "执行模型验证", "运行验证", "运行模型验证", "跑验证", "跑模型验证",
    "开始执行", "开始运行", "开始跑", "跑一下", "跑一遍", "跑起来", "启动任务", "开始任务",
    "start", "run", "validate", "startvalidation", "runvalidation", "validatethistask",
})
_ADVANCE = frozenset({
    "继续", "下一步", "继续下一步", "执行下一步", "继续执行", "继续验证", "继续执行下一步",
    "往下走", "goon", "continue", "next", "继续生成报告", "继续生成word", "继续写报告",
    "继续起草报告", "继续生成草稿", "继续起草草稿", "继续生成结论", "继续起草结论",
    "继续生成三段", "继续起草三段", "下一步生成报告", "下一步生成word", "执行报告", "执行报告结论",
})
# These finite acknowledgments can precede a command. They cannot strip
# an embedded instruction, negation or explanation from an arbitrary sentence.
_INTRO = re.compile(r"^(?:明白了|了解了|知道了|懂了|收到|明白|了解|知道|好的|好|嗯|ok|确认|可以)?"
                    r"(?:麻烦|帮我|请|那|先)?")
_STOP = re.compile(
    r"(?:请|先|立即|马上)?(?:停止|停下|终止|中止|暂停|取消|别跑|不用跑)(?:当前|本次|这个)?"
    r"(?:任务|操作|步骤|动作|运行|执行|流程|验证|模型验证|模型调参|调参)?(?:一下|吧)?"
    r"|(?:please)?(?:stop|cancel|abort|terminate)(?:(?:this|thecurrent)(?:task|job|run))?(?:now)?"
)
_RESELECT = re.compile(
    r"(?:请|帮我)?(?:重新选择|重新选|重选|更换|重新绑定|修改)(?:验证)?"
    r"(?:材料|文件|样本|notebook|pmml|数据字典|notebook和样本文件)(?:选择)?"
    r"|(?:请)?把(?:pmml|notebook|数据字典|样本|验证材料)换(?:一下|一个)"
)


def _compact(text: str) -> str:
    return _SEPARATORS.sub("", (text or "").strip().rstrip("。.!！~～").strip().lower())


def is_confirm(text: str) -> bool:
    return _compact(text) in _CONFIRM


def _validation_command(text: str, values: frozenset[str]) -> bool:
    compact = _compact(text)
    if compact in values:
        return True
    direct = _INTRO.sub("", compact, count=1)
    return direct in values or (direct.endswith("吧") and direct[:-1] in values)


def is_start_validation_intent(text: str) -> bool:
    return _validation_command(text, _START)


def is_continue_validation_intent(text: str) -> bool:
    return _validation_command(text, _ADVANCE)


def is_rerun_and_continue(text: str) -> bool:
    """A reached stage may restart in auto mode only on a compound command."""
    return re.fullmatch(
        r"(?:请)?(?:重新|重跑|再跑)(?:扫描材料|读取材料|复现验证|验证分数一致性|计算指标|验证模型效果)"
        r"(?:并|然后|再)(?:继续验证|继续执行下一步|继续执行)",
        _compact(text),
    ) is not None


_RERUN = re.compile(
    r"(?:请|帮我)?(?:重新|重跑|再跑|再执行)(?:执行|运行|检查|验证|扫描|读取|计算|写|生成)?(?:一下)?"
    r"(?:第?[一二三四1234]步|步骤[一二三四1234]|材料|文件|复现性验证|分数一致性|"
    r"材料完备性验证|效果稳定性验证|效果与稳定性|压力测试|报告|报告草稿|三段结论草稿|word报告)"
    r"|(?:从头|从一开始)(?:执行|运行|重跑)(?:一下|一遍)?"
)


def is_exact_rerun(text: str) -> bool:
    return is_rerun_and_continue(text) or _RERUN.fullmatch(_compact(text)) is not None


def is_stop_validation_intent(text: str) -> bool:
    return _STOP.fullmatch(_compact(text)) is not None


def is_agent_material_reselection_intent(text: str) -> bool:
    return _RESELECT.fullmatch(_compact(text)) is not None


def text_may_request_stop(content: str) -> bool:
    """Veto a conflicting structured action even when the wording cannot itself cancel a job."""
    text = content.strip().lower()
    if not text:
        return False
    negated_phrases = (
        "不要停止",
        "不用停止",
        "无需停止",
        "别停止",
        "先别停止",
        "不要取消",
        "不用取消",
        "别取消",
        "先别取消",
        "不要中止",
        "别中止",
    )
    if any(phrase in text for phrase in negated_phrases):
        return False
    if re.search(r"[?？]|为什么|为何|怎么|如何|是否|有没有|停止了没|停止了吗", text):
        return False
    if re.search(
        r"(?:"
        r"(?:到|等到|待|运行到|执行到).{1,40}(?:处|后|时)?"
        r"|在.{1,40}(?:处|时)"
        r")(?:停止|停下|暂停|中止)",
        text,
    ):
        return False
    keywords = (
        "停止",
        "停下",
        "终止",
        "中止",
        "取消",
        "别跑",
        "不用跑",
        "stop",
        "cancel",
        "abort",
        "terminate",
    )
    return any(keyword in text for keyword in keywords)
