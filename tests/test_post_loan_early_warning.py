"""Hand-checked behavior score, rule and mature-outcome cases."""
import copy

import pandas as pd
import pytest

from marvis.packs.strategy.post_loan_warning import assess_early_warnings

OBS = "2025-01-01T00:00:00Z"
END = "2025-02-01T00:00:00Z"
EVAL = "2025-03-01T00:00:00Z"


def example():
    frame = pd.DataFrame({
        "account": ["A", "B", "C", "D", "E", "F"], "as_of": [OBS] * 6,
        "known_at": [OBS, OBS, OBS, END, OBS, OBS],
        "score": [80., 60., None, 99., 25., 10.],
        "missed": [2, 3, 0, 2, 0, None],
        "split": ["oot", "oot", "oot", "oot", "oot", "train"],
        "bad": [1, 0, 1, 1, 1, 0],
        "mature_at": [END] * 6, "label_seen": [END, END, END, END, EVAL, END],
    })
    request = {
        "account_col": "account", "observation_at_col": "as_of", "known_at_col": "known_at",
        "availability_basis": "feature snapshot available to servicing",
        "score_col": "score", "score_source": "registry snapshot 3", "score_direction": "higher_is_riskier",
        "threshold": 80.0, "rules": [{"rule_id": "missed-payments", "condition":
            {"op": "compare", "field": "missed", "operator": ">=", "value": 2, "missing": "no_match"}}],
        "evaluation": {"label_col": "bad", "bad_value": 1, "label_source": "observed ledger",
                       "mature_at_col": "mature_at", "label_known_at_col": "label_seen",
                       "split_col": "split", "evaluation_value": "oot", "as_of": END},
    }
    return frame, request


def test_same_threshold_and_rule_hits_and_unknown_rows_are_traceable():
    frame, request = example()
    before = frame.copy(deep=True)
    result = assess_early_warnings(frame, request)
    assert [r["status"] for r in result["rows"]] == ["alert", "alert", "unknown", "unknown", "clear", "unknown"]
    assert result["rows"][0]["reasons"] == ["score_threshold", "missed-payments"]
    assert result["rows"][3]["reasons"] == []
    assert result["counts"] == {"alert": 2, "clear": 1, "unknown": 3}
    assert result["evaluation"] == {
        "selected": 5, "mature_labeled": 4, "unknown_prediction": 2,
        "true_positive": 1, "false_positive": 1, "true_negative": 0, "false_negative": 0,
        "precision": 0.5, "recall_among_decided": 1.0, "decision_coverage": 0.5,
    }
    pd.testing.assert_frame_equal(frame, before)


def test_lower_scores_warn_when_higher_is_better_and_outputs_need_no_labels():
    frame, request = example()
    del request["evaluation"]
    request.update(score_direction="higher_is_better", threshold=25.0)
    result = assess_early_warnings(frame.drop(columns=["bad", "mature_at", "label_seen", "split"]), request)
    assert result["rows"][4]["reasons"] == ["score_threshold"]
    assert result["rows"][5]["status"] == "alert"
    assert result["rows"][5]["unknown_signals"] == ["missed-payments"]
    assert result["evaluation"] is None


@pytest.mark.parametrize("change", ["duplicate", "future_label_rule", "timestamp", "label_before_maturity", "nonbinary", "same_id"])
def test_invalid_declarations_and_ambiguous_snapshots_fail(change):
    frame, request = example()
    if change == "duplicate":
        frame.loc[1, "account"] = "A"
    elif change == "future_label_rule":
        request["rules"][0]["condition"]["field"] = "bad"
    elif change == "timestamp":
        frame.loc[0, "as_of"] = "2025-01-01"
    elif change == "label_before_maturity":
        frame.loc[0, "label_seen"] = OBS
    elif change == "nonbinary":
        frame.loc[0, "bad"] = 2
    else:
        request["rules"].append(copy.deepcopy(request["rules"][0]))
    with pytest.raises(ValueError):
        assess_early_warnings(frame, request)


def test_composite_rules_propagate_unknown_only_if_it_changes_the_decision():
    frame, request = example()
    frame["balance_flag"] = 1
    is_high = {"op": "compare", "field": "balance_flag", "operator": "==", "value": 1}
    late = request["rules"][0]["condition"]
    request["rules"] = [
        {"rule_id": "either", "condition": {"op": "or", "args": [late, is_high]}},
        {"rule_id": "both", "condition": {"op": "n_of_k", "args": [late, is_high], "n": 2}},
        {"rule_id": "not_missed", "condition": {"op": "not", "arg": late}},
    ]
    result = assess_early_warnings(frame, request)
    assert result["rows"][5]["reasons"] == ["either"]
    assert result["rows"][5]["unknown_signals"] == ["both", "not_missed"]


def test_future_snapshot_cannot_trigger_even_a_missing_value_rule():
    frame, request = example()
    frame["known_at"] = END
    frame["missed"] = None
    request["rules"] = [{"rule_id": "missing_observation", "condition": {"op": "is_null", "field": "missed"}}]
    result = assess_early_warnings(frame, request)
    assert result["counts"] == {"alert": 0, "clear": 0, "unknown": 6}
    assert result["evaluation"]["precision"] is None
    assert result["evaluation"]["decision_coverage"] == 0
