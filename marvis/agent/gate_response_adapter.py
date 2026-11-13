"""Gate response validation for PlanDriver.

This module owns the gate-control contract: structured UI/AUTO controls must be
bound to the current awaiting gate, and each control family may only operate on
gates whose dependency outputs can actually be recomputed.
"""

from __future__ import annotations

from marvis.error_codes import CodedErrorMixin

from marvis.agent.adjust_specs import (
    has_feature_binning_adjust,
    has_special_value_adjust,
    has_modeling_setup_adjust,
    has_join_key_adjust,
    has_screen_adjust,
    has_select_adjust,
    has_split_adjust,
    has_tuning_adjust,
)
from marvis.agent.plan_utils import gate_depends_on_tool
from marvis.orchestrator.contracts import Plan, PlanStep
from marvis.strategy_adoption import AdoptionReasonError, normalize_adoption_reason


class GateControlValidationError(CodedErrorMixin, Exception):
    pass


_STRUCTURED_DEDUP_STRATEGIES = frozenset({"first", "last"})
_ADOPTION_REASON_PARAM = "adoption_reason"
_MONITORING_DISPOSITION_PARAMS = frozenset(
    {"disposition", "reason", "threshold_patch"}
)


def validate_gate_control(
    plan: Plan,
    gate: PlanStep | None,
    *,
    expected_step_id: str | None,
    selection,
    dedup_strategies,
    adjust_params,
) -> None:
    if expected_step_id:
        if gate is None or gate.id != str(expected_step_id):
            raise GateControlValidationError(
                "当前待确认步骤已变化，请刷新后使用最新步骤的控件。",
                code="confirmation_snapshot_stale",
            )
    screen_adjust = has_screen_adjust(adjust_params)
    select_adjust = has_select_adjust(adjust_params)
    modeling_setup_adjust = has_modeling_setup_adjust(adjust_params)
    tuning_adjust = has_tuning_adjust(adjust_params)
    split_adjust = has_split_adjust(adjust_params)
    join_key_adjust = has_join_key_adjust(adjust_params)
    feature_binning_adjust = has_feature_binning_adjust(adjust_params)
    special_value_adjust = has_special_value_adjust(adjust_params)
    adoption_reason_adjust = bool(
        isinstance(adjust_params, dict)
        and _ADOPTION_REASON_PARAM in adjust_params
    )
    monitoring_adjust = bool(
        isinstance(adjust_params, dict)
        and adjust_params
        and (
            bool(set(adjust_params) & _MONITORING_DISPOSITION_PARAMS)
            or (
                gate is not None
                and gate.tool_ref is not None
                and gate.tool_ref.tool == "apply_monitoring_disposition"
            )
        )
    )
    dedup_adjust = bool(dedup_strategies)
    if (
        selection is None
        and not dedup_adjust
        and not screen_adjust
        and not select_adjust
        and not modeling_setup_adjust
        and not tuning_adjust
        and not split_adjust
        and not adoption_reason_adjust
        and not monitoring_adjust
        and not join_key_adjust
        and not feature_binning_adjust
        and not special_value_adjust
    ):
        return
    if gate is None:
        raise GateControlValidationError(
            "当前没有待确认步骤，无法应用该控件。",
            code="confirmation_snapshot_stale",
        )
    if not expected_step_id:
        raise GateControlValidationError(
            "该控件缺少待确认步骤校验信息，请刷新后重试。",
            code="confirmation_snapshot_stale",
        )
    if adoption_reason_adjust:
        if gate.tool_ref is None or gate.tool_ref.tool != "adopt_strategy":
            raise GateControlValidationError("采纳理由控件只适用于采纳策略确认步骤。")
        if set(adjust_params or {}) != {_ADOPTION_REASON_PARAM}:
            raise GateControlValidationError("采纳理由控件只能修改 adoption_reason。")
        try:
            normalize_adoption_reason((adjust_params or {}).get(_ADOPTION_REASON_PARAM))
        except AdoptionReasonError as exc:
            raise GateControlValidationError(str(exc)) from exc
    if monitoring_adjust:
        if gate.tool_ref is None or gate.tool_ref.tool != "apply_monitoring_disposition":
            raise GateControlValidationError(
                "监控处置控件只适用于监控结果处置确认步骤。"
            )
        unexpected = sorted(set(adjust_params or {}) - _MONITORING_DISPOSITION_PARAMS)
        if unexpected:
            raise GateControlValidationError(
                "监控处置控件不可修改冻结的 plan/run/strategy 证据。"
            )
    if (selection is not None or screen_adjust) and not gate_depends_on_tool(plan, gate, "screen_features"):
        raise GateControlValidationError("该控件只适用于特征筛选确认步骤。")
    if select_adjust and not gate_depends_on_tool(plan, gate, "select_features"):
        raise GateControlValidationError("该控件只适用于精选特征确认步骤。")
    if dedup_adjust and not gate_depends_on_tool(plan, gate, "confirm_join"):
        raise GateControlValidationError("该控件只适用于拼接去重确认步骤。")
    if dedup_adjust:
        invalid = sorted({
            str(value)
            for value in (dedup_strategies or {}).values()
            if str(value).strip() not in _STRUCTURED_DEDUP_STRATEGIES
        })
        if invalid:
            raise GateControlValidationError(
                f"不支持的去重策略: {', '.join(invalid)}；请使用 first 或 last。"
            )
    if join_key_adjust and not gate_depends_on_tool(plan, gate, "propose_join"):
        raise GateControlValidationError("拼接键控件只适用于拼接诊断确认步骤。")
    if feature_binning_adjust and gate.tool_ref.tool != "analyze_feature_bins":
        raise GateControlValidationError("分箱控件只适用于可选分箱分析步骤。")
    if special_value_adjust and (
        gate.tool_ref is None or gate.tool_ref.tool != "resolve_special_values"
    ):
        raise GateControlValidationError("特殊值治理控件只适用于特殊值治理步骤。")
    if modeling_setup_adjust and not gate_depends_on_tool(plan, gate, "choose_modeling_spec"):
        raise GateControlValidationError("该控件只适用于建模规格确认步骤。")
    if split_adjust and not gate_depends_on_tool(plan, gate, "make_split"):
        raise GateControlValidationError("该控件只适用于样本切分确认步骤。")
    if tuning_adjust and not (
        gate_depends_on_tool(plan, gate, "choose_modeling_spec")
        or gate_depends_on_tool(plan, gate, "tune_hyperparameters")
    ):
        raise GateControlValidationError("该控件只适用于建模规格或调参确认步骤。")


__all__ = ["GateControlValidationError", "validate_gate_control"]
