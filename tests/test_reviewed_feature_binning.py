"""Frozen-boundary statistics, independent expected counts and invalid evidence."""
import math

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from marvis.feature.binning_diagnostic import inspect_inputs, measure_binning
from marvis.feature.diagnostic_contracts import FeatureDiagnosticRequest
from marvis.feature.errors import FeatureError
from marvis.packs.feature.tools import _edges_for


def definition(method="manual", monotonic="none"):
    binning = {"method": method, "monotonic": monotonic}
    if method == "manual":
        binning["breakpoints"] = [2.5]
    else:
        binning["max_bins"] = 3
    if method in {"equal_frequency", "quantile", "chimerge"}:
        binning["min_bin_pct"] = 0.0
    if method == "tree":
        binning["seed"] = 7
    return {"operation": "bin_feature", "dataset_id": "source", "content_hash": "a" * 64,
        "workspace_revision": 2, "feature": "x",
        "fit": {"scope": "training", "split_col": "split", "train_values": ["train"], "holdout_values": ["test"]},
        "labels": {"target_col": "bad", "encoding": "1=bad,0=good", "origin": "observed",
                   "source_declaration": "synthetic", "missing_policy": "exclude_from_label_statistics"},
        "binning": binning, "sentinel_values": [-999]}


def sample():
    return pd.DataFrame({"x": [0., 1., 2., 3., 4., 5., None, -999., -100., 100., None],
                         "bad": [0, 0, 1, 0, 1, 1, 0, 1, 0, 1, None],
                         "split": ["train"] * 8 + ["test"] * 3})


def measure(frame, request):
    return measure_binning(frame, FeatureDiagnosticRequest.model_validate(request),
        {"fit": {"membership_sha256": "fit-members"}, "evaluations": {"test": {"membership_sha256": "test-members"}}},
        edge_builder=_edges_for)


def test_manual_statistics_match_independent_expected_counts_and_iv():
    frame = sample()
    before = frame.copy(deep=True)
    result = measure(frame, definition())
    pd.testing.assert_frame_equal(frame, before)
    assert result["edges"] == ["-inf", 2.5, "+inf"]
    fit = result["fit"]
    assert [(row["count"], row["bad_count"], row["good_count"]) for row in fit["bins"]] == [(3, 1, 2), (3, 2, 1), (2, 1, 1)]
    assert fit["total_iv"] == round(2 / 5.5 * math.log(5 / 3), 6)
    assert fit["sentinel_rows"] == 1 and fit["feature_missing_rows"] == 2
    evaluation = result["evaluations"][0]
    assert evaluation["source_rows"] == 3 and evaluation["label_rows"] == 2 and evaluation["missing_label_rows"] == 1
    assert [row["count"] for row in evaluation["bins"]] == [1, 1]
    assert evaluation["independent_performance_claim"] == "not_established"


@pytest.mark.parametrize("method", ["equal_frequency", "quantile", "equal_width", "manual", "chimerge", "tree"])
@pytest.mark.parametrize("direction", ["none", "auto", "increasing", "decreasing"])
def test_evaluation_values_and_labels_cannot_change_fitted_edges(method, direction):
    frame = sample()
    request = definition(method, direction)
    first = measure(frame, request)
    mutated = frame.copy()
    mutated.loc[mutated.split == "test", "x"] = [-1e12, 1e12, 1e11]
    mutated.loc[mutated.split == "test", "bad"] = [1, 0, 1]
    changed = measure(mutated, request)
    assert first["edges"] == changed["edges"]
    assert first["edges_before_monotonic"] == changed["edges_before_monotonic"]
    assert first["fit"] == changed["fit"]
    if direction in {"increasing", "decreasing"}:
        rates = [row["bad_rate"] for row in first["fit"]["bins"] if not row["missing"] and row["count"]]
        assert all(a <= b if direction == "increasing" else a >= b for a, b in zip(rates, rates[1:]))


@pytest.mark.parametrize("values,labels,reason", [
    ([10., 10., 10.], [0, 1, 0], "no_observed_feature_variation"),
    ([1., 3., 5.], [0, 0, 0], "single_label_class"),
    ([None, None, None], [0, 1, 0], "no_observed_feature_variation"),
    ([1., 3., 5.], [None, None, None], "no_observed_labels"),
])
def test_limited_evaluation_does_not_report_false_zero_iv(values, labels, reason):
    frame = sample()
    frame.loc[frame.split == "test", "x"] = np.asarray(values, dtype=float)
    frame.loc[frame.split == "test", "bad"] = np.asarray(labels, dtype=float)
    result = measure(frame, definition())["evaluations"][0]
    assert result["status"] == "limited" and result["unavailable_reason"] == reason
    assert result["total_iv"] is None
    assert all(row["woe"] is None for row in result["bins"])
    assert all(row["bad_rate"] is None for row in result["bins"] if row["count"] == 0)


@pytest.mark.parametrize("problem", ["text", "inf", "labels", "single_fit_class", "missing_partition", "unknown_partition", "all_missing"])
def test_invalid_source_is_rejected(problem):
    frame = sample()
    if problem == "text":
        frame["x"] = frame.x.astype(str)
    elif problem == "inf":
        frame.loc[0, "x"] = np.inf
    elif problem == "labels":
        frame.loc[0, "bad"] = 2
    elif problem == "single_fit_class":
        frame.loc[frame.split == "train", "bad"] = 0
    elif problem == "missing_partition":
        frame.loc[0, "split"] = None
    elif problem == "unknown_partition":
        frame.loc[0, "split"] = "unknown"
    else:
        frame.loc[frame.split == "train", "x"] = None
    with pytest.raises(FeatureError):
        inspect_inputs(frame, FeatureDiagnosticRequest.model_validate(definition()))


@pytest.mark.parametrize("patch", [
    {"method": "manual", "breakpoints": [2, 1]}, {"method": "manual", "breakpoints": [1, 1]},
    {"method": "manual", "breakpoints": [float("inf")]}, {"method": "manual", "breakpoints": [2], "max_bins": 3},
    {"method": "equal_width", "max_bins": 3, "min_bin_pct": 0.05}, {"method": "tree", "max_bins": 3},
    {"method": "equal_frequency", "max_bins": 3}, {"method": "tree", "max_bins": True, "seed": 0},
])
def test_missing_or_contradictory_parameters_never_get_defaults(patch):
    request = definition()
    request["binning"] = {"monotonic": "none", **patch}
    with pytest.raises(ValidationError):
        FeatureDiagnosticRequest.model_validate(request)
