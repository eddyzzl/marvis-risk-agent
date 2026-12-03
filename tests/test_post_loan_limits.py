from copy import deepcopy
from decimal import Decimal
import json

import pandas as pd
import pytest

from marvis.packs.strategy.post_loan_limits import LimitAdjustmentRequest, assess_limit_adjustments


AS_OF = "2026-07-01T00:00:00Z"
BEFORE = "2026-06-30T00:00:00Z"
AFTER = "2026-07-02T00:00:00Z"


def _declaration():
    return {
        "account_col": "account", "observation_at_col": "observation", "known_at_col": "available",
        "observation_at": AS_OF, "availability_basis": "Publisher-declared snapshot availability",
        "currency_col": "ccy", "current_limit_col": "line", "used_balance_col": "drawn",
        "amount_unit": "major", "balance_floor_policy": "floor_at_balance",
        "currency_units": [{"currency": "CNY", "minor_unit_exponent": 2, "definition_source": "sample schedule"},
                           {"currency": "JPY", "minor_unit_exponent": 0, "definition_source": "sample schedule"}],
        "rules": [
            {"rule_id": "raise", "currency": "CNY",
             "condition": {"op": "compare", "field": "grade", "operator": ">=", "value": 7},
             "target_limit_minor": 20000},
            {"rule_id": "lower", "currency": "CNY",
             "condition": {"op": "compare", "field": "grade", "operator": "<=", "value": 7},
             "target_limit_col": "offer"},
        ],
        "risk_scenario": {"basis": "Reviewed one-year assumptions", "pd_horizon_months": 12,
                          "pd": {"column": "PD"}, "lgd": 0.5, "utilization": 0.8},
    }


def _frame():
    return pd.DataFrame([
        ["up", AS_OF, AS_OF, "CNY", Decimal("100.00"), "30.00", 7, "20", "0.10"],
        ["down", AS_OF, BEFORE, "CNY", "100", "50", 2, "40", "0.25"],
        ["same", AS_OF, BEFORE, "JPY", 4000, 1200, 7, "100", None],
        ["future", AS_OF, AFTER, "CNY", "1000", 900, 7, "900", "1"],
        ["up", BEFORE, BEFORE, "CNY", "20", 0, 7, "20", "0.25"],
    ], columns=["account", "observation", "available", "ccy", "line", "drawn", "grade", "offer", "PD"])


def test_first_matching_rule_exact_amounts_and_matched_risk_populations():
    frame = _frame()
    original = frame.copy(deep=True)
    request = LimitAdjustmentRequest.model_validate(_declaration())
    result = assess_limit_adjustments(frame, request)
    assert result["declaration_sha256"] == request.content_hash
    assert result["counts"] == {"source_rows": 5, "other_observation_rows": 1, "snapshot_accounts": 4,
                                "excluded_accounts": 1}
    up, down, unchanged, future = result["rows"]
    assert (up["rule_id"], up["status"], up["delta_limit_minor"]) == ("raise", "increase", 10000)
    assert (down["requested_target_minor"], down["candidate_limit_minor"], down["reason"]) == (
        4000, 5000, "floored_at_balance")
    assert down["candidate_available_minor"] == 0
    assert unchanged["reason"] == "no_matching_rule"
    assert future == {"source_position": 3, "account_id": "future", "status": "excluded",
                      "reason": "not_known_at_observation"}
    cny, jpy = result["by_currency"]
    assert cny["adjusted_accounts"] == 2
    assert cny["paired_totals"] == {
        "current_limit_minor": 20000, "candidate_limit_minor": 25000, "used_balance_minor": 8000,
        "current_available_minor": 12000, "candidate_available_minor": 17000, "delta_limit_minor": 5000,
        "increase_amount_minor": 10000, "decrease_amount_minor": 5000,
    }
    # EAD = max(drawn, limit x .8). "up": 8000 -> 16000, EL 400 -> 800 (PD .1, LGD .5).
    # "down" is cut to its drawn 5000: EAD 8000 -> max(5000, 4000) = 5000, so EL
    # 1000 -> 625; the drawn balance keeps its exposure (limit x .8 alone would
    # claim 4000 and a 500 saving).
    el = cny["risk"]["totals"]
    assert Decimal(el["current_el_minor"]) == 1400
    assert Decimal(el["candidate_el_minor"]) == 1425
    assert Decimal(el["delta_el_minor"]) == 25
    assert Decimal(el["delta_ead_minor"]) == 5000
    assert jpy["paired_totals"]["current_limit_minor"] == 4000
    assert jpy["paired_totals"]["candidate_available_minor"] == 2800
    assert jpy["risk"] == {"covered_accounts": 0, "unavailable_accounts": 1, "totals": None}
    assert "risk" not in unchanged and unchanged["risk_unavailable_reason"] == "invalid_or_missing_rate"
    json.dumps(result, allow_nan=False)
    pd.testing.assert_frame_equal(frame, original)


def test_exclusions_are_counted_without_publishing_a_candidate_or_imputing_zero():
    spec = _declaration() | {"balance_floor_policy": "exclude", "risk_scenario": None}
    frame = _frame().iloc[[0] * 8].copy().reset_index(drop=True)
    frame["grade"] = frame["grade"].astype(object)
    frame["account"] = [f"acct-{i}" for i in range(len(frame))]
    for i, (field, value) in enumerate([("line", "10.005"), ("line", 100.0), ("drawn", -1),
                                        ("drawn", 200), ("ccy", "USD"), ("grade", "unknown"),
                                        ("available", None), ("grade", 4)]):
        frame.at[i, field] = value
    result = assess_limit_adjustments(frame, spec)
    assert result["counts"]["excluded_accounts"] == 8
    assert [row["reason"] for row in result["rows"]] == [
        "current_limit_minor_invalid", "current_limit_minor_invalid", "used_balance_minor_invalid",
        "current_limit_below_balance", "currency_undeclared", "condition_value_invalid",
        "known_time_invalid", "target_below_balance",
    ]
    assert all("candidate_limit_minor" not in row for row in result["rows"])
    assert all(unit["paired_totals"] is None and "risk" not in unit for unit in result["by_currency"])


def test_same_limit_as_balance_and_minimum_currency_unit_use_exact_math():
    spec = _declaration() | {"amount_unit": "minor", "balance_floor_policy": "exclude"}
    frame = _frame().iloc[:2].copy()
    frame["line"] = [10**15, 10**15]
    frame["drawn"] = [10**15 - 1, 10**15 - 1]
    frame["grade"] = 0
    frame["offer"] = [10**15 - 1, 10**15]
    frame["PD"] = "0.000000000000000001"
    result = assess_limit_adjustments(frame, spec)
    assert [row["status"] for row in result["rows"]] == ["decrease", "unchanged"]
    assert result["by_currency"][0]["paired_totals"]["delta_limit_minor"] == -1
    # The line is almost fully drawn: EAD is the drawn balance before and after the
    # one-unit cut, so the exact EL change is zero (not limit x utilization's -4e-19).
    assert Decimal(result["by_currency"][0]["risk"]["totals"]["delta_el_minor"]) == 0


@pytest.mark.parametrize("damage", [
    "duplicate_account", "duplicate_rule", "unknown_field", "partial_risk", "currency_conflict", "missing_as_of",
    "naive_observation", "submicrosecond", "timezone_missing", "duplicate_columns", "no_snapshot", "unknown_rule",
])
def test_invalid_declarations_and_snapshot_identities_stop_the_assessment(damage):
    frame = _frame()
    spec = deepcopy(_declaration())
    if damage == "duplicate_account":
        frame.at[1, "account"] = "up"
    elif damage == "duplicate_rule":
        spec["rules"][1]["rule_id"] = "raise"
    elif damage == "unknown_field":
        spec["rules"][1]["condition"]["field"] = "absent"
    elif damage == "partial_risk":
        del spec["risk_scenario"]["utilization"]
    elif damage == "currency_conflict":
        spec["currency_units"][1]["currency"] = "CNY"
    elif damage == "missing_as_of":
        frame.at[0, "observation"] = None
    elif damage == "naive_observation":
        frame.at[0, "observation"] = "2026-07-01T00:00:00"
    elif damage == "submicrosecond":
        spec["observation_at"] = "2026-07-01T00:00:00.0000001Z"
    elif damage == "timezone_missing":
        spec["observation_at"] = "2026-07-01T00:00:00"
    elif damage == "duplicate_columns":
        frame = pd.concat([frame, frame["line"]], axis=1)
    elif damage == "no_snapshot":
        frame["observation"] = BEFORE
    elif damage == "unknown_rule":
        spec["rules"][0]["condition"] = {"op": "unknown"}
    with pytest.raises((TypeError, ValueError)):
        assess_limit_adjustments(frame, spec)

def test_nullable_integer_keys_and_currency_offsets_preserve_snapshot_membership():
    frame = _frame().iloc[:2].copy()
    frame["account"] = pd.Series([10, 22], dtype="Int64")
    frame["observation"] = "2026-07-01T08:00:00+08:00"
    result = assess_limit_adjustments(frame, _declaration())
    assert [row["account_id"] for row in result["rows"]] == [10, 22]
    json.dumps(result, allow_nan=False)
    frame["account"] = [10, "10"]
    result = assess_limit_adjustments(frame, _declaration())
    assert [row["account_id"] for row in result["rows"]] == [10, "10"]
