"""Hand-calculated profit conventions shared by analysis and pricing."""

from dataclasses import asdict, replace
import hashlib
import json
import math

import pandas as pd
import pytest

from marvis.packs.strategy.economics import pricing_metrics
from marvis.packs.strategy.pricing import PricingParams, limit_pricing_matrix
from marvis.packs.strategy.profit import ProfitParams, profit_calc


def _params(**overrides):
    return ProfitParams(
        annual_rate=0.24,
        funding_rate=0.04,
        lgd=0.6,
        operating_cost_per_loan=50.0,
        term_months=12,
        **overrides,
    )


def _result(params, *, pd_value=0.1):
    return profit_calc(
        pd.DataFrame({"ead": [10_000.0], "pd": [pd_value]}),
        segment_col=None,
        ead_col="ead",
        pd_col="pd",
        params=params,
    )[0]


def test_profit_stops_half_of_defaulted_borrowers_interest():
    result = _result(_params())
    assert result.revenue == pytest.approx(2280.0)
    assert result.expected_loss == pytest.approx(600.0)
    assert result.net_profit == pytest.approx(1230.0)
    assert result.formula_version == "profit.v2"
    assert "未声明 PD 观察期" in " ".join(result.warnings)


def test_limit_pricing_uses_the_same_hand_calculated_profit():
    result = limit_pricing_matrix(
        pd.DataFrame({"score": [1.0], "pd": [0.1]}),
        score_col="score",
        pd_col="pd",
        band_edges=[0.0, 2.0],
        limit_grid=[10_000.0],
        rate_grid=[0.24],
        params=PricingParams(
            lgd=0.6, funding_rate=0.04, term_months=12, cost_per_loan=50.0
        ),
    )
    assert result.matrix[0].expected_profit == pytest.approx(1230.0)
    assert result.formula_version == "profit.v2"


def test_pricing_converts_each_probability_before_averaging_a_risk_band():
    frame = pd.DataFrame({"score": [1.0, 1.0], "ead": [10_000.0] * 2, "pd": [0.1, 0.5]})
    pricing = limit_pricing_matrix(
        frame, score_col="score", pd_col="pd", band_edges=[0.0, 2.0],
        limit_grid=[10_000.0], rate_grid=[0.24],
        params=PricingParams(lgd=0.6, funding_rate=0.04, term_months=12,
                             cost_per_loan=50.0, pd_horizon_months=6),
    )
    profit = profit_calc(frame, segment_col=None, ead_col="ead", pd_col="pd",
                         params=_params(pd_horizon_months=6))[0]
    assert pricing.matrix[0].pd == pytest.approx((0.19 + 0.75) / 2)
    assert pricing.matrix[0].expected_profit == pytest.approx(profit.net_profit)


def test_typed_pricing_economics_use_the_same_profit_convention():
    result = pricing_metrics(
        pd.Series([0.24]), pd.Series([0]),
        ead=10_000.0, pd=0.1, lgd=0.6, funding_rate=0.04,
        term_months=12, operating_cost_per_loan=50.0,
    )
    assert result["economics"]["revenue"] == pytest.approx(2280.0)
    assert result["economics"]["profit"] == pytest.approx(1230.0)
    assert result["profit_convention"]["formula_version"] == "profit.v2"


def test_pd_observation_period_is_converted_before_income_and_loss():
    result = _result(_params(pd_horizon_months=6))
    # A six-month PD of 10% becomes 1 - 0.9**2 = 19% over twelve months.
    assert result.revenue == pytest.approx(2172.0)
    assert result.expected_loss == pytest.approx(1140.0)
    assert result.net_profit == pytest.approx(582.0)
    assert result.pd_horizon_adjusted is True
    assert not any("未声明" in warning for warning in result.warnings)


def test_full_default_interest_preserves_legacy_floating_point_values():
    params = replace(_params(default_timing_fraction=1.0), term_months=5)
    frame = pd.DataFrame({"ead": [123.4567, 9876.54321], "pd": [0.0017, 0.237]})
    result = profit_calc(
        frame, segment_col=None, ead_col="ead", pd_col="pd", params=params
    )[0]
    term = float(params.term_months) / 12.0
    revenue = float((frame.ead * params.annual_rate * term).sum())
    loss = float((frame.ead * frame.pd * params.lgd).sum())
    funding = float((frame.ead * params.funding_rate * term).sum())
    operating = float(len(frame) * params.operating_cost_per_loan)
    assert result.revenue.hex() == revenue.hex()
    assert result.expected_loss.hex() == loss.hex()
    assert result.funding_cost.hex() == funding.hex()
    assert result.net_profit.hex() == (revenue - loss - funding - operating).hex()


def test_interest_correction_increases_with_default_probability():
    old = _params(default_timing_fraction=1.0)
    new = _params(default_timing_fraction=0.5)
    differences = [
        _result(old, pd_value=value).net_profit - _result(new, pd_value=value).net_profit
        for value in [0.0, 0.1, 0.5, 1.0]
    ]
    assert differences == pytest.approx([0.0, 120.0, 600.0, 1200.0])


@pytest.mark.parametrize("kwargs", [
    {"default_timing_fraction": -0.1}, {"default_timing_fraction": 1.1},
    {"default_timing_fraction": float("nan")}, {"default_timing_fraction": True},
    {"pd_horizon_months": 0}, {"pd_horizon_months": 6.5},
    {"pd_horizon_months": True},
])
def test_profit_rejects_invalid_timing_or_observation_period(kwargs):
    with pytest.raises(ValueError):
        _result(_params(**kwargs))


def test_legacy_profit_rows_do_not_silently_claim_the_new_formula():
    from marvis.packs.strategy.contracts import ProfitResult

    legacy = {
        "segment": "all", "count": 1, "revenue": 2400.0,
        "expected_loss": 600.0, "funding_cost": 400.0,
        "operating_cost": 50.0, "net_profit": 1350.0, "roa": 0.135,
    }
    loaded = ProfitResult(**legacy)
    assert loaded.formula_version is None
    assert all(asdict(loaded)[key] == value for key, value in legacy.items())


def test_typed_full_interest_preserves_historical_arithmetic_exactly():
    result = pricing_metrics(
        pd.Series([0.237]), pd.Series([0]), ead=9876.54321, pd=0.137,
        lgd=0.63, funding_rate=0.037, term_months=5,
        operating_cost_per_loan=17.45, default_timing_fraction=1.0,
    )["economics"]
    years = math.prod([5.0, 1.0 / 12.0])
    revenue = math.prod([9876.54321, 0.237, years])
    loss = math.prod([9876.54321, 0.137, 0.63])
    funding = math.prod([9876.54321, 0.037, years])
    assert result["revenue"].hex() == revenue.hex()
    assert result["expected_loss"].hex() == loss.hex()
    assert result["funding_cost"].hex() == funding.hex()
    assert result["profit"].hex() == math.fsum([revenue, -loss, -funding, -17.45]).hex()


def test_typed_legacy_roundtrip_retains_payload_hash_and_labels_old_formula():
    from marvis.agent.presenters.strategy_lifecycle import _render_backtest_strategy
    from marvis.packs.strategy.dsl import StrategyAction, StrategySpec
    from marvis.packs.strategy.typed_backtest import StrategyBacktestResult, run_typed_backtest

    result = run_typed_backtest(
        pd.DataFrame({"target": [0]}),
        StrategySpec(strategy_type="pricing", rules=(),
                     default_action=StrategyAction(type="pricing", value=0.24)),
        target_col="target",
        economics_inputs={
            "ead": 10_000.0, "pd": 0.1, "lgd": 0.6, "funding_rate": 0.04,
            "term_months": 12, "operating_cost_per_loan": 50.0,
            "default_timing_fraction": 1.0,
        },
    )
    historical = result.to_dict()
    historical["normalized_input"].pop("profit_convention")
    for key in ("economics_input_kinds", "economics_input_evidence"):
        historical["normalized_input"][key].pop("default_timing_fraction")
    historical["warnings"] = []
    original = json.dumps(historical, sort_keys=True).encode()
    reloaded = StrategyBacktestResult.from_dict(historical).to_dict()
    assert hashlib.sha256(json.dumps(reloaded, sort_keys=True).encode()).digest() == hashlib.sha256(original).digest()
    assert reloaded["economics"]["profit"] == 1350.0
    assert "旧利润口径" in _render_backtest_strategy(reloaded)[0]
    assert "profit_convention" not in reloaded["normalized_input"]


def test_segment_analysis_uses_shared_profit_formula():
    from marvis.packs.analysis.segment import segment_profile
    from marvis.agent.renderers import _render_segment_profile

    result = segment_profile(
        pd.DataFrame({"segment": ["A"], "ead": [10_000.0], "pd": [0.1]}),
        segment_col="segment", ead_col="ead", pd_col="pd", profit_params=_params(),
    )
    assert result.segments[0].net_profit == pytest.approx(1230.0)
    assert result.profit_convention["formula_version"] == "profit.v2"
    rendered = _render_segment_profile(asdict(result))[0]
    assert "现行利润口径" in rendered
    assert "未声明 PD 观察期" in rendered
    historical = asdict(result)
    historical.pop("profit_convention")
    assert "旧利润口径" in _render_segment_profile(historical)[0]


def test_profit_timing_options_survive_api_agent_and_tool_boundaries():
    from marvis.api_schemas import StrategyProfitInputRequest
    from marvis.domain import StrategyProfitInput
    from marvis.agent.strategy_request_compiler.core import _optional_profit, _optional_economics_inputs
    from marvis.packs.strategy.tools import _profit_params, _typed_economics_inputs

    params = asdict(_params(default_timing_fraction=0.25, pd_horizon_months=6))
    request = {"ead_col": "ead", "pd_col": "pd", **params}
    persisted = StrategyProfitInput(**StrategyProfitInputRequest(**request).model_dump())
    assert persisted.default_timing_fraction == 0.25
    assert persisted.pd_horizon_months == 6
    compiled = _optional_profit({"profit": request}, ("ead", "pd"))
    parsed = _profit_params(compiled)
    assert parsed.default_timing_fraction == 0.25
    assert parsed.pd_horizon_months == 6
    economics = {
        "ead_col": "ead", "pd_col": "pd", "lgd_value": 0.6,
        "funding_rate_value": 0.04, "term_months_value": 12,
        "operating_cost_per_loan_value": 50.0,
        "default_timing_fraction": 0.25, "pd_horizon_months": 6,
    }
    compiled = _optional_economics_inputs(
        {"economics_inputs": economics}, strategy_type="pricing", whitelist=("ead", "pd")
    )
    frame = pd.DataFrame({"ead": [10_000.0], "pd": [0.1]})
    resolved = _typed_economics_inputs(frame, strategy_type="pricing", payload=compiled)
    measured = pricing_metrics(pd.Series([0.24]), pd.Series([0]), **resolved)
    assert measured["economics"]["profit"] == pytest.approx(468.0)
    assert measured["profit_convention"]["pd_horizon_adjusted"] is True


def test_monitoring_preserves_the_adopted_profit_convention_without_rewriting_plan():
    from marvis.packs.strategy.monitor_tools import _resolve_economics_inputs
    from marvis.packs.strategy.monitoring_plan import MonitoringPlan, canonical_monitoring_plan_hash
    from marvis.packs.strategy.profit import profit_convention

    bindings = {
        name: {"kind": "scalar", "value": value} for name, value in {
            "ead": 10_000.0, "pd": 0.1, "lgd": 0.6, "funding_rate": 0.04,
            "term_months": 12, "operating_cost_per_loan": 50.0,
        }.items()
    }
    for convention, expected in [(None, 1350.0), (profit_convention(term_months=12), 1230.0)]:
        plan = MonitoringPlan(
            strategy_id="pricing", version=1, economics_bindings=bindings,
            expectation_baseline={} if convention is None else {"profit_convention": convention},
        )
        original = canonical_monitoring_plan_hash(plan)
        resolved = _resolve_economics_inputs(pd.DataFrame(index=[0]), plan, strategy_type="pricing")
        result = pricing_metrics(pd.Series([0.24]), pd.Series([0]), **resolved)
        assert result["economics"]["profit"] == pytest.approx(expected)
        assert canonical_monitoring_plan_hash(plan) == original
