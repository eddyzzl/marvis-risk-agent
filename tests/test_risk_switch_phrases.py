"""Explicit analysis switches accept generic suffixes but never drop a second request."""
import pytest

from marvis.agent.risk_analysis_choice import explicit_risk_switch_evidence


@pytest.mark.parametrize("text,quote,expected", [
    ("改成利润分析", "利润", "selected_alternative"),
    ("改成盈利分析吧", "盈利", "selected_alternative"),
    ("改成算收益率", "收益", "selected_alternative"),
    ("算了不看账龄了，改成算利润", "利润", "replaced_current"),
    ("改成算利润，另外阈值改成 30", "利润", "additional_text"),
    ("改成利润分析，阈值30", "利润", "additional_text"),
    ("改成算利润吧？", "利润", "additional_text"),
])
def test_switch_phrases(text, quote, expected):
    assert explicit_risk_switch_evidence(text, "standard_vintage", "profitability", quote, quote) == expected
