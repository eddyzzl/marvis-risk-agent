"""Caller-owned controls shared by strategy report entry points."""

from collections.abc import Mapping
from typing import Any
from .request_errors import StrategyWorkflowValidationError

_STRATEGY_REPORT_DEFAULT_STATUS = "partial"

_STRATEGY_REPORT_DEFAULT_TITLE = "策略迭代评审报告"

_STRATEGY_REPORT_STATUSES = frozenset({"draft", "partial", "final"})


def validate_report_bundle_v2_inputs(
    inputs: Mapping[str, Any],
    _context=None,
) -> dict[str, str]:
    """Validate the only two caller-owned report controls."""

    workflow = "strategy_report_bundle_v2"
    allowed = {"title", "status"}
    unexpected = sorted(set(inputs) - allowed)
    if unexpected:
        raise StrategyWorkflowValidationError(
            f"{workflow} workflow_inputs 只允许 title/status；平台字段 "
            + "、".join(unexpected)
            + " 由 Agent 在计划创建时绑定。",
            code="strategy_report_bundle_v2_platform_binding_forbidden",
            fields=unexpected,
        )
    title = inputs.get("title", _STRATEGY_REPORT_DEFAULT_TITLE)
    if not isinstance(title, str) or not title.strip() or "\x00" in title:
        raise StrategyWorkflowValidationError(
            "strategy_report_bundle_v2 title 必须是非空文本。",
            code="strategy_report_bundle_v2_title_invalid",
            fields=("title",),
        )
    title = title.strip()
    if len(title) > 200:
        raise StrategyWorkflowValidationError(
            "strategy_report_bundle_v2 title 最多 200 个字符。",
            code="strategy_report_bundle_v2_title_invalid",
            fields=("title",),
        )
    status = inputs.get("status", _STRATEGY_REPORT_DEFAULT_STATUS)
    if not isinstance(status, str) or status not in _STRATEGY_REPORT_STATUSES:
        raise StrategyWorkflowValidationError(
            "strategy_report_bundle_v2 status 只能是 draft、partial 或 final。",
            code="strategy_report_bundle_v2_status_invalid",
            fields=("status",),
        )
    return {"title": title, "status": status}
