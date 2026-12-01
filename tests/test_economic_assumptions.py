from dataclasses import replace

import pandas as pd
import pytest

from marvis.domain import StrategyProfitInput
from marvis.packs.strategy.economic_assumptions import assess_profit_assumptions


def contract(**changes):
    base = StrategyProfitInput(
        "ead",
        "pd",
        0.12,
        0.03,
        0.5,
        10.0,
        6,
        currency="CNY",
        assumption_sources={
            key: "owner-approved:2026-09"
            for key in (
                "ead",
                "pd",
                "annual_rate",
                "funding_rate",
                "lgd",
                "operating_cost_per_loan",
                "term_months",
                "conversion_rate",
                "utilization_rate",
            )
        },
    )
    return replace(base, **changes)


def frame():
    return pd.DataFrame({"ead": [1000.0, 2000.0], "pd": [0.02, 0.05]})


def test_hand_calculated_profit_and_sensitivity_reversal():
    result = assess_profit_assumptions(
        frame(), contract(), scenarios={"high_cost": {"operating_cost_per_loan": 50.0}}
    )
    values = result["economics"]
    assert values["revenue"] == 176.4
    assert values["expected_loss"] == 60.0
    assert values["funding_cost"] == 45.0
    assert values["operating_cost"] == 20.0
    assert values["profit"] == pytest.approx(51.4)
    assert result["sensitivity"][0]["economics"]["profit"] == pytest.approx(-28.6)
    assert result["sensitivity"][0]["profit_sign_reversed"] is True
    assert result["effect_stage"] == "estimated"
    assert result["causal_gain_verified"] is False
    assert "by_row" not in values


def test_currency_scale_normalizes_both_exposure_and_cost():
    smaller = frame().assign(ead=lambda f: f.ead / 1000)
    result = assess_profit_assumptions(
        smaller,
        contract(exposure_unit="currency_thousands", operating_cost_per_loan=0.01),
    )
    assert result["economics"]["profit"] == pytest.approx(51.4)
    assert result["currency"] == "CNY"
    assert result["output_unit"] == "currency_units"


@pytest.mark.parametrize(
    "changes",
    [
        {"currency": None},
        {"assumption_sources": {}},
        {"pd_col": "missing"},
        {"exposure_basis": "offered_limit"},
        {"exposure_basis": "offered_limit", "conversion_rate": 0.5},
    ],
)
def test_missing_economic_contract_never_invents_profit(changes):
    result = assess_profit_assumptions(frame(), contract(**changes))
    assert result["status"] == "insufficient_evidence"
    assert result["economics"] is None
    assert result["missing"]


def test_offered_limit_uses_conversion_utilization_and_per_loan_cost_consistently():
    result = assess_profit_assumptions(
        frame(),
        contract(
            exposure_basis="offered_limit",
            conversion_rate=0.5,
            utilization_rate=0.8,
            behavior_response_ref="unverified-paper",
        ),
    )
    assert result["economics"]["profit"] == pytest.approx(18.56)
    assert result["behavior_response_status"] == "not_validated"
    assert result["interpretation"] == "fixed_condition_scenario"


def test_invalid_sensitivity_and_unknown_denominator_rejected():
    for changes in (
        {"lgd": True},
        {"term_months": 1.5},
        {"funding_rate": float("nan")},
        {"invent_profit": 999},
    ):
        with pytest.raises(ValueError):
            assess_profit_assumptions(frame(), contract(), scenarios={"bad": changes})
    result = assess_profit_assumptions(frame().assign(ead=0.0), contract())
    assert result["economics"]["roa"] is None


def test_monthly_offer_converts_cost_and_exposure_once_and_keeps_old_wire_shape():
    from marvis.domain import StrategyTaskInput
    from marvis.repositories.tasks import _dump_strategy_input, _load_strategy_input
    from marvis.orchestrator.evidence import payload_hash

    old = contract()
    assert "monthly_prepayment_rate" not in old.to_dict()
    assert "cashflow_utilization_rate" not in old.to_dict()
    blob = _dump_strategy_input(StrategyTaskInput(profit=old))
    assert "monthly_prepayment_rate" not in blob
    assert _dump_strategy_input(_load_strategy_input(blob)) == blob
    assert assess_profit_assumptions(frame(), old)["assumptions_hash"] == payload_hash(old.to_dict())
    cashflow = {"pd_horizon_months": 12, "monthly_prepayment_rate": 1.0, "cashflow_utilization_rate": 0.5}
    offered = replace(old, exposure_basis="offered_limit", conversion_rate=0.4, utilization_rate=0.5,
        **cashflow, assumption_sources={**old.assumption_sources, **{key: "synthetic-contract" for key in cashflow}})
    result = assess_profit_assumptions(frame().assign(pd=0.0), offered)
    assert result["profit_convention"]["formula_version"] == "profit.v3"
    assert result["economics"]["total_ead"] == 600
    assert result["economics"]["revenue"] == pytest.approx(6)
    assert result["economics"]["operating_cost"] == 8
    assert result["economics"]["profit"] == pytest.approx(6 - 1.5 - 8)
    assert _load_strategy_input(_dump_strategy_input(StrategyTaskInput(profit=offered))).profit == offered
    undeclared = replace(offered, assumption_sources=old.assumption_sources)
    assert set(assess_profit_assumptions(frame(), undeclared)["missing"]) == {"source:" + key for key in cashflow}
    with pytest.raises(ValueError, match="drawn_ead"):
        replace(offered, exposure_basis="drawn_ead")
    with pytest.raises(ValueError, match="offered-limit"):
        replace(offered, utilization_rate=0.6)


def test_monthly_segment_profile_keeps_source_profit_terms_and_pending_rows():
    from marvis.packs.analysis.errors import AnalysisError
    from marvis.packs.analysis.segment import segment_profile
    from marvis.packs.analysis.tools import _profit_params

    data = pd.DataFrame({"cohort": ["A", "B"], "ead": [100, 200], "pd": [0.0, 1.0]})
    raw = {"annual_rate": 0.12, "funding_rate": 0.06, "lgd": 0.6, "operating_cost_per_loan": 2, "term_months": 2,
           "pd_horizon_months": 12, "monthly_prepayment_rate": 1, "cashflow_utilization_rate": 0.8}
    args = dict(segment_col="cohort", profit_params=_profit_params(raw), ead_col="ead", pd_col="pd")
    result = segment_profile(data, **args)
    assert result.profit_convention["formula_version"] == "profit.v3"
    assert [r.net_profit for r in result.segments] == pytest.approx([0.8 - 0.4 - 2, -96 - 0.8 - 2])
    with pytest.raises(AnalysisError):
        segment_profile(data.assign(pd=None), **args)
    with pytest.raises(ValueError, match="integer|whole"):
        segment_profile(data, **{**args,"profit_params": _profit_params({**raw, "term_months": 1.5})})
