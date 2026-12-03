"""Names of the three risk analyses and evidence for an explicit replacement."""

import re
from typing import Literal

VTG_TERMINAL = "vtg_terminal"
PROFITABILITY = "profitability"
STANDARD_VINTAGE = "standard_vintage"

# The intake interpreter accepts these names within a longer description.
_NAMES = {
    VTG_TERMINAL: ("vtg终值", "终值与年化不良", "vtgterminal"),
    PROFITABILITY: ("收益测算", "盈利测算", "利润测算", "profitability", "economics"),
    STANDARD_VINTAGE: ("标准vintage", "vintage分析", "标准账龄", "账龄曲线", "standardvintage"),
}
# Short names mean an analysis only in the complete replacement instruction.
_SWITCH_NAMES = {
    VTG_TERMINAL: (*_NAMES[VTG_TERMINAL], "终值不良", "终值不良率", "终值分析"),
    PROFITABILITY: (*_NAMES[PROFITABILITY], "收益", "盈利", "利润"),
    STANDARD_VINTAGE: (*_NAMES[STANDARD_VINTAGE], "账龄", "账龄分析", "标准vintage账龄分析"),
}


def _alternatives(names: tuple[str, ...]) -> str:
    return "|".join(map(re.escape, sorted(names, key=len, reverse=True)))


_KIND_FOR_SWITCH_NAME = {name: kind for kind, names in _SWITCH_NAMES.items() for name in names}
_SELECTION = f"(?P<selection>{_alternatives(tuple(_KIND_FOR_SWITCH_NAME))})"


def analysis_kind_in_text(normalized: str) -> str | None:
    # A terminal/annualized request takes precedence over generic Vintage.
    if "终值" in normalized and "年化不良" in normalized:
        return VTG_TERMINAL
    return next((kind for kind, names in _NAMES.items() if any(name in normalized for name in names)), None)


def _compact(text: str) -> str:
    return "".join(text.casefold().split())


def explicit_risk_switch_evidence(
    instruction: str, current_kind: str, next_kind: str, route_quote: str, review_quote: str,
) -> Literal["replaced_current", "selected_alternative", "additional_text", "unsupported_selection"] | None:
    """Check explicit switch commands; other phrasings stay with the semantic router."""
    old = f"(?:{_alternatives(_SWITCH_NAMES[current_kind])})"
    stop = r"(?:先)?(?:不(?:再)?(?:看|做|算|分析)|取消|放弃|停止)"
    withdrawal = rf"(?:算了[，,]?)?(?:{stop}{old}(?:了)?|{old}{stop}(?:了)?)"
    choose = r"(?:请)?(?:(?:改成|改为|改|换成|切换到|切换为|重新选择)(?:做|看|算|分析)?|(?:直接|现在)(?:做|看|算|分析))"
    text = _compact(instruction)
    preface = rf"(?:(?P<retired>{withdrawal})|(?:换|改|切换)一下)"
    match = re.match(rf"(?:{preface}[，,；;。]?)?{choose}{_SELECTION}", text)
    if match is None:
        return None
    # A second clause must not be lost when both passes overlook it or quote
    # only the change of analysis. Punctuation never removes a question mark.
    # "改成利润分析" / "改成算收益率" name the same analysis with a generic suffix.
    if not re.fullmatch(r"(?:分析|测算|计算|率)?(?:吧)?[。.!！]?", text[match.end():]):
        return "additional_text"
    if _KIND_FOR_SWITCH_NAME[match["selection"]] != next_kind:
        return "unsupported_selection"
    if not all(match["selection"] in _compact(quote) for quote in (route_quote, review_quote)):
        return "unsupported_selection"
    if current_kind == next_kind:
        return None
    return "replaced_current" if match["retired"] is not None else "selected_alternative"
