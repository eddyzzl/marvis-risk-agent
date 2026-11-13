"""Internal stages of the deterministic VTG terminal calculation.

The public contract and shared input validators remain in calculations. These
stages retain row order, validation precedence, formulas, and report wording.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

import pandas as pd

from . import calculations as calc

_KIND = "vtg_terminal"


@dataclass(frozen=True)
class _PreparedInput:
    data: pd.DataFrame
    mapping: dict[str, str]
    working_mapping: dict[str, str]
    source_row_count: int
    curve_derived_count: int
    zero_disbursement_skipped_count: int


@dataclass
class _PreviousPeriod:
    mob14: float | None
    terminal: float | None
    turnover: float | None
    annualized: float | None
    disbursement: float | None
    avg_balance: float | None
    turnover_source: str | None = None
    annualized_source: str | None = None


@dataclass(frozen=True)
class _RowInput:
    product: str
    cohort: str
    as_of_date: str
    amount_unit: str
    scenario: str | None
    channel: str | None
    selection_rule: str | None
    tenor_months: float | None
    day_count_basis: float | None
    mob_balance_source: str | None
    disbursement: float
    mob14: float
    turnover: float
    direct_terminal: float | None
    recovery_input: float | None
    auxiliary_terminal: float | None
    terminal_method: str | None
    avg_daily_balance: float | None
    previous: _PreviousPeriod


@dataclass(frozen=True)
class _TerminalEstimate:
    value: float
    source: str


@dataclass(frozen=True)
class _CurrentPeriod:
    terminal: float
    terminal_source: str
    avg_daily_balance: float
    annualized: float
    observed_annualized: float
    realized_recovery: float | None


@dataclass
class _Diagnostics:
    substitution_count: int = 0
    auxiliary_min_count: int = 0
    derived_balance_count: int = 0
    terminal_above_mob_count: int = 0
    annualized_over_one_count: int = 0
    zero_mob_count: int = 0
    partial_previous_count: int = 0
    declared_terminal_methods: list[str] = field(default_factory=list)
    direct_recovery_reconciled_count: int = 0
    direct_auxiliary_ignored_count: int = 0
    explicit_mob_auxiliary_min_count: int = 0
    derived_previous_turnover_count: int = 0
    derived_previous_annualized_count: int = 0


@dataclass(frozen=True)
class _PortfolioSummary:
    amount_units: list[str]
    summary_rows: list[dict[str, Any]]
    headline_metrics: dict[str, Any]
    key_points: list[str]
    has_previous: bool
    total_disbursement: float
    total_avg_balance: float


def _prepare_inputs(frame: pd.DataFrame, column_map: dict[str, str]) -> _PreparedInput:
    """Normalize and filter source rows before applying row-level rules."""
    data = calc._normalized_frame(frame, analysis_kind=_KIND)
    source_row_count = len(data)
    mapping = calc._normalize_column_map(data, column_map, analysis_kind=_KIND)
    calc._require_mappings(mapping, calc._VTG_REQUIRED, analysis_kind=_KIND)
    curve_derived_count = 0
    zero_disbursement_skipped_count = 0
    working_mapping = mapping
    if "turnover" not in mapping:
        calc._require_mappings(mapping, calc._VTG_CURVE_REQUIRED, analysis_kind=_KIND)
        if not any((field in mapping for field in calc._VTG_CURVE_BALANCE_FIELDS)):
            raise calc.RiskAnalysisError(
                "VTG 测算缺少 turnover 时，column_map 至少需要 mob_balance_rate 或 mob_balance_amount。",
                analysis_kind=_KIND,
                field="mob_balance_rate",
            )
        data, working_mapping, zero_disbursement_skipped_count = (
            calc._collapse_vtg_balance_curves(
                data, mapping=mapping, analysis_kind=_KIND
            )
        )
        curve_derived_count = len(data)
    else:
        keep_positions: list[int] = []
        for position, row in data.iterrows():
            disbursement = calc._number(
                row,
                mapping,
                "disbursement_amount",
                _KIND,
                position + 1,
                required=True,
                minimum=0.0,
            )
            if disbursement == 0.0:
                zero_disbursement_skipped_count += 1
            else:
                keep_positions.append(position)
        data = data.loc[keep_positions].reset_index(drop=True)
    if data.empty:
        raise calc.RiskAnalysisError(
            "VTG 材料中没有可测算的正放款金额行；零放款占位行不参与计算。",
            analysis_kind=_KIND,
            field="disbursement_amount",
        )
    has_explicit_mob_auxiliary_method = (
        "terminal_method" in mapping and "auxiliary_terminal_bad_rate" in mapping
    )
    if (
        "terminal_bad_rate" not in mapping
        and "long_term_recovery_rate" not in mapping
        and (not has_explicit_mob_auxiliary_method)
    ):
        raise calc.RiskAnalysisError(
            "VTG 终值测算至少需要 terminal_bad_rate、long_term_recovery_rate，或 terminal_method=min_mob14_auxiliary 与辅助终值。",
            analysis_kind=_KIND,
            field="terminal_bad_rate",
        )
    return _PreparedInput(
        data,
        mapping,
        working_mapping,
        source_row_count,
        curve_derived_count,
        zero_disbursement_skipped_count,
    )


def _read_previous(
    row: pd.Series, mapping: dict[str, str], row_number: int
) -> _PreviousPeriod:
    """Read prior-period fields in the original validation order."""
    previous_mob14 = calc._number(
        row, mapping, "previous_mob14_bad_rate", _KIND, row_number, rate=True
    )
    previous_terminal = calc._number(
        row, mapping, "previous_terminal_bad_rate", _KIND, row_number, rate=True
    )
    previous_turnover = calc._number(
        row,
        mapping,
        "previous_turnover",
        _KIND,
        row_number,
        minimum=0.0,
        minimum_inclusive=False,
    )
    previous_annualized = calc._number(
        row, mapping, "previous_annualized_bad_rate", _KIND, row_number, minimum=0.0
    )
    previous_disbursement = calc._number(
        row, mapping, "previous_disbursement_amount", _KIND, row_number, minimum=0.0
    )
    previous_avg_balance = calc._number(
        row, mapping, "previous_avg_daily_balance", _KIND, row_number, minimum=0.0
    )
    return _PreviousPeriod(
        previous_mob14,
        previous_terminal,
        previous_turnover,
        previous_annualized,
        previous_disbursement,
        previous_avg_balance,
    )


def _read_row(
    row: pd.Series, mapping: dict[str, str], row_number: int, diagnostics: _Diagnostics
) -> _RowInput:
    """Read one source row without changing validation precedence."""
    product = calc._required_text(row, mapping, "product", _KIND, row_number)
    cohort = calc._required_text(row, mapping, "cohort", _KIND, row_number)
    as_of_date = calc._required_text(row, mapping, "as_of_date", _KIND, row_number)
    amount_unit = calc._required_text(row, mapping, "amount_unit", _KIND, row_number)
    scenario = calc._optional_text(row, mapping, "scenario")
    channel = calc._optional_text(row, mapping, "channel")
    selection_rule = calc._optional_text(row, mapping, "selection_rule")
    tenor_months = calc._number(
        row,
        mapping,
        "tenor_months",
        _KIND,
        row_number,
        minimum=0.0,
        minimum_inclusive=False,
    )
    day_count_basis = calc._number(
        row,
        mapping,
        "day_count_basis",
        _KIND,
        row_number,
        minimum=0.0,
        minimum_inclusive=False,
    )
    mob_balance_source = calc._optional_text(row, mapping, "mob_balance_source")
    disbursement = calc._number(
        row,
        mapping,
        "disbursement_amount",
        _KIND,
        row_number,
        required=True,
        minimum=0.0,
        minimum_inclusive=False,
    )
    mob14 = calc._number(
        row, mapping, "mob14_bad_rate", _KIND, row_number, required=True, rate=True
    )
    turnover = calc._number(
        row,
        mapping,
        "turnover",
        _KIND,
        row_number,
        required=True,
        minimum=0.0,
        minimum_inclusive=False,
    )
    direct_terminal = calc._number(
        row, mapping, "terminal_bad_rate", _KIND, row_number, rate=True
    )
    recovery_input = calc._number(
        row, mapping, "long_term_recovery_rate", _KIND, row_number, rate=True
    )
    auxiliary_terminal = calc._number(
        row, mapping, "auxiliary_terminal_bad_rate", _KIND, row_number, rate=True
    )
    terminal_method = calc._optional_text(row, mapping, "terminal_method")
    if terminal_method is not None:
        diagnostics.declared_terminal_methods.append(terminal_method)
    avg_daily_balance = calc._number(
        row, mapping, "avg_daily_balance", _KIND, row_number, minimum=0.0
    )
    return _RowInput(
        product=product,
        cohort=cohort,
        as_of_date=as_of_date,
        amount_unit=amount_unit,
        scenario=scenario,
        channel=channel,
        selection_rule=selection_rule,
        tenor_months=tenor_months,
        day_count_basis=day_count_basis,
        mob_balance_source=mob_balance_source,
        disbursement=disbursement,
        mob14=mob14,
        turnover=turnover,
        direct_terminal=direct_terminal,
        recovery_input=recovery_input,
        auxiliary_terminal=auxiliary_terminal,
        terminal_method=terminal_method,
        avg_daily_balance=avg_daily_balance,
        previous=_read_previous(row, mapping, row_number),
    )


def _resolve_previous_turnover(
    previous: _PreviousPeriod, row_number: int, diagnostics: _Diagnostics
) -> None:
    """Reconcile prior amounts and turnover before current-period checks."""
    previous.turnover_source = "direct" if previous.turnover is not None else None
    if previous.disbursement is not None and previous.avg_balance is not None:
        if previous.avg_balance <= 0.0:
            raise calc.RiskAnalysisError(
                f"第 {row_number} 行使用上期金额/日均余额推导周转次数时，previous_avg_daily_balance 必须大于 0。",
                analysis_kind=_KIND,
                field="previous_avg_daily_balance",
                row_number=row_number,
            )
        if previous.disbursement <= 0.0:
            raise calc.RiskAnalysisError(
                f"第 {row_number} 行使用上期金额/日均余额推导周转次数时，previous_disbursement_amount 必须大于 0。",
                analysis_kind=_KIND,
                field="previous_disbursement_amount",
                row_number=row_number,
            )
        if previous.turnover is None:
            previous.turnover = previous.disbursement / previous.avg_balance
            previous.turnover_source = "derived_from_amount_balance"
            diagnostics.derived_previous_turnover_count += 1
        else:
            implied_previous_avg_balance = previous.disbursement / previous.turnover
            if not math.isclose(
                previous.avg_balance,
                implied_previous_avg_balance,
                rel_tol=calc._VTG_BALANCE_RECONCILIATION_REL_TOLERANCE,
                abs_tol=calc._VTG_BALANCE_RECONCILIATION_ABS_TOLERANCE,
            ):
                raise calc.RiskAnalysisError(
                    f"第 {row_number} 行 previous_turnover={previous.turnover} 与 previous_disbursement_amount/previous_avg_daily_balance 口径不一致。",
                    analysis_kind=_KIND,
                    field="previous_turnover",
                    row_number=row_number,
                )


def _reconcile_current_balance(inputs: _RowInput, row_number: int) -> float:
    """Validate a supplied balance against the original turnover formula."""
    implied_avg_daily_balance = inputs.disbursement / inputs.turnover
    if inputs.avg_daily_balance is not None and (
        not math.isclose(
            inputs.avg_daily_balance,
            implied_avg_daily_balance,
            rel_tol=calc._VTG_BALANCE_RECONCILIATION_REL_TOLERANCE,
            abs_tol=calc._VTG_BALANCE_RECONCILIATION_ABS_TOLERANCE,
        )
    ):
        raise calc.RiskAnalysisError(
            f"第 {row_number} 行 avg_daily_balance={inputs.avg_daily_balance} 与放款金额/周转次数={implied_avg_daily_balance} 不一致；相对容差为 {calc._VTG_BALANCE_RECONCILIATION_REL_TOLERANCE:g}。",
            analysis_kind=_KIND,
            field="avg_daily_balance",
            row_number=row_number,
        )
    return implied_avg_daily_balance


def _resolve_terminal(
    inputs: _RowInput, row_number: int, diagnostics: _Diagnostics
) -> _TerminalEstimate:
    """Apply the direct, recovery, and explicitly selected auxiliary rules."""
    if (
        inputs.terminal_method == "min_mob14_auxiliary"
        and inputs.recovery_input is not None
    ):
        raise calc.RiskAnalysisError(
            f"第 {row_number} 行 terminal_method=min_mob14_auxiliary 与 long_term_recovery_rate 不能同时提供。",
            analysis_kind=_KIND,
            field="long_term_recovery_rate",
            row_number=row_number,
        )
    if (
        inputs.terminal_method == "min_mob14_auxiliary"
        and inputs.direct_terminal is not None
    ):
        raise calc.RiskAnalysisError(
            f"第 {row_number} 行 terminal_method=min_mob14_auxiliary 与 terminal_bad_rate 不能同时提供。",
            analysis_kind=_KIND,
            field="terminal_bad_rate",
            row_number=row_number,
        )
    if inputs.direct_terminal is not None:
        terminal = inputs.direct_terminal
        terminal_source = "direct"
        if inputs.recovery_input is not None and inputs.mob14 > 0.0:
            direct_realized_recovery = (
                inputs.mob14 - inputs.direct_terminal
            ) / inputs.mob14
            if not math.isclose(
                inputs.recovery_input,
                direct_realized_recovery,
                rel_tol=0.0,
                abs_tol=calc._VTG_RECOVERY_RECONCILIATION_TOLERANCE,
            ):
                raise calc.RiskAnalysisError(
                    f"第 {row_number} 行 long_term_recovery_rate={inputs.recovery_input} 与直接终值对应的实现回收率={direct_realized_recovery} 不一致；绝对容差为 {calc._VTG_RECOVERY_RECONCILIATION_TOLERANCE:g}。",
                    analysis_kind=_KIND,
                    field="long_term_recovery_rate",
                    row_number=row_number,
                )
            diagnostics.direct_recovery_reconciled_count += 1
        if inputs.auxiliary_terminal is not None:
            diagnostics.direct_auxiliary_ignored_count += 1
    elif inputs.terminal_method == "min_mob14_auxiliary":
        if inputs.auxiliary_terminal is None:
            raise calc.RiskAnalysisError(
                f"第 {row_number} 行 terminal_method=min_mob14_auxiliary 时 auxiliary_terminal_bad_rate 不能为空。",
                analysis_kind=_KIND,
                field="auxiliary_terminal_bad_rate",
                row_number=row_number,
            )
        terminal = min(inputs.mob14, inputs.auxiliary_terminal)
        terminal_source = "min(mob14,auxiliary)"
        diagnostics.explicit_mob_auxiliary_min_count += 1
    elif inputs.recovery_input is None:
        raise calc.RiskAnalysisError(
            f"第 {row_number} 行 terminal_bad_rate 缺失，且没有可用的 long_term_recovery_rate。",
            analysis_kind=_KIND,
            field="terminal_bad_rate",
            row_number=row_number,
        )
    else:
        derived_terminal = inputs.mob14 * (1.0 - inputs.recovery_input)
        diagnostics.substitution_count += 1
        if inputs.auxiliary_terminal is not None:
            if inputs.selection_rule != "min_auxiliary_recovery":
                raise calc.RiskAnalysisError(
                    f"第 {row_number} 行同时提供 long_term_recovery_rate 与 auxiliary_terminal_bad_rate 时，必须显式设置 selection_rule=min_auxiliary_recovery。",
                    analysis_kind=_KIND,
                    field="selection_rule",
                    row_number=row_number,
                )
            terminal = min(derived_terminal, inputs.auxiliary_terminal)
            terminal_source = "min(auxiliary,recovery_derived)"
            diagnostics.auxiliary_min_count += 1
        else:
            terminal = derived_terminal
            terminal_source = "recovery_derived"
    return _TerminalEstimate(terminal, terminal_source)


def _calculate_current(
    inputs: _RowInput, row_number: int, diagnostics: _Diagnostics
) -> _CurrentPeriod:
    implied_avg_daily_balance = _reconcile_current_balance(inputs, row_number)
    estimate = _resolve_terminal(inputs, row_number, diagnostics)
    terminal, terminal_source = estimate.value, estimate.source
    avg_daily_balance = inputs.avg_daily_balance
    if avg_daily_balance is None:
        avg_daily_balance = implied_avg_daily_balance
        diagnostics.derived_balance_count += 1
    annualized = terminal * inputs.turnover
    observed_annualized = inputs.mob14 * inputs.turnover
    if inputs.mob14 == 0.0:
        realized_recovery = None
        diagnostics.zero_mob_count += 1
    else:
        realized_recovery = (inputs.mob14 - terminal) / inputs.mob14
    if terminal > inputs.mob14:
        diagnostics.terminal_above_mob_count += 1
    if annualized > 1.0 or observed_annualized > 1.0:
        diagnostics.annualized_over_one_count += 1
    return _CurrentPeriod(
        terminal,
        terminal_source,
        avg_daily_balance,
        annualized,
        observed_annualized,
        realized_recovery,
    )


def _compare_previous(
    previous: _PreviousPeriod,
    annualized: float,
    row_number: int,
    diagnostics: _Diagnostics,
) -> float | None:
    """Derive and reconcile the prior annualized rate, then compare it."""
    previous.annualized_source = "direct" if previous.annualized is not None else None
    if previous.terminal is not None and previous.turnover is not None:
        implied_previous_annualized = previous.terminal * previous.turnover
        if previous.annualized is None:
            previous.annualized = implied_previous_annualized
            previous.annualized_source = "derived_from_terminal_turnover"
            diagnostics.derived_previous_annualized_count += 1
        elif not math.isclose(
            previous.annualized,
            implied_previous_annualized,
            rel_tol=0.0,
            abs_tol=calc._VTG_ANNUALIZED_RECONCILIATION_TOLERANCE,
        ):
            raise calc.RiskAnalysisError(
                f"第 {row_number} 行 previous_annualized_bad_rate={previous.annualized} 与 previous_terminal_bad_rate × previous_turnover={implied_previous_annualized} 不一致；绝对容差为 {calc._VTG_ANNUALIZED_RECONCILIATION_TOLERANCE:g}。",
                analysis_kind=_KIND,
                field="previous_annualized_bad_rate",
                row_number=row_number,
            )
    if previous.annualized is not None and previous.annualized > 1.0:
        diagnostics.annualized_over_one_count += 1
    previous_fields_present = sum(
        (
            value is not None
            for value in (
                previous.mob14,
                previous.terminal,
                previous.turnover,
                previous.annualized,
                previous.disbursement,
                previous.avg_balance,
            )
        )
    )
    if previous_fields_present and previous.annualized is None:
        diagnostics.partial_previous_count += 1
    annualized_change = (
        annualized - previous.annualized if previous.annualized is not None else None
    )
    return annualized_change


def _detail_row(
    inputs: _RowInput, current: _CurrentPeriod, annualized_change: float | None
) -> dict[str, Any]:
    """Project the resolved row using the established output key order."""
    return {
        "product": inputs.product,
        "cohort": inputs.cohort,
        "as_of_date": inputs.as_of_date,
        "amount_unit": inputs.amount_unit,
        "scenario": inputs.scenario,
        "channel": inputs.channel,
        "tenor_months": inputs.tenor_months,
        "selection_rule": inputs.selection_rule,
        "day_count_basis": inputs.day_count_basis,
        "mob_balance_source": inputs.mob_balance_source,
        "disbursement_amount": inputs.disbursement,
        "mob14_bad_rate": inputs.mob14,
        "terminal_bad_rate": current.terminal,
        "terminal_bad_rate_source": current.terminal_source,
        "terminal_method": inputs.terminal_method,
        "auxiliary_terminal_bad_rate": inputs.auxiliary_terminal,
        "turnover": inputs.turnover,
        "avg_daily_balance": current.avg_daily_balance,
        "observed_annualized_bad_rate": current.observed_annualized,
        "annualized_bad_rate": current.annualized,
        "long_term_recovery_rate": current.realized_recovery,
        "supplied_long_term_recovery_rate": inputs.recovery_input,
        "realized_long_term_recovery_rate": current.realized_recovery,
        "previous_mob14_bad_rate": inputs.previous.mob14,
        "previous_terminal_bad_rate": inputs.previous.terminal,
        "previous_turnover": inputs.previous.turnover,
        "previous_turnover_source": inputs.previous.turnover_source,
        "previous_annualized_bad_rate": inputs.previous.annualized,
        "previous_annualized_bad_rate_source": inputs.previous.annualized_source,
        "previous_disbursement_amount": inputs.previous.disbursement,
        "previous_avg_daily_balance": inputs.previous.avg_balance,
        "annualized_bad_rate_change": annualized_change,
    }


def _calculate_row(
    row: pd.Series, mapping: dict[str, str], row_number: int, diagnostics: _Diagnostics
) -> dict[str, Any]:
    inputs = _read_row(row, mapping, row_number, diagnostics)
    _resolve_previous_turnover(inputs.previous, row_number, diagnostics)
    current = _calculate_current(inputs, row_number, diagnostics)
    change = _compare_previous(
        inputs.previous, current.annualized, row_number, diagnostics
    )
    return _detail_row(inputs, current, change)


def _validate_portfolio(detail_rows: list[dict[str, Any]]) -> list[str]:
    """Reject duplicate slices and mixed portfolio scopes in the original order."""
    seen_vtg_slices: set[tuple[Any, ...]] = set()
    for row in detail_rows:
        slice_key = (
            row["product"],
            row["cohort"],
            row["as_of_date"],
            row.get("scenario") or "基准",
            row.get("channel") or "未提供",
            row.get("tenor_months"),
        )
        if slice_key in seen_vtg_slices:
            raise calc.RiskAnalysisError(
                f"VTG 汇总粒度必须是唯一的 product × cohort × as_of_date × scenario × channel × tenor_months；发现重复业务切片 {slice_key!r}。不同终值方法是互斥口径，不能作为可加行混合汇总。",
                analysis_kind=_KIND,
                field="cohort",
            )
        seen_vtg_slices.add(slice_key)
    amount_units = calc._ordered_unique((row["amount_unit"] for row in detail_rows))
    if len(amount_units) != 1:
        raise calc.RiskAnalysisError(
            "VTG 组合汇总要求 amount_unit 全表一致，实际为："
            + "、".join(amount_units)
            + "。",
            analysis_kind=_KIND,
            field="amount_unit",
        )
    scenario_scope = calc._ordered_unique(
        (row.get("scenario") or "基准" for row in detail_rows)
    )
    if len(scenario_scope) > 1:
        raise calc.RiskAnalysisError(
            "VTG 单份组合报告不允许混合多个 scenario，以免替代场景重复计入组合；请按场景分别生成报告。",
            analysis_kind=_KIND,
            field="scenario",
        )
    as_of_date_scope = calc._ordered_unique((row["as_of_date"] for row in detail_rows))
    if len(as_of_date_scope) > 1:
        raise calc.RiskAnalysisError(
            "VTG 单份组合报告不允许混合多个 as_of_date，以免重复快照计入组合；请按截面日期分别生成报告。",
            analysis_kind=_KIND,
            field="as_of_date",
        )
    return amount_units


def _summarize_portfolio(detail_rows: list[dict[str, Any]]) -> _PortfolioSummary:
    """Compute unchanged portfolio formulas and comparison highlights."""
    amount_units = _validate_portfolio(detail_rows)
    summary_rows = calc._vtg_product_summaries(detail_rows)
    total_disbursement = sum((row["disbursement_amount"] for row in detail_rows))
    total_avg_balance = sum((row["avg_daily_balance"] for row in detail_rows))
    terminal_loss = sum(
        (row["terminal_bad_rate"] * row["disbursement_amount"] for row in detail_rows)
    )
    observed_loss = sum(
        (row["mob14_bad_rate"] * row["disbursement_amount"] for row in detail_rows)
    )
    weighted_terminal = calc._safe_ratio(terminal_loss, total_disbursement)
    weighted_mob14 = calc._safe_ratio(observed_loss, total_disbursement)
    portfolio_annualized = calc._safe_ratio(terminal_loss, total_avg_balance)
    portfolio_observed_annualized = calc._safe_ratio(observed_loss, total_avg_balance)
    portfolio_turnover = calc._safe_ratio(total_disbursement, total_avg_balance)
    highest = max(detail_rows, key=lambda item: item["annualized_bad_rate"])
    key_points = [
        f"最高年化不良：产品 {highest['product']} / cohort {highest['cohort']} 为 {calc._format_percent(highest['annualized_bad_rate'])}。"
    ]
    if portfolio_annualized is not None:
        key_points.insert(
            0, f"组合加权年化不良率为 {calc._format_percent(portfolio_annualized)}。"
        )
    change_rows = [
        row for row in detail_rows if row["annualized_bad_rate_change"] is not None
    ]
    if change_rows:
        largest_change = max(
            change_rows, key=lambda item: abs(item["annualized_bad_rate_change"])
        )
        key_points.append(
            f"年化不良变化最大：产品 {largest_change['product']} / cohort {largest_change['cohort']}，较上期 {calc._format_change(largest_change['annualized_bad_rate_change'])}。"
        )
    headline_metrics = {
        "product_count": len({row["product"] for row in detail_rows}),
        "cohort_count": len({row["cohort"] for row in detail_rows}),
        "total_disbursement_amount": total_disbursement,
        "total_avg_daily_balance": total_avg_balance,
        "portfolio_turnover": portfolio_turnover,
        "weighted_mob14_bad_rate": weighted_mob14,
        "weighted_terminal_bad_rate": weighted_terminal,
        "observed_annualized_bad_rate": portfolio_observed_annualized,
        "annualized_bad_rate": portfolio_annualized,
        "highest_annualized_bad_rate": highest["annualized_bad_rate"],
        "highest_annualized_product": highest["product"],
        "highest_annualized_cohort": highest["cohort"],
    }
    return _PortfolioSummary(
        amount_units,
        summary_rows,
        headline_metrics,
        key_points,
        bool(change_rows),
        total_disbursement,
        total_avg_balance,
    )


def _red_flags(prepared: _PreparedInput, diagnostics: _Diagnostics) -> list[str]:
    """Keep diagnostic warning wording and ordering stable."""
    red_flags: list[str] = []
    if prepared.zero_disbursement_skipped_count:
        red_flags.append(
            f"{prepared.zero_disbursement_skipped_count} 行零放款金额未参与测算，已作为未发生/未来 cohort 占位行记入数据质量。"
        )
    if diagnostics.terminal_above_mob_count:
        red_flags.append(
            f"{diagnostics.terminal_above_mob_count} 行终值不良率高于 MOB14 不良率，请核查终值与观察口径。"
        )
    if diagnostics.substitution_count:
        red_flags.append(
            f"{diagnostics.substitution_count} 行缺少 terminal_bad_rate，已使用 MOB14 与长期回收率推导。"
        )
    if diagnostics.auxiliary_min_count:
        red_flags.append(
            f"{diagnostics.auxiliary_min_count} 行同时存在辅助终值和回收推导值，按两者最小值取终值。"
        )
    if diagnostics.direct_auxiliary_ignored_count:
        red_flags.append(
            f"{diagnostics.direct_auxiliary_ignored_count} 行同时提供直接终值和辅助终值；按直接终值优先，辅助终值仅保留用于追溯且未参与计算。"
        )
    if diagnostics.derived_balance_count:
        red_flags.append(
            f"{diagnostics.derived_balance_count} 行缺少日均余额，已按放款金额/周转次数替代。"
        )
    if diagnostics.annualized_over_one_count:
        red_flags.append(
            f"{diagnostics.annualized_over_one_count} 项当前、观察或上期年化不良率超过 100%，请核查周转次数和率口径。"
        )
    if diagnostics.zero_mob_count:
        red_flags.append(
            f"{diagnostics.zero_mob_count} 行 MOB14 不良率为 0，长期回收率无法计算。"
        )
    if diagnostics.partial_previous_count:
        red_flags.append(
            f"{diagnostics.partial_previous_count} 行上期字段不完整，未计算年化不良变化。"
        )
    return red_flags


def _assumptions(
    prepared: _PreparedInput,
    diagnostics: _Diagnostics,
    detail_rows: list[dict[str, Any]],
    portfolio: _PortfolioSummary,
) -> list[str]:
    """Describe only the methods and substitutions used by this calculation."""
    assumptions = [
        "terminal_bad_rate 缺失时，终值不良率 = MOB14 不良率 × (1 - 长期回收率)。",
        "terminal_bad_rate 缺失且辅助终值、回收推导值同时存在时，仅在显式 selection_rule=min_auxiliary_recovery 下取两者最小值。",
        "仅当 terminal_method=min_mob14_auxiliary 且直接终值、长期回收率均未提供时，终值按 min(MOB14 不良率, 辅助终值) 计算。",
        "年化不良率 = 终值不良率 × 周转次数；观察年化不良率 = MOB14 不良率 × 周转次数。",
        "日均余额缺失时，按放款金额 ÷ 周转次数推导。",
        f"汇总模式同时提供日均余额与周转次数时，要求日均余额与放款金额 ÷ 周转次数一致；相对容差 {calc._VTG_BALANCE_RECONCILIATION_REL_TOLERANCE:g}，绝对容差 {calc._VTG_BALANCE_RECONCILIATION_ABS_TOLERANCE:g}。",
        f"上期周转次数与上期金额/日均余额同时提供时沿用余额勾稽容差；上期年化不良率与上期终值/周转次数同时提供时按绝对容差 {calc._VTG_ANNUALIZED_RECONCILIATION_TOLERANCE:g}（1 bp）勾稽。",
        "长期回收率 = (MOB14 不良率 - 终值不良率) ÷ MOB14 不良率。",
        "组合年化不良率按终值损失金额 ÷ 日均余额汇总计算。",
        "mob14_bad_rate 必须已经是实际观察到 MOB14 的值，或由上游按明确方法投影至 MOB14；本工具不会用未成熟原始 MOB 值自行外推。",
        f"金额字段统一使用 amount_unit={portfolio.amount_units[0]}。",
    ]
    if prepared.curve_derived_count:
        if (
            "mob_balance_amount" in prepared.mapping
            and "mob_balance_rate" in prepared.mapping
        ):
            balance_basis = (
                "逐行可用的余额金额或放款金额 × 余额率；两者同时存在时先勾稽"
            )
        elif "mob_balance_amount" in prepared.mapping:
            balance_basis = "余额金额"
        else:
            balance_basis = "放款金额 × 余额率"
        day_count_bases = calc._ordered_unique(
            (f"{row['day_count_basis']:g}" for row in detail_rows)
        )
        assumptions.append(
            f"原始 MOB 曲线按各组显式 day_count_basis（本次：{'、'.join(day_count_bases)}）计算：日均余额 = Σ({balance_basis} × MOB 天数) ÷ day_count_basis，周转次数 = 放款金额 ÷ 日均余额。mob_balance_rate/mob_balance_amount 必须是各 MOB 区间的平均日余额率/金额，不得直接使用月末时点余额。"
        )
    if prepared.zero_disbursement_skipped_count:
        assumptions.append("零放款金额行是占位数据，不进入终值、周转和组合汇总。")
    if diagnostics.declared_terminal_methods:
        assumptions.append(
            "数据声明的 terminal_method 已保留在明细中用于口径追溯："
            + "、".join(calc._ordered_unique(diagnostics.declared_terminal_methods))
            + "；实际取值优先级仍以 terminal_bad_rate_source 为准。"
        )
    if diagnostics.direct_recovery_reconciled_count:
        assumptions.append(
            f"{diagnostics.direct_recovery_reconciled_count} 行同时提供直接终值与长期回收率；已保留 supplied_long_term_recovery_rate 与 realized_long_term_recovery_rate，并按绝对容差 {calc._VTG_RECOVERY_RECONCILIATION_TOLERANCE:g}（1 bp）完成勾稽。"
        )
    if diagnostics.explicit_mob_auxiliary_min_count:
        assumptions.append(
            f"{diagnostics.explicit_mob_auxiliary_min_count} 行按显式 terminal_method=min_mob14_auxiliary 计算，未隐式套用该规则。"
        )
    if diagnostics.derived_previous_turnover_count:
        assumptions.append(
            f"{diagnostics.derived_previous_turnover_count} 行上期周转次数按上期放款金额 ÷ 上期日均余额推导，来源记录为 derived_from_amount_balance。"
        )
    if diagnostics.derived_previous_annualized_count:
        assumptions.append(
            f"{diagnostics.derived_previous_annualized_count} 行上期年化不良率按上期终值不良率 × 上期周转次数推导，来源记录为 derived_from_terminal_turnover。"
        )
    if not portfolio.has_previous:
        assumptions.append("未提供完整的上期年化不良口径，未生成变化最大项。")
    if portfolio.total_disbursement == 0.0 or portfolio.total_avg_balance == 0.0:
        assumptions.append("组合金额分母为 0，对应加权指标留空。")
    return assumptions


def _formula_definitions() -> list[dict[str, str]]:
    """Return a fresh copy of the established formula descriptions."""
    return [
        {
            "metric": "terminal_bad_rate",
            "formula": "direct terminal; otherwise min(mob14_bad_rate, auxiliary_terminal) when terminal_method=min_mob14_auxiliary; otherwise min(auxiliary_terminal, mob14_bad_rate * (1 - long_term_recovery_rate)) when both recovery substitutes exist",
            "note": "直接终值优先；替代仅在直接终值缺失时启用；输入 terminal_method 作为业务方法声明保留在明细中。",
        },
        {
            "metric": "annualized_bad_rate",
            "formula": "terminal_bad_rate * turnover",
            "note": "单行年化不良率。",
        },
        {
            "metric": "avg_daily_balance",
            "formula": "sum(mob_balance_amount * mob_days) / day_count_basis, or disbursement_amount * sum(mob_balance_rate * mob_days) / day_count_basis; otherwise disbursement_amount / turnover when missing",
            "note": "曲线余额必须是 MOB 区间平均日余额而非月末余额；汇总模式仅在日均余额缺失时按周转次数倒推。",
        },
        {
            "metric": "long_term_recovery_rate",
            "formula": "(mob14_bad_rate - terminal_bad_rate) / mob14_bad_rate",
            "note": "MOB14 为 0 时留空；输入值另存为 supplied_long_term_recovery_rate，实现值另存为 realized_long_term_recovery_rate。",
        },
        {
            "metric": "previous_turnover",
            "formula": "previous_disbursement_amount / previous_avg_daily_balance when previous_turnover is missing",
            "note": "上期日均余额必须大于 0；推导来源保留在明细中。",
        },
        {
            "metric": "previous_annualized_bad_rate",
            "formula": "previous_terminal_bad_rate * previous_turnover when previous_annualized_bad_rate is missing",
            "note": "推导来源保留在明细中。",
        },
    ]


def _data_quality(
    prepared: _PreparedInput,
    diagnostics: _Diagnostics,
    detail_rows: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Report source counts and substitution diagnostics without recomputation."""
    data_quality = [
        {
            "check": "源数据行数",
            "status": "PASS",
            "detail": f"已校验 {prepared.source_row_count} 行源数据。",
        },
        {
            "check": "结果行数",
            "status": "PASS",
            "detail": f"已生成 {len(detail_rows)} 行产品/cohort 结果。",
        },
        {
            "check": "输入率范围",
            "status": "PASS",
            "detail": "概率型输入率均在 [0, 1]；previous_annualized_bad_rate 按非负年化率校验，允许超过 100% 并生成风险提示。",
        },
        {"check": "金额范围", "status": "PASS", "detail": "所有金额均为非负数。"},
        {"check": "周转次数", "status": "PASS", "detail": "所有周转次数均大于 0。"},
        {
            "check": "缺失字段替代",
            "status": "WARN"
            if diagnostics.substitution_count or diagnostics.derived_balance_count
            else "PASS",
            "detail": f"终值替代 {diagnostics.substitution_count} 行；日均余额替代 {diagnostics.derived_balance_count} 行。",
        },
    ]
    if prepared.curve_derived_count:
        basis_scope = calc._ordered_unique(
            (f"{row['day_count_basis']:g}" for row in detail_rows)
        )
        data_quality.append(
            {
                "check": "MOB 余额曲线",
                "status": "PASS",
                "detail": f"已校验并按 day_count_basis={','.join(basis_scope)} 汇总 {prepared.curve_derived_count} 个产品/cohort 曲线。",
            }
        )
    if prepared.zero_disbursement_skipped_count:
        data_quality.append(
            {
                "check": "零放款占位行",
                "status": "WARN",
                "detail": f"源数据中 {prepared.zero_disbursement_skipped_count} 行放款金额为 0，已跳过且未进入任何加权分母。",
            }
        )
    return data_quality


def calculate(
    frame: pd.DataFrame, *, column_map: dict[str, str]
) -> calc.RiskAnalysisCalculation:
    """Run VTG preparation, deterministic row resolution, and report assembly."""
    prepared = _prepare_inputs(frame, column_map)
    diagnostics = _Diagnostics()
    detail_rows = [
        _calculate_row(row, prepared.working_mapping, position + 1, diagnostics)
        for position, row in prepared.data.iterrows()
    ]
    portfolio = _summarize_portfolio(detail_rows)
    red_flags = _red_flags(prepared, diagnostics)
    assumptions = _assumptions(prepared, diagnostics, detail_rows, portfolio)
    all_products = calc._ordered_unique((row["product"] for row in detail_rows))
    product_scope = calc._product_scope(all_products)
    if len(all_products) > calc.PRODUCT_SCOPE_LIMIT:
        assumptions.append(
            f"产品共 {len(all_products)} 个；DONE metadata 的 product_scope 仅保留前 {calc.PRODUCT_SCOPE_LIMIT} 个，报表明细未截断。"
        )
    as_of_period = calc._period_scope((row["as_of_date"] for row in detail_rows))
    formula_definitions = _formula_definitions()
    data_quality = _data_quality(prepared, diagnostics, detail_rows)
    return calc.RiskAnalysisCalculation(
        analysis_kind=_KIND,
        column_map=prepared.mapping,
        product_scope=product_scope,
        as_of_period=as_of_period,
        headline_metrics=portfolio.headline_metrics,
        key_points=portfolio.key_points,
        red_flags=calc._unique_strings(red_flags),
        assumptions=calc._unique_strings(assumptions),
        source_row_count=prepared.source_row_count,
        row_count=len(detail_rows),
        detail_rows=detail_rows,
        summary_rows=portfolio.summary_rows,
        formula_definitions=formula_definitions,
        data_quality=data_quality,
    )
