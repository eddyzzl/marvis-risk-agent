import pandas as pd
import pytest

from marvis.packs.strategy.economics import pricing_metrics
from marvis.packs.strategy.pricing import PricingParams, limit_pricing_matrix
from marvis.packs.strategy.profit import ProfitParams, profit_calc, profit_components


def assumptions(**changes):
    return {
        "annual_rate": 0.12,
        "funding_rate": 0.06,
        "lgd": 0.5,
        "term_months": 2,
        "operating_cost_per_loan": 5.0,
        "pd_horizon_months": 1,
        "monthly_prepayment_rate": 0.2,
        "cashflow_utilization_rate": 0.5,
        **changes,
    }


def test_two_month_cashflows_reconcile_with_hand_schedule():
    args = assumptions()
    cash = profit_components(ead=2000.0, pd_values=0.1, **args)
    # 1,000 opening drawn principal. Normal first payment leaves 500.
    # 90% pay interest in month one; 72% enter and 64.8% pay in month two.
    assert cash.revenue == pytest.approx(9 + 3.24)
    assert cash.expected_loss == pytest.approx(50 + 18)
    assert cash.funding_cost == pytest.approx(5 + 1.8)
    assert cash.pd == pytest.approx(0.19)
    frame = pd.DataFrame({"limit": [2000.0], "risk": [0.1]})
    (result,) = profit_calc(
        frame,
        segment_col=None,
        ead_col="limit",
        pd_col="risk",
        params=ProfitParams(**args),
    )
    assert result.formula_version == "profit.v3"
    assert result.roa == pytest.approx((12.24 - 68 - 6.8 - 5) / 1000)
    measured = pricing_metrics(
        pd.Series([0.12]),
        pd.Series([0]),
        ead=frame.limit,
        pd=frame.risk,
        **{k: v for k, v in args.items() if k != "annual_rate"},
    )
    assert measured["economics"]["total_ead"] == 1000
    assert measured["economics"]["profit"] == pytest.approx(result.net_profit)
    assert measured["profit_convention"]["formula_version"] == "profit.v3"


@pytest.mark.parametrize(
    ("risk", "prepay", "revenue", "loss", "funding"),
    [
        (0.0, 0.0, 15.0, 0.0, 7.5),
        (1.0, 0.0, 0.0, 500.0, 5.0),
        (0.0, 1.0, 10.0, 0.0, 5.0),
    ],
)
def test_default_prepayment_and_scheduled_runoff(risk, prepay, revenue, loss, funding):
    result = profit_components(
        ead=2000.0, pd_values=risk, **assumptions(monthly_prepayment_rate=prepay)
    )
    assert result[:3] == pytest.approx((revenue, loss, funding))


def test_pricing_grid_aggregates_heterogeneous_pd_after_account_cashflow():
    args = assumptions()
    frame = pd.DataFrame({"score": [0.4, 0.6], "pd": [0.0, 1.0]})
    matrix = limit_pricing_matrix(
        frame,
        score_col="score",
        pd_col="pd",
        band_edges=[0, 1],
        limit_grid=[2000],
        rate_grid=[0.12],
        params=PricingParams(
            cost_per_loan=args["operating_cost_per_loan"],
            **{
                k: v
                for k, v in args.items()
                if k not in {"operating_cost_per_loan", "annual_rate"}
            },
        ),
    )
    (cell,) = matrix.matrix
    assert matrix.formula_version == "profit.v3"
    assert cell.ead == 2000 and cell.el == pytest.approx(500)
    assert cell.expected_profit == pytest.approx(14 - 500 - 12 - 10)


@pytest.mark.parametrize(
    "updates",
    [
        {"monthly_prepayment_rate": None},
        {"cashflow_utilization_rate": None},
        {"pd_horizon_months": None},
        {"monthly_prepayment_rate": float("nan")},
        {"cashflow_utilization_rate": True},
        {"term_months": 1.5},
        {"default_timing_fraction": 1},
    ],
)
def test_incomplete_and_conflicting_cashflow_assumptions_fail(updates):
    with pytest.raises(ValueError):
        profit_components(ead=1000, pd_values=0.1, **assumptions(**updates))


def test_cutoff_and_approved_typed_population_agree_with_hand_schedule():
    from marvis.packs.strategy.dsl import StrategyAction, StrategySpec
    from marvis.packs.strategy.tradeoff import tradeoff_view
    from marvis.packs.strategy.typed_backtest import (
        ApprovalProfitInputs,
        run_typed_backtest,
        StrategyBacktestResult,
    )

    frame = pd.DataFrame(
        {"limit": [2000, 2000], "pd": [0.1, 0.1], "bad": [0, 1], "score": [0.9, 0.1]}
    )
    params = ProfitParams(**assumptions())
    spec = StrategySpec(
        strategy_type="approval",
        rules=(),
        default_action=StrategyAction(type="approval", value="approve"),
    )
    typed = run_typed_backtest(
        frame,
        spec,
        target_col="bad",
        approval_profit_inputs=ApprovalProfitInputs(
            params=params,
            ead_col="limit",
            pd_col="pd",
        ),
    ).to_dict()
    assert (
        typed["normalized_input"]["profit_convention"]["formula_version"] == "profit.v3"
    )
    assert StrategyBacktestResult.from_dict(typed).to_dict() == typed
    assert typed["economics"]["profit"] == pytest.approx(2 * (12.24 - 68 - 6.8 - 5))
    (result,) = tradeoff_view(
        frame,
        score_col="score",
        target_col="bad",
        cutoffs=[0.5],
        ead_col="limit",
        pd_col="pd",
        profit_params=params,
    )
    assert result.expected_profit == pytest.approx(typed["economics"]["profit"] / 2)
    typed["normalized_input"]["profit_convention"]["cashflow_utilization_rate"] = 1
    with pytest.raises(ValueError, match="differs from frozen"):
        StrategyBacktestResult.from_dict(typed)


def test_pool_impact_cube_and_candidate_pricing_use_drawn_principal():
    from marvis.packs.strategy.candidate_design import design_strategy_candidate
    from tests.test_strategy_candidate_design import (
        _pricing_frame,
        _pricing_design,
        _pricing_economics,
    )
    from tests.test_strategy_impact_cube import _build, _economics, _slices

    timed = {
        "monthly_prepayment_rate": 0.2,
        "cashflow_utilization_rate": 0.5,
        "pd_horizon_months": 12,
    }
    for kind in ("pricing", "approval"):
        bindings = {
            **_economics(kind),
            **{k: {"kind": "scalar", "value": v} for k, v in timed.items()},
        }
        cube = _build(kind, economics_bindings=bindings)
        slice_ = _slices(cube, family="overall", population_role="approval")[0]
        expected = 2250 if kind == "pricing" else 0
        assert slice_["economics"]["value"]["new"]["total_ead"] == expected
    result = design_strategy_candidate(
        _pricing_frame(),
        strategy_type="pricing",
        target_col="bad",
        candidate_design=_pricing_design(),
        economics_inputs={**_pricing_economics(), **timed},
    )
    assert result.design_evidence["bands"][0]["candidate_scores"][0]["total_ead"] == 300


def test_adopted_rate_monitor_retains_frozen_assumptions():
    from marvis.packs.strategy.monitor_tools import _resolve_economics_inputs
    from marvis.packs.strategy.monitoring_plan import MonitoringPlan
    from marvis.packs.strategy.profit import profit_convention

    timing = {
        "monthly_prepayment_rate": 0.2,
        "cashflow_utilization_rate": 0.5,
        "pd_horizon_months": 1,
    }
    bindings = {
        k: {"kind": "scalar", "value": v}
        for k, v in {
            "ead": 2000,
            "pd": 0.1,
            "lgd": 0.5,
            "funding_rate": 0.06,
            "term_months": 2,
            "operating_cost_per_loan": 5,
        }.items()
    }
    convention = profit_convention(term_months=2, **timing)

    def plan(bindings):
        return MonitoringPlan(
            strategy_id="pricing",
            version=1,
            economics_bindings=bindings,
            expectation_baseline={"profit_convention": convention},
        )

    resolved = _resolve_economics_inputs(
        pd.DataFrame(index=[0]), plan(bindings), strategy_type="pricing"
    )
    measured = pricing_metrics(pd.Series([0.12]), pd.Series([0]), **resolved)
    assert measured["profit_convention"] == convention
    assert measured["economics"]["profit"] == pytest.approx(12.24 - 68 - 6.8 - 5)
    bad = {**bindings, "monthly_prepayment_rate": {"kind": "scalar", "value": 0.3}}
    with pytest.raises(ValueError, match="differ from adopted"):
        _resolve_economics_inputs(
            pd.DataFrame(index=[0]), plan(bad), strategy_type="pricing"
        )
