"""S6 (A3) limit x pricing matrix: deterministic band x limit x rate profit grid.

Each cell's expected-profit/EL uses the SAME per-loan formula as the shared profit
kernel (marvis.packs.strategy.profit) -- a double-manual lock rather than importing
it, because a pricing cell prices a HYPOTHETICAL limit (EAD = the grid limit, not an
observed ead_col) at a HYPOTHETICAL annual rate, so profit_calc's per-row EAD/rate
columns do not apply. Keeping the arithmetic identical (revenue = EAD*rate*term,
EL = EAD*PD*LGD, funding = EAD*funding_rate*term, op = cost_per_loan) means a change
to the profit convention only has to be mirrored in one small place, and the unit
tests hand-check every cell against this exact formula.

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
from marvis.packs.strategy.profit import (
    PROFIT_FORMULA_VERSION, profit_components, profit_convention,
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
    pd: float
    el: float
    ead: float
    expected_profit: float
    roa: float
    feasible: bool


@dataclass(frozen=True)
class PricingParams:
    lgd: float
    funding_rate: float
    term_months: int
    cost_per_loan: float
    el_ead_max: float = _DEFAULT_EL_EAD_MAX
    default_timing_fraction: float = 0.5
    pd_horizon_months: int | None = None


@dataclass(frozen=True)
class LimitPricingResult:
    matrix: tuple[PricingCell, ...]
    recommended: tuple[dict, ...]
    band_edges: tuple[float, ...]
    red_flags: tuple[dict, ...]
    formula_version: str | None = None
    warnings: tuple[str, ...] = ()
    pd_horizon_adjusted: bool = False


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
) -> LimitPricingResult:
    convention = profit_convention(
        default_timing_fraction=params.default_timing_fraction,
        pd_horizon_months=params.pd_horizon_months, term_months=params.term_months,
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

        band_cells: list[PricingCell] = []
        for limit in limit_grid:
            for rate in rate_grid:
                cell = _price_cell(
                    band_label, float(limit), float(rate), count, band_pd, params
                )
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

    return LimitPricingResult(
        matrix=tuple(cells),
        recommended=tuple(recommended),
        band_edges=tuple(edges),
        red_flags=tuple(red_flags),
        formula_version=PROFIT_FORMULA_VERSION,
        warnings=tuple(convention["warnings"]),
        pd_horizon_adjusted=convention["pd_horizon_adjusted"],
    )


def _price_cell(
    band: str,
    limit: float,
    rate: float,
    count: int,
    band_pd: float,
    params: PricingParams,
) -> PricingCell:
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
