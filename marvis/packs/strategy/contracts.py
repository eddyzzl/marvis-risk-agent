from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from marvis.packs.strategy.dsl import StrategySpec


@dataclass(frozen=True)
class VintageCurve:
    cohort_col: str
    mob_max: int
    cohorts: tuple[str, ...]
    curves: dict[str, list[float | None]]
    counts: dict[str, int]
    mob_axis: tuple[int, ...] = ()
    #: A1: point-level data-quality warnings surfaced by the vintage kernel (e.g. the
    #: snapshot-flag red flag when data looks cumulative but was declared incremental),
    #: mirroring RollRateMatrix.data_quality_warnings. Advisory only.
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class RollRateMatrix:
    states: tuple[str, ...]
    matrix: tuple[tuple[float, ...], ...]
    period: str
    base_counts: dict[str, float]
    #: DOM-8: id-level adjacent-observation month gaps (e.g. 202601 -> 202603), one
    #: dict per id with a gap, informational only -- never mutates the matrix itself.
    data_quality_warnings: tuple[dict, ...] = ()


@dataclass(frozen=True)
class ProfitResult:
    segment: str
    count: int
    revenue: float
    expected_loss: float
    funding_cost: float
    operating_cost: float
    net_profit: float
    roa: float
    # Missing on historical payloads: loading them must not upgrade their formula.
    formula_version: str | None = None
    warnings: tuple[str, ...] = ()
    pd_horizon_adjusted: bool = False


@dataclass(frozen=True)
class StrategyRule:
    condition: str
    decision: str
    value: Any
    rule_id: str | None = None
    priority: int | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class Strategy:
    id: str
    strategy_type: str
    rules: tuple[StrategyRule, ...]
    score_col: str | None
    default_decision: Any
    description: str
    # Canonical Strategy DSL. ``compare=False`` preserves the public V1 dataclass
    # equality contract while legacy/manual instances are upgraded lazily at the
    # execution and repository boundaries.
    spec: StrategySpec | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class BacktestResult:
    strategy_id: str
    approval_rate: float
    approved_count: int
    approved_bad_rate: float
    rejected_bad_rate: float
    # FIN-3 #4: None (not a fake 0.0) when a profit backtest was requested but the
    # pd_col / ead_col needed for the expected-loss chain was not supplied. profit_note
    # then carries the human-readable reason; 0.0 still means "no profit backtest
    # requested" (profit_params is None), and a float means a real computed profit.
    expected_profit: float | None
    swap_in_count: int
    swap_out_count: int
    swap_in_bad_rate: float | None
    swap_out_bad_rate: float | None
    by_segment: tuple[dict[str, Any], ...]
    profit_note: str | None = None
    rejected_count: int = 0
    review_count: int = 0
    review_rate: float = 0.0
    review_bad_rate: float | None = None


@dataclass(frozen=True)
class TradeoffPoint:
    cutoff: float
    approval_rate: float
    bad_rate: float
    expected_profit: float


__all__ = [
    "BacktestResult",
    "ProfitResult",
    "RollRateMatrix",
    "Strategy",
    "StrategyRule",
    "TradeoffPoint",
    "VintageCurve",
]
