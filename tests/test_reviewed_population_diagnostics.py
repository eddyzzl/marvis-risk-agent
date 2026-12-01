"""Two-population PSI and pairwise correlation: hand-checked values and refusals."""
import math

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from marvis.feature.diagnostic_contracts import parse_feature_diagnostic_request
from marvis.feature.errors import FeatureError
from marvis.feature.population_diagnostics import measure_correlation, measure_psi

MEMBERS = {"base": {"membership_sha256": "b"}, "compare": {"membership_sha256": "c"},
           "members": {"membership_sha256": "m"}}


def psi_request(**patch):
    body = {"operation": "compute_psi", "dataset_id": "d", "content_hash": "a" * 64, "workspace_revision": 0,
            "feature": "x", "base": {"column": "month", "values": ["2024-01"]},
            "compare": {"column": "month", "values": ["2024-02"]}, "bins": 2, "min_population_rows": 1}
    body.update(patch)
    return parse_feature_diagnostic_request(body)


def psi_frame():
    return pd.DataFrame({"x": [1., 2., 3., 4., 1., 1., 2., None, -999.],
                         "month": ["2024-01"] * 4 + ["2024-02"] * 4 + [None]})


def test_psi_matches_hand_computed_terms_with_missing_bin():
    result = measure_psi(psi_frame(), psi_request(), MEMBERS)
    # Base 1,2,3,4 -> edges (-inf, 2.5, +inf). Base shares 0.5/0.5/0 (missing);
    # compare 1,1,2,NaN -> 0.75/0/0.25. Zero shares become 1e-6, then renormalise.
    expected = np.array([0.5, 0.5, 1e-6])
    expected /= expected.sum()
    actual = np.array([0.75, 1e-6, 0.25])
    actual /= actual.sum()
    hand = float(np.sum((actual - expected) * np.log(actual / expected)))
    assert result["edges"] == ["-inf", 2.5, "+inf"]
    assert result["psi"] == pytest.approx(hand, rel=1e-12)
    assert [row["base_count"] for row in result["bins"]] == [2, 2, 0]
    assert [row["compare_count"] for row in result["bins"]] == [3, 0, 1]
    assert sum(row["psi_contribution"] for row in result["bins"]) == pytest.approx(hand, rel=1e-12)
    assert result["status"] == "available" and result["overlap_rows"] == 0
    assert result["compare"]["missing_rows"] == 1 and result["stability_claim"] == "not_established_by_psi_alone"


def test_sentinels_count_as_missing_and_are_reported():
    frame = psi_frame()
    frame.loc[8, "month"] = "2024-02"
    result = measure_psi(frame, psi_request(sentinel_values=[-999]), MEMBERS)
    assert result["compare"]["sentinel_rows"] == 1 and result["compare"]["missing_rows"] == 2


def test_identical_members_are_refused_not_reported_as_stable():
    frame = psi_frame()
    frame["copy"] = frame["month"]
    request = psi_request(compare={"column": "copy", "values": ["2024-01"]})
    with pytest.raises(FeatureError, match="完全相同"):
        measure_psi(frame, request, MEMBERS)


@pytest.mark.parametrize("patch,reason", [
    ({"min_population_rows": 5}, "insufficient_rows"),
])
def test_insufficient_rows_are_limited_without_a_psi(patch, reason):
    result = measure_psi(psi_frame(), psi_request(**patch), MEMBERS)
    assert result["status"] == "limited" and result["unavailable_reason"] == reason and result["psi"] is None
    assert all(row["psi_contribution"] is None for row in result["bins"])


def test_constant_base_is_not_binnable():
    frame = psi_frame()
    frame.loc[:3, "x"] = 7.0
    result = measure_psi(frame, psi_request(), MEMBERS)
    assert result["unavailable_reason"] == "base_not_binnable" and result["psi"] is None


@pytest.mark.parametrize("problem", ["unknown_value", "text_feature", "infinite", "missing_column"])
def test_invalid_psi_inputs_are_rejected(problem):
    frame, request = psi_frame(), psi_request()
    if problem == "unknown_value":
        request = psi_request(compare={"column": "month", "values": ["2024-03"]})
    elif problem == "text_feature":
        frame["x"] = frame["x"].astype(str)
    elif problem == "infinite":
        frame.loc[0, "x"] = np.inf
    else:
        request = psi_request(base={"column": "absent", "values": ["1"]})
    with pytest.raises(FeatureError):
        measure_psi(frame, request, MEMBERS)


@pytest.mark.parametrize("patch", [
    {"compare": {"column": "month", "values": ["2024-01"]}},
    {"base": {"column": "x", "values": ["1"]}},
    {"bins": 1}, {"min_population_rows": 0}, {"bins": True},
    {"base": {"column": "month", "values": ["a", "a"]}},
    {"base": {"column": "month", "values": [" a"]}},
    {"sentinel_values": [1, 1]}, {"execute_now": True},
])
def test_psi_contract_never_fills_defaults_or_accepts_contradictions(patch):
    with pytest.raises(ValidationError):
        psi_request(**patch)


def corr_request(**patch):
    body = {"operation": "correlation_analysis", "dataset_id": "d", "content_hash": "a" * 64,
            "workspace_revision": 0, "features": ["x", "y", "z"], "method": "pearson", "threshold": 0.8,
            "min_pair_rows": 3, "all_rows_acknowledgement": "all_rows_of_this_dataset"}
    body.update(patch)
    return parse_feature_diagnostic_request(body)


def corr_frame():
    x = np.arange(1., 41.)
    return pd.DataFrame({"x": x, "y": x ** 3, "z": [5.] * 40, "w": [1., 2.] + [None] * 38,
                         "seg": ["a"] * 20 + ["b"] * 20})


def test_pearson_and_spearman_differ_on_monotone_nonlinear_pairs():
    pearson = measure_correlation(corr_frame(), corr_request(), MEMBERS)
    spearman = measure_correlation(corr_frame(), corr_request(method="spearman"), MEMBERS)
    p_xy = next(row for row in pearson["pairs"] if (row["left"], row["right"]) == ("x", "y"))
    s_xy = next(row for row in spearman["pairs"] if (row["left"], row["right"]) == ("x", "y"))
    x = np.arange(1., 41.)
    assert p_xy["correlation"] == pytest.approx(float(np.corrcoef(x, x ** 3)[0, 1]), rel=1e-12)
    assert p_xy["correlation"] < 1 and s_xy["correlation"] == pytest.approx(1.0)
    assert p_xy["paired_rows"] == 40 and s_xy["exceeds_threshold"] is True
    # VIF stays a linear estimate whatever correlation method was chosen.
    assert pearson["vif"] == spearman["vif"]


def test_undefined_correlation_is_null_not_zero():
    result = measure_correlation(corr_frame(), corr_request(features=["x", "z", "w"]), MEMBERS)
    by_pair = {(row["left"], row["right"]): row for row in result["pairs"]}
    assert by_pair[("x", "z")]["correlation"] is None
    assert by_pair[("x", "z")]["unavailable_reason"] == "constant_on_paired_rows"
    assert by_pair[("x", "w")]["unavailable_reason"] == "insufficient_pairs" and by_pair[("x", "w")]["paired_rows"] == 2
    assert result["matrix"][0][1] is None and result["matrix"][1][1] is None
    assert result["undefined_correlation_policy"] == "null_not_zero"
    statuses = {row["feature"]: row["unavailable_reason"] for row in result["vif"]}
    assert statuses["z"] == "excluded_constant"
    # x and w have only two complete rows: VIF is unavailable, not 0.0 or 1.0.
    assert statuses["x"] == statuses["w"] == "insufficient_complete_rows"
    assert all(row["vif"] is None for row in result["vif"])


def test_population_restricts_members():
    request = corr_request(all_rows_acknowledgement=None, population={"column": "seg", "values": ["a"]},
                           features=["x", "y"])
    result = measure_correlation(corr_frame(), request, MEMBERS)
    assert result["members"]["rows"] == 20 and result["pairs"][0]["paired_rows"] == 20


@pytest.mark.parametrize("patch", [
    {"features": ["x"]}, {"features": ["x", "x"]}, {"threshold": 1}, {"threshold": 0}, {"min_pair_rows": 2},
    {"method": "kendall"}, {"all_rows_acknowledgement": None},
    {"population": {"column": "seg", "values": ["a"]}},
    {"all_rows_acknowledgement": None, "population": {"column": "x", "values": ["1"]}},
])
def test_correlation_contract_requires_explicit_members_and_parameters(patch):
    with pytest.raises(ValidationError):
        corr_request(**patch)


def test_text_feature_is_never_coerced():
    frame = corr_frame()
    frame["y"] = frame["y"].astype(str)
    with pytest.raises(FeatureError):
        measure_correlation(frame, corr_request(), MEMBERS)


def test_vif_available_with_enough_complete_rows():
    frame = corr_frame()
    rng = np.random.default_rng(3)
    frame["n"] = rng.normal(size=40)
    result = measure_correlation(frame, corr_request(features=["x", "n"]), MEMBERS)
    assert all(row["status"] == "available" and math.isfinite(row["vif"]) and row["vif"] >= 1 for row in result["vif"])
