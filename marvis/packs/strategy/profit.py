from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
import math
from typing import NamedTuple

import pandas as pd

from marvis.packs.strategy.contracts import ProfitResult

PROFIT_FORMULA_VERSION = "profit.v2"
PD_HORIZON_WARNING = "未声明 PD 观察期，按与贷款期限一致处理"
LEGACY_PROFIT_LABEL = "旧利润口径（违约户计全额利息）"


class ProfitComponents(NamedTuple):
    revenue: float | pd.Series
    expected_loss: float | pd.Series
    funding_cost: float | pd.Series
    operating_cost: float | pd.Series
    pd: float | pd.Series


def profit_components(
    *, ead, pd_values, annual_rate, funding_rate, lgd, term_months,
    operating_cost_per_loan, default_timing_fraction=0.5,
    pd_horizon_months=None, term_factor=None,
) -> ProfitComponents:
    """Compute the shared per-loan convention on already validated inputs.

    Scalar and aligned Series callers retain their own aggregation convention.
    ``term_factor`` preserves the historical arithmetic order of typed economics.
    """
    if pd_horizon_months is not None and float(pd_horizon_months) != float(term_months):
        pd_values = 1.0 - (1.0 - pd_values) ** (float(term_months) / pd_horizon_months)
    years = float(term_months) / 12.0 if term_factor is None else term_factor
    contractual_interest = ead * annual_rate * years
    # Preserve the exact old bytes when full interest is explicitly requested.
    revenue = contractual_interest if default_timing_fraction == 1.0 else (
        contractual_interest * (1.0 - pd_values)
        + contractual_interest * pd_values * default_timing_fraction
    )
    return ProfitComponents(
        revenue=revenue,
        expected_loss=ead * pd_values * lgd,
        funding_cost=ead * funding_rate * years,
        operating_cost=operating_cost_per_loan,
        pd=pd_values,
    )


def profit_convention(*, default_timing_fraction=0.5, pd_horizon_months=None,
                      term_months=None) -> dict:
    validate_profit_timing(default_timing_fraction, pd_horizon_months)
    terms = term_months if isinstance(term_months, pd.Series) else [term_months]
    return {
        "formula_version": PROFIT_FORMULA_VERSION,
        "default_timing_fraction": float(default_timing_fraction),
        "pd_horizon_months": pd_horizon_months,
        "pd_horizon_adjusted": pd_horizon_months is not None and any(
            term is not None and float(term) != pd_horizon_months for term in terms
        ),
        "warnings": [PD_HORIZON_WARNING] if pd_horizon_months is None else [],
    }


def profit_formula_label(formula_version: str | None) -> str:
    if formula_version is None:
        return LEGACY_PROFIT_LABEL
    if formula_version == PROFIT_FORMULA_VERSION:
        return "现行利润口径（违约户仅计违约前利息）"
    return "未知利润口径（请核对产物版本）"


def validate_profit_convention(value) -> None:
    fields = {
        "formula_version", "default_timing_fraction", "pd_horizon_months",
        "pd_horizon_adjusted", "warnings",
    }
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError("profit_convention fields are invalid")
    if value["formula_version"] != PROFIT_FORMULA_VERSION:
        raise ValueError("profit_convention formula_version is unsupported")
    validate_profit_timing(value["default_timing_fraction"], value["pd_horizon_months"])
    if not isinstance(value["pd_horizon_adjusted"], bool):
        raise ValueError("profit_convention pd_horizon_adjusted must be boolean")
    missing = value["pd_horizon_months"] is None
    if value["warnings"] != ([PD_HORIZON_WARNING] if missing else []):
        raise ValueError("profit_convention warnings do not match the PD horizon")
    if missing and value["pd_horizon_adjusted"]:
        raise ValueError("profit_convention cannot adjust an unspecified PD horizon")


def validate_profit_timing(default_timing_fraction, pd_horizon_months) -> None:
    if (
        isinstance(default_timing_fraction, bool)
        or not isinstance(default_timing_fraction, (int, float))
        or not math.isfinite(default_timing_fraction)
        or not 0.0 <= default_timing_fraction <= 1.0
    ):
        raise ValueError("default_timing_fraction must be a finite number between 0 and 1")
    if pd_horizon_months is not None and (
        isinstance(pd_horizon_months, bool)
        or not isinstance(pd_horizon_months, int)
        or not 1 <= pd_horizon_months <= 1200
    ):
        raise ValueError("pd_horizon_months must be an integer between 1 and 1200")


@dataclass(frozen=True)
class ProfitParams:
    annual_rate: float
    funding_rate: float
    lgd: float
    operating_cost_per_loan: float
    term_months: int
    default_timing_fraction: float = 0.5
    pd_horizon_months: int | None = None


def profit_calc(
    df: pd.DataFrame,
    *,
    segment_col: str | None,
    ead_col: str,
    pd_col: str,
    params: ProfitParams,
) -> list[ProfitResult]:
    required = [ead_col, pd_col]
    if segment_col:
        required.append(segment_col)
    _assert_columns(df, required)
    if df.empty:
        raise ValueError("profit_calc requires a non-empty dataset")
    _validate_profit_params(params)

    groups = [("all", df)] if not segment_col else df.groupby(segment_col, sort=True, dropna=False)
    return [
        _profit_result(str(segment), group, ead_col=ead_col, pd_col=pd_col, params=params)
        for segment, group in groups
    ]


def vintage_profit(
    df: pd.DataFrame,
    *,
    cohort_col: str,
    ead_col: str,
    pd_col: str,
    params: ProfitParams,
) -> dict[str, ProfitResult]:
    return {
        result.segment: result
        for result in profit_calc(
            df,
            segment_col=cohort_col,
            ead_col=ead_col,
            pd_col=pd_col,
            params=params,
        )
    }


def _profit_result(
    segment: str,
    group: pd.DataFrame,
    *,
    ead_col: str,
    pd_col: str,
    params: ProfitParams,
) -> ProfitResult:
    ead = pd.to_numeric(group[ead_col], errors="raise").astype(float)
    pd_values = pd.to_numeric(group[pd_col], errors="raise").astype(float)
    _validate_economic_series(ead, name="EAD", minimum=0.0)
    _validate_economic_series(pd_values, name="PD", minimum=0.0, maximum=1.0)
    ead_sum = float(ead.sum())
    components = profit_components(
        ead=ead, pd_values=pd_values, annual_rate=float(params.annual_rate),
        funding_rate=float(params.funding_rate), lgd=float(params.lgd),
        term_months=params.term_months, operating_cost_per_loan=params.operating_cost_per_loan,
        default_timing_fraction=params.default_timing_fraction,
        pd_horizon_months=params.pd_horizon_months,
    )
    revenue = float(components.revenue.sum())
    expected_loss = float(components.expected_loss.sum())
    funding_cost = float(components.funding_cost.sum())
    operating_cost = float(len(group) * float(params.operating_cost_per_loan))
    net_profit = revenue - expected_loss - funding_cost - operating_cost
    convention = profit_convention(
        default_timing_fraction=params.default_timing_fraction,
        pd_horizon_months=params.pd_horizon_months, term_months=params.term_months,
    )
    return ProfitResult(
        segment=segment,
        count=int(len(group)),
        revenue=revenue,
        expected_loss=expected_loss,
        funding_cost=funding_cost,
        operating_cost=operating_cost,
        net_profit=net_profit,
        roa=net_profit / ead_sum if ead_sum else 0.0,
        formula_version=PROFIT_FORMULA_VERSION,
        warnings=tuple(convention["warnings"]),
        pd_horizon_adjusted=convention["pd_horizon_adjusted"],
    )


def _assert_columns(df: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def _validate_profit_params(params: ProfitParams) -> None:
    validate_profit_timing(params.default_timing_fraction, params.pd_horizon_months)
    bounded = {
        "annual_rate": (params.annual_rate, 0.0, 1.0),
        "funding_rate": (params.funding_rate, 0.0, 1.0),
        "lgd": (params.lgd, 0.0, 1.0),
        "operating_cost_per_loan": (
            params.operating_cost_per_loan,
            0.0,
            1_000_000_000_000.0,
        ),
        "term_months": (params.term_months, 1.0, 1_200.0),
    }
    for name, (raw_value, minimum, maximum) in bounded.items():
        try:
            value = float(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"profit parameter {name} must be numeric") from exc
        if not math.isfinite(value):
            raise ValueError(f"profit parameter {name} must be finite")
        if not minimum <= value <= maximum:
            raise ValueError(
                f"profit parameter {name} must be between {minimum:g} and {maximum:g}"
            )
    if isinstance(params.term_months, bool) or float(params.term_months) != int(
        params.term_months
    ):
        raise ValueError("profit parameter term_months must be an integer")


def _validate_economic_series(
    values: pd.Series,
    *,
    name: str,
    minimum: float,
    maximum: float | None = None,
) -> None:
    if values.isna().any() or not values.map(math.isfinite).all():
        raise ValueError(f"{name} values must be finite")
    if (values < minimum).any():
        raise ValueError(f"{name} values must be >= {minimum:g}")
    if maximum is not None and (values > maximum).any():
        raise ValueError(f"{name} values must be <= {maximum:g}")


__all__ = ["ProfitParams", "profit_calc", "vintage_profit"]
