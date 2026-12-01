"""S6 (A3) limit x pricing matrix: deterministic band x limit x rate profit grid.

Cells apply the shared profit kernel to each hypothetical limit and annual rate.
The monthly cashflow convention prices each account's default path before
aggregation. Linear exposure and interest factors can then be reused across cells.

PD source: pd_col mean over the band's rows when a PD column is supplied, else the
band's empirical bad rate under the caller's explicit 0/1 ``target_bad_value``
semantics (surfaced as a ``pd_proxy_used`` red flag -- an empirical bad rate is a
coarse stand-in for a calibrated PD).
"""

from __future__ import annotations

from marvis.packs.strategy._shared import (
    assert_columns as _assert_columns,
)

from dataclasses import dataclass
import math

import pandas as pd

from marvis.packs.strategy.bands import _resolve_edges
from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.price_response import PriceResponseBinding, prepare_grid_responses
from marvis.packs.strategy.profit import (
    profit_components, profit_convention,
)

# A cell is feasible only if it clears roa>=0 AND its per-unit expected loss stays
# within this fraction of EAD. Overridable per call; the default keeps a positive-ROA
# cell whose EL/EAD is nonetheless alarmingly high out of the recommended set.
_DEFAULT_EL_EAD_MAX = 0.20


@dataclass(frozen=True)
class PricingCell:
    band: str
    limit: float
    rate: float
    count: int
    pd: float | None
    el: float | None
    ead: float | None
    expected_profit: float | None
    roa: float | None
    feasible: bool


@dataclass(frozen=True)
class ResponsePricingCell(PricingCell):
    response_status: str
    supported_offers: int
    expected_draws: float | None


@dataclass(frozen=True)
class PricingParams:
    lgd: float
    funding_rate: float
    term_months: int
    cost_per_loan: float
    el_ead_max: float = _DEFAULT_EL_EAD_MAX
    default_timing_fraction: float = 0.5
    pd_horizon_months: int | None = None
    monthly_prepayment_rate: float | None = None
    cashflow_utilization_rate: float | None = None


@dataclass(frozen=True)
class LimitPricingResult:
    matrix: tuple[PricingCell, ...]
    recommended: tuple[dict, ...]
    band_edges: tuple[float, ...]
    red_flags: tuple[dict, ...]
    formula_version: str | None = None
    warnings: tuple[str, ...] = ()
    pd_horizon_adjusted: bool = False


@dataclass(frozen=True)
class ResponsePricingResult(LimitPricingResult):
    response_model_hash: str = ""


def limit_pricing_matrix(
    df: pd.DataFrame,
    *,
    score_col: str,
    limit_grid: list[float],
    rate_grid: list[float],
    params: PricingParams,
    target_col: str | None = None,
    target_bad_value: int = 1,
    pd_col: str | None = None,
    band_edges: list[float] | None = None,
    n_bands: int = 5,
    price_response: PriceResponseBinding | None = None,
) -> LimitPricingResult:
    convention = profit_convention(
        default_timing_fraction=params.default_timing_fraction,
        pd_horizon_months=params.pd_horizon_months, term_months=params.term_months,
        monthly_prepayment_rate=params.monthly_prepayment_rate,
        cashflow_utilization_rate=params.cashflow_utilization_rate,
    )
    if not limit_grid:
        raise StrategyError("limit_pricing_matrix requires at least one limit")
    if not rate_grid:
        raise StrategyError("limit_pricing_matrix requires at least one rate")
    if pd_col is None and target_col is None:
        raise StrategyError("limit_pricing_matrix requires pd_col or target_col")
    if (
        isinstance(target_bad_value, bool)
        or not isinstance(target_bad_value, int)
        or target_bad_value not in {0, 1}
    ):
        raise StrategyError("target_bad_value must be integer 0 or 1")

    scores, risk = _pricing_inputs(df, score_col=score_col, target_col=target_col, pd_col=pd_col)
    response_grid = None
    if price_response is not None:
        if params.monthly_prepayment_rate is None or params.cashflow_utilization_rate != 1.0 or pd_col is None:
            raise StrategyError("price response requires monthly cashflows, unit input utilization and an account PD column")
        price_response = PriceResponseBinding.model_validate(
            price_response.model_dump() if isinstance(price_response, PriceResponseBinding) else price_response)
        response_grid = prepare_grid_responses(df, price_response)
    edges = _resolve_edges(scores, n_bands=n_bands, band_edges=band_edges)
    pd_proxy_used = pd_col is None

    red_flags: list[dict] = []
    cells: list[PricingCell] = []
    recommended: list[dict] = []
    for band_index in range(len(edges) - 1):
        lo = float(edges[band_index])
        hi = float(edges[band_index + 1])
        if band_index == len(edges) - 2:
            mask = (scores >= lo) & (scores <= hi)
        else:
            mask = (scores >= lo) & (scores < hi)
        band_risk = risk.loc[mask]
        count = len(band_risk)
        band_label = f"[{_fmt_edge(lo)},{_fmt_edge(hi)})"
        band_pd = _band_pd(
            band_risk,
            pd_proxy=pd_proxy_used,
            target_bad_value=target_bad_value,
            term_months=params.term_months,
            pd_horizon_months=params.pd_horizon_months,
        )

        unit_cashflows = None
        if params.monthly_prepayment_rate is not None:
            input_pd = band_risk
            if pd_proxy_used:
                empirical_pd = float(band_risk.eq(target_bad_value).mean()) if count else 0.0
                input_pd = pd.Series(empirical_pd, index=band_risk.index, dtype=float)
            unit = profit_components(
                ead=1.0, pd_values=input_pd, annual_rate=1.0, lgd=params.lgd,
                funding_rate=params.funding_rate, term_months=params.term_months,
                operating_cost_per_loan=params.cost_per_loan, pd_horizon_months=params.pd_horizon_months,
                monthly_prepayment_rate=params.monthly_prepayment_rate,
                cashflow_utilization_rate=params.cashflow_utilization_rate,
            )
            unit_cashflows = tuple(float(values.sum()) for values in unit[:3])
        band_cells: list[PricingCell] = []
        for limit in limit_grid:
            for rate in rate_grid:
                if response_grid is not None:
                    cell = _response_price_cell(band_label, float(limit), float(rate), band_risk, params,
                                                response_grid, mask, unit)
                else:
                    cell = _price_cell(band_label, float(limit), float(rate), count, band_pd, params, unit_cashflows)
                cells.append(cell)
                band_cells.append(cell)

        feasible_cells = [cell for cell in band_cells if cell.feasible]
        if feasible_cells:
            # Max expected profit, ties broken by lower rate then lower limit for a
            # stable, borrower-friendlier deterministic pick.
            best = max(
                feasible_cells,
                key=lambda c: (c.expected_profit, -c.rate, -c.limit),
            )
            recommended.append({"band": best.band, "limit": best.limit, "rate": best.rate})
        elif count > 0 and all(getattr(cell, "response_status", "supported") != "supported" for cell in band_cells):
            red_flags.append({"code": "offer_response_unavailable", "level": "amber",
                              "message": f"分数带 {band_label} 的报价缺少拟合后可用特征或完整的训练价格支持。"})
        elif count > 0:
            red_flags.append({
                "code": "negative_profit_band",
                "level": "red",
                "message": f"分数带 {band_label} 无可行（roa≥0 且 EL/EAD 达标）的额度/定价档。",
            })

    if pd_proxy_used:
        red_flags.insert(0, {
            "code": "pd_proxy_used",
            "level": "amber",
            "message": "未提供 PD 列，已用各分数带经验坏率作为 PD 代理，EL 仅供参考。",
        })

    result_type = ResponsePricingResult if price_response is not None else LimitPricingResult
    return result_type(
        matrix=tuple(cells),
        recommended=tuple(recommended),
        band_edges=tuple(edges),
        red_flags=tuple(red_flags),
        formula_version=convention["formula_version"],
        warnings=tuple(convention["warnings"]),
        pd_horizon_adjusted=convention["pd_horizon_adjusted"],
        **({"response_model_hash": price_response.model_hash} if price_response is not None else {}),
    )


def _response_price_cell(band, limit, rate, risk, params, response_grid, mask, unit):
    responses = response_grid(mask, limit, rate)
    count = len(risk)
    supported = sum(row is not None for row in responses)
    if supported != count or not count:
        status = "outside_support_or_unavailable_features" if count else "empty_band"
        return ResponsePricingCell(band, limit, rate, count, None, None, None, None, None, False,
                                   status, supported, None)
    probability = pd.Series([r["draw_probability"] for r in responses], index=risk.index, dtype=float)
    utilization = pd.Series([r["utilization_if_drawn"] for r in responses], index=risk.index, dtype=float)
    drawn = probability * utilization * limit
    ead, expected_draws = float(drawn.sum()), float(probability.sum())
    loss = float((drawn * unit.expected_loss).sum())
    profit = float((drawn * (rate * unit.revenue - unit.expected_loss - unit.funding_cost)).sum()) - expected_draws * params.cost_per_loan
    roa = profit / ead
    pd_if_drawn = float((probability * unit.pd).sum()) / expected_draws
    return ResponsePricingCell(band, limit, rate, count, pd_if_drawn, loss, ead, profit, roa,
                               roa >= 0 and loss / ead <= params.el_ead_max, "supported", supported, expected_draws)


def _price_cell(
    band: str,
    limit: float,
    rate: float,
    count: int,
    band_pd: float,
    params: PricingParams,
    unit_cashflows: tuple[float, float, float] | None = None,
) -> PricingCell:
    if unit_cashflows is not None:
        interest, loss, funding = unit_cashflows
        ead = limit * params.cashflow_utilization_rate * count
        total_el = loss * limit
        profit = limit * (interest * rate - loss - funding) - params.cost_per_loan * count
        roa = profit / ead if ead else 0.0
        feasible = ead > 0 and roa >= 0 and total_el / ead <= params.el_ead_max
        return PricingCell(band, limit, rate, count, band_pd, total_el, ead, profit, roa, feasible)
    ead_per_loan = float(limit)
    components = profit_components(
        ead=ead_per_loan, pd_values=float(band_pd), annual_rate=float(rate),
        funding_rate=float(params.funding_rate), lgd=float(params.lgd),
        term_months=params.term_months, operating_cost_per_loan=float(params.cost_per_loan),
        default_timing_fraction=params.default_timing_fraction,
        # band_pd has already been converted to the loan horizon before averaging.
        pd_horizon_months=None,
    )
    revenue, el_per_loan, funding, op = components[:4]
    profit_per_loan = revenue - el_per_loan - funding - op

    total_ead = ead_per_loan * count
    total_el = el_per_loan * count
    expected_profit = profit_per_loan * count
    roa = expected_profit / total_ead if total_ead else 0.0
    el_ead_ratio = el_per_loan / ead_per_loan if ead_per_loan else 0.0
    feasible = bool(roa >= 0.0 and el_ead_ratio <= float(params.el_ead_max) and count > 0)
    return PricingCell(
        band=band,
        limit=float(limit),
        rate=float(rate),
        count=count,
        pd=float(components.pd),
        el=total_el,
        ead=total_ead,
        expected_profit=expected_profit,
        roa=roa,
        feasible=feasible,
    )


def _pricing_inputs(
    frame: pd.DataFrame,
    *,
    score_col: str,
    target_col: str | None,
    pd_col: str | None,
) -> tuple[pd.Series, pd.Series]:
    if frame.empty:
        raise StrategyError("limit_pricing_matrix requires a non-empty dataset")
    risk_col = pd_col if pd_col is not None else target_col
    _assert_columns(frame, [score_col, risk_col])
    try:
        scores = pd.to_numeric(frame[score_col], errors="raise").astype(float)
    except (TypeError, ValueError) as exc:
        raise StrategyError("score_col must contain finite numeric values") from exc
    if scores.isna().any() or not scores.map(math.isfinite).all():
        raise StrategyError("score_col must contain finite numeric values")
    try:
        risk = pd.to_numeric(frame[risk_col], errors="raise").astype(float)
    except (TypeError, ValueError) as exc:
        raise StrategyError(f"{risk_col} must contain finite numeric values") from exc
    if risk.isna().any() or not risk.map(math.isfinite).all():
        raise StrategyError(f"{risk_col} must contain finite numeric values")
    if pd_col is not None:
        if ((risk < 0.0) | (risk > 1.0)).any():
            raise StrategyError("pd_col values must be between 0 and 1")
    elif not set(risk.unique()).issubset({0.0, 1.0}):
        raise StrategyError("target_col must be binary 0/1")
    return scores, risk


def _band_pd(
    values: pd.Series,
    *,
    pd_proxy: bool,
    target_bad_value: int,
    term_months: int | None = None,
    pd_horizon_months: int | None = None,
) -> float:
    if values.empty:
        return 0.0
    if not pd_proxy:
        if pd_horizon_months is not None and pd_horizon_months != term_months:
            values = 1.0 - (1.0 - values) ** (float(term_months) / pd_horizon_months)
        return float(values.mean())
    # PD proxy: the band's empirical bad rate under the governed target polarity.
    probability = float((values == target_bad_value).mean())
    if pd_horizon_months is not None and pd_horizon_months != term_months:
        probability = 1.0 - (1.0 - probability) ** (float(term_months) / pd_horizon_months)
    return probability


def _fmt_edge(value: float) -> str:
    return f"{value:g}"


__all__ = [
    "LimitPricingResult",
    "PricingCell",
    "PricingParams",
    "limit_pricing_matrix",
]
