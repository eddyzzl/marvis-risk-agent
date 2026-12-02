"""Frequency-weighted binning is checked against independent count arithmetic."""

from dataclasses import asdict, replace
import json

import numpy as np
import pandas as pd
import pytest

from marvis.data.backend import DataBackend
from marvis.feature.binning import (
    chimerge_edges, equal_frequency_edges, monotonic_direction, monotonic_edges,
)
from marvis.feature.errors import FeatureError
from marvis.feature.iv import compute_woe_iv
from marvis.feature.metrics import feature_metrics, selected_feature_metrics
from marvis.packs.modeling.contracts import TrainConfig
from marvis.packs.modeling.recipes.scorecard import _fit_woe_maps
from marvis.packs.modeling.reject_inference import reject_inference


def _sample():
    values = np.repeat(np.arange(8, dtype=float), 4)
    target = np.array([
        0, 0, 0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1, 0,
        1, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 1, 1, 1, 1, 0,
    ])
    return values, target


def _binning(values, target, **kwargs):
    edges = chimerge_edges(values, target, max_bins=4, init_bins=16, min_bin_pct=0.05, **kwargs)
    direction = monotonic_direction(values, target, edges, **kwargs)
    edges = monotonic_edges(values, target, edges, direction=direction, **kwargs)
    return compute_woe_iv(values, target, edges, feature="x", **kwargs), direction


def test_unweighted_pipeline_keeps_frozen_pre_weight_results():
    result, direction = _binning(*_sample())
    assert result.edges == (-np.inf, 3.5, np.inf)
    assert direction == "increasing"
    assert [row.woe for row in result.bins] == [0.7159618583261166, -0.785262469467751]
    assert result.total_iv == 0.53728
    assert [row.count for row in result.bins] == [16, 16]


def test_weighted_woe_matches_hand_calculation_and_fractional_masses():
    values = np.array([0, 0, 1, 1], dtype=float)
    target = np.array([0, 1, 0, 1])
    result = compute_woe_iv(
        values, target, np.array([-np.inf, .5, np.inf]), feature="x", smoothing=0,
        sample_weight=np.array([80, 20, 60, 80], dtype=float),
    )
    expected = [np.log((80 / 140) / (20 / 100)), np.log((60 / 140) / (80 / 100))]
    assert [row.woe for row in result.bins] == pytest.approx(expected)
    assert [row.count for row in result.bins] == [100, 140]
    assert result.total_iv == round(sum((g / 140 - b / 100) * w for g, b, w in zip([80, 60], [20, 80], expected)), 6)
    fractional = compute_woe_iv(
        values, target, np.array([-np.inf, .5, np.inf]), feature="x",
        sample_weight=np.array([.8, .2, .6, .4]),
    )
    assert fractional.bins[0].bad_count == .2
    assert fractional.bins[0].woe == pytest.approx(np.log(((.8 + .5) / (1.4 + 1)) / ((.2 + .5) / (.6 + 1))))


def test_all_one_weights_preserve_every_unweighted_result():
    values, target = _sample()
    baseline, baseline_direction = _binning(values, target)
    weighted, direction = _binning(values, target, sample_weight=np.ones(values.size))
    assert direction == baseline_direction
    assert json.dumps(asdict(weighted), sort_keys=True) == json.dumps(asdict(baseline), sort_keys=True)


@pytest.mark.parametrize("weights", [np.full(32, 3), np.tile([1, 4, 2, 3], 8)])
def test_weighted_edges_and_woe_equal_literal_integer_row_replication(weights):
    values, target = _sample()
    expected, expected_direction = _binning(np.repeat(values, weights), np.repeat(target, weights))
    actual, direction = _binning(values, target, sample_weight=weights)
    np.testing.assert_array_equal(actual.edges, expected.edges)
    assert direction == expected_direction
    assert actual.total_iv == expected.total_iv
    assert [row.woe for row in actual.bins] == [row.woe for row in expected.bins]
    assert [row.count for row in actual.bins] == [row.count for row in expected.bins]
    np.testing.assert_array_equal(
        equal_frequency_edges(values, 7, sample_weight=weights),
        equal_frequency_edges(np.repeat(values, weights), 7),
    )


def test_minimum_bin_share_and_monotonic_direction_use_weight_mass():
    values = np.array([0, 0, 1, 1], dtype=float)
    target = np.array([0, 1, 0, 1])
    edges = np.array([-np.inf, .5, np.inf])
    assert monotonic_direction(values, target, edges, sample_weight=np.array([1, 9, 9, 1])) == "decreasing"
    assert chimerge_edges(
        values, target, max_bins=2, min_bin_pct=.05, sample_weight=np.array([100, 100, 1, 1]),
    ).tolist() == [-np.inf, np.inf]
    assert chimerge_edges(values, target, max_bins=2, min_bin_pct=.05).tolist() == edges.tolist()


def test_small_fractional_weights_do_not_collapse_the_prebins():
    values = np.arange(8, dtype=float)
    target = np.array([0, 0, 1, 0, 1, 0, 1, 1])
    edges = chimerge_edges(values, target, max_bins=2, min_pvalue=0, sample_weight=np.full(8, .01))
    assert len(edges) == 3


def test_zero_weight_and_missing_rows_do_not_change_effective_population():
    values = np.array([0, 0, 1, 1, np.nan, 999], dtype=float)
    target = np.array([0, 1, 0, 1, 1, 0])
    weights = np.array([1, 2, 3, 4, 0, 0])
    actual, direction = _binning(values, target, sample_weight=weights)
    expected, expected_direction = _binning(np.repeat(values[:4], weights[:4]), np.repeat(target[:4], weights[:4]))
    assert actual.na_bin is None
    assert actual == expected
    assert direction == expected_direction
    # Positive-weight missing values must still contribute their own WOE bin.
    missing = compute_woe_iv(values, target, [-np.inf, .5, np.inf], feature="x", sample_weight=np.array([1, 2, 3, 4, .5, 0]))
    assert missing.na_bin.count == .5


_ENTRY_POINTS = [
    lambda x, y, w: chimerge_edges(x, y, max_bins=2, sample_weight=w),
    lambda x, y, w: monotonic_direction(x, y, [-np.inf, .5, np.inf], sample_weight=w),
    lambda x, y, w: monotonic_edges(x, y, [-np.inf, .5, np.inf], sample_weight=w),
    lambda x, y, w: compute_woe_iv(x, y, [-np.inf, .5, np.inf], feature="x", sample_weight=w),
    lambda x, y, w: feature_metrics(x, y, feature="x", sample_weight=w),
]


@pytest.mark.parametrize("entry", _ENTRY_POINTS)
@pytest.mark.parametrize("weights", [[1, -1, 1, 1], [1, np.nan, 1, 1], [1, np.inf, 1, 1], [0, 0, 0, 0], [1, 2]])
def test_invalid_weights_fail_before_statistics_or_fallback(entry, weights):
    with pytest.raises(FeatureError, match="sample_weight"):
        entry(np.array([0, 0, 1, 1]), np.array([0, 1, 0, 1]), np.array(weights))


def _config(weight_col=None):
    return TrainConfig(
        dataset_id="sample", features=("x",), target_col="y", split_col="split",
        split_values={"train": "train", "test": "test"},
        params={"sample_weight_col": weight_col} if weight_col else {}, seed=7, early_stopping_rounds=None,
    )


def test_scorecard_fit_propagates_weights_through_every_binning_stage():
    values, target = _sample()
    weights = np.tile([1, 4, 2, 3], 8)
    frame = pd.DataFrame({"x": values, "y": target, "weight": weights})
    kwargs = {"max_bins": 4, "enforce_monotonic": True, "direction": "auto"}
    actual = _fit_woe_maps(frame, _config("weight"), **kwargs)
    expected = _fit_woe_maps(frame.loc[frame.index.repeat(weights)].reset_index(drop=True), _config(), **kwargs)
    assert actual == expected


def test_feature_iv_entry_points_use_weights():
    values = np.array([0, 0, 1, 1], dtype=float)
    target = np.array([0, 1, 0, 1])
    weights = np.array([80, 20, 60, 80])
    reference = compute_woe_iv(np.repeat(values, weights), np.repeat(target, weights), [-np.inf, .5, np.inf], feature="x")
    assert feature_metrics(values, target, feature="x", sample_weight=weights).iv == reference.total_iv
    assert selected_feature_metrics(values, target, feature="x", selected={"iv"}, sample_weight=weights)["iv"] == reference.total_iv


def test_fuzzy_reject_rows_preserve_their_good_bad_weight_split():
    # Four accepted rows fix both observed classes; rejected rows all belong to
    # the low-risk bin and carry .1 bad / .9 good, not one bad + one good.
    frame = pd.DataFrame({
        "x": [0, 0, 1, 1] + [0] * 100,
        "y": [0, 0, 0, 1] + [None] * 100,
        "approved": [1] * 4 + [0] * 100,
    })
    inferred = reject_inference(frame, target_col="y", decision_col="approved", method="fuzzy_augmentation", reject_bad_rate=.1)
    fit_frame = inferred.frame.rename(columns={inferred.target_col: "fit_y"})
    values = fit_frame["x"].to_numpy()
    target = fit_frame["fit_y"].to_numpy()
    weights = fit_frame[inferred.sample_weight_col].to_numpy()
    weighted = compute_woe_iv(values, target, [-np.inf, .5, np.inf], feature="x", sample_weight=weights)
    unweighted = compute_woe_iv(values, target, [-np.inf, .5, np.inf], feature="x")
    expected_a = np.log(((92 + .5) / (93 + 1)) / ((10 + .5) / (11 + 1)))
    assert weighted.bins[0].woe == pytest.approx(expected_a)
    assert abs(weighted.bins[0].woe) > abs(unweighted.bins[0].woe)


@pytest.mark.parametrize("space", ["raw", "woe"])
def test_feature_selection_iv_uses_fit_weights_and_ignores_holdout_weights(tmp_path, space):
    from marvis.packs.modeling.select import select_features

    values, target = _sample()
    weights = np.tile([1, 4, 2, 3], 8)
    train = pd.DataFrame({"x": values, "y": target, "weight": weights, "split": "train"})
    holdout = train.assign(y=1 - train.y, weight=np.nan, split="test")
    path = tmp_path / "selection.parquet"
    pd.concat([train, holdout], ignore_index=True).to_parquet(path, index=False)
    kwargs = {"features": ["x"], "target_col": "y", "split_col": "split", "space": space, "iv_min": 0, "sign_check": False}
    actual = select_features(DataBackend(tmp_path), path, sample_weight_col="weight", **kwargs)
    repeated_path = tmp_path / "repeated.parquet"
    train.loc[train.index.repeat(weights)].to_parquet(repeated_path, index=False)
    expected = select_features(DataBackend(tmp_path), repeated_path, **kwargs)
    assert actual.selected == expected.selected
    assert actual.scores["x"]["iv"] == expected.scores["x"]["iv"]
    assert actual.scores["x"]["iv_weighting_version"] == "marvis.woe.frequency_weighted.v1"


def test_screen_iv_reads_the_existing_sample_weight_column(tmp_path):
    from marvis.feature.screen import screen_features

    frame = pd.DataFrame({"x": [0, 0, 1, 1], "y": [0, 1, 0, 1], "weight": [80, 20, 60, 80]})
    path = tmp_path / "screen.parquet"
    frame.to_parquet(path, index=False)
    actual = screen_features(DataBackend(tmp_path), path, allow_full_fit=True, features=["x"], target_col="y", sample_weight_col="weight", leakage_ks=1)
    reference = feature_metrics(np.repeat(frame.x, frame.weight), np.repeat(frame.y, frame.weight), feature="x")
    assert actual.scores["x"]["iv"] == reference.iv
    assert actual.scores["x"]["iv_weighting_version"] == "marvis.woe.frequency_weighted.v1"


def test_scorecard_tuning_uses_the_same_weighted_encoding_as_final_training(monkeypatch):
    from sklearn.linear_model import LogisticRegression

    from marvis.packs.modeling import tune
    from marvis.packs.modeling.recipes.scorecard import _encode_with_woe

    values, target = _sample()
    weights = np.tile([1, 4, 2, 3], 8)
    train = pd.DataFrame({"x": values, "y": target, "weight": weights})
    captured = []
    original_fit = LogisticRegression.fit

    def capture_fit(self, matrix, labels, **kwargs):
        captured.append(matrix.copy())
        return original_fit(self, matrix, labels, **kwargs)

    monkeypatch.setattr(LogisticRegression, "fit", capture_fit)
    monkeypatch.setattr(tune, "_score_trial", lambda **kwargs: kwargs)
    result = tune._run_scorecard_trial(
        {"scorecard_max_bins": 4, "C": .8}, "coarse", fixed_params={}, seed=7,
        train=train, test=train, oot=None, feats=["x"], ytr=target, yte=target,
        wtr=weights, overfit_penalty=1, oot_has_labels=False, target_col="y",
        enforce_monotonic=True, monotonic_direction_hint="auto",
    )
    maps, _, _ = _fit_woe_maps(train, _config("weight"), max_bins=4, enforce_monotonic=True, direction="auto")
    pd.testing.assert_frame_equal(captured[0], _encode_with_woe(train, _config("weight"), maps))
    assert result["params"]["woe_weighting"]["version"] == "marvis.woe.frequency_weighted.v1"


@pytest.mark.parametrize("mode", ["frequency", "sampling"])
def test_fractional_scorecard_masses_and_weighting_convention_reach_workbook(tmp_path, mode):
    from openpyxl import load_workbook

    from marvis.output.model_report import ModelReportPayload, render_model_report
    from marvis.packs.modeling.recipes.scorecard import train_scorecard
    from marvis.packs.modeling.report_tools import _scorecard_weighting_report_meta

    values, target = _sample()
    weights = np.tile([.2, .7, .4, 1.3], 8)
    train = pd.DataFrame({"x": values, "y": target, "weight": weights, "split": "train"})
    path = tmp_path / "weighted.parquet"
    pd.concat([train, train.assign(split="test")], ignore_index=True).to_parquet(path, index=False)
    config = _config("weight")
    if mode == "sampling":
        config = replace(config, params={**config.params, "woe_weight_mode": mode})
    mass = weights if mode == "frequency" else weights / weights.mean()
    version = f"marvis.woe.{mode}_weighted.v1"
    result = train_scorecard(DataBackend(tmp_path), path, config, out_dir=tmp_path / "model")
    metadata = result.artifact.params["woe_weighting"]
    assert metadata["version"] == version
    assert metadata["sample_weight_col"] == "weight"
    rows = [row for row in result.artifact.scorecard_table if row["feature"] == "x"]
    assert sum(row["count"] for row in rows) == pytest.approx(mass.sum())
    assert sum(row["bad_count"] for row in rows) == pytest.approx(mass[target == 1].sum())
    report = render_model_report(ModelReportPayload(
        project_meta=_scorecard_weighting_report_meta(result.artifact), dataset_split=[], stability=[],
        sample_analysis=[], vintage=None, feature_importance=[], scorecard_table=list(result.artifact.scorecard_table),
    ), tmp_path / "report.xlsx")
    workbook = load_workbook(report, read_only=True, data_only=True)
    cells = [cell for row in workbook["汇总"].values for cell in row]
    assert version in cells
    assert ("样本权重之和" if mode == "frequency" else "归一化抽样权重之和") in cells
    if mode == "frequency":
        assert "分箱与 WOE 按样本权重计算" in cells
    worksheet_rows = list(workbook["评分卡"].values)
    header = worksheet_rows[0]
    count_column = header.index("count")
    assert sum(row[count_column] for row in worksheet_rows[1:] if row[count_column] is not None) == pytest.approx(mass.sum())
    workbook.close()
    old_artifact = replace(result.artifact, params={"sample_weight_col": "weight"})
    assert _scorecard_weighting_report_meta(old_artifact) == {}


def test_weighting_metadata_is_not_a_learner_hyperparameter():
    from marvis.packs.modeling.recipes.common import model_params

    assert model_params({"C": .8, "woe_weighting": {"version": "marvis.woe.frequency_weighted.v1"}}) == {"C": .8}


def test_modeling_templates_bind_the_existing_weight_column_for_iv_selection():
    from marvis.orchestrator.templates.modeling import MODELING, MODELING_WITH_JOIN

    for template in (MODELING, MODELING_WITH_JOIN):
        selection = next(step for step in template.steps if step.title == "精选特征")
        assert selection.inputs_template["sample_weight_col"] == "$ref:选择建模规格.output.sample_weight_col"


def test_fold_screen_and_refinement_both_keep_the_declared_weight_column(tmp_path):
    from tests.test_fold_selection import _fold, _frame, _session

    frame = _frame()
    frame["weight"] = np.tile([1, 4, 2, 3], len(frame) // 4)
    with _session(tmp_path, frame, sample_weight_col="weight") as session:
        result = _fold(session)
    assert result.evidence["screen_parameters"]["sample_weight_col"] == "weight"
    assert result.evidence["selection_parameters"]["sample_weight_col"] == "weight"


@pytest.mark.parametrize("scale", [0.001, 13.7, 1e120])
def test_sampling_scorecard_is_invariant_to_weight_units(tmp_path, scale):
    import joblib

    from marvis.packs.modeling.recipes.scorecard import _encode_with_woe, train_scorecard

    values, target = _sample()
    values[-1] = np.nan
    train = pd.DataFrame({"x": values, "y": target, "weight": np.tile([1, 7, 2, 3], 8), "split": "train"})
    config = replace(_config("weight"), params={"sample_weight_col": "weight", "woe_weight_mode": "sampling"})
    artifacts, predictions = [], []
    for i, multiplier in enumerate([1, scale]):
        path = tmp_path / f"input{i}.parquet"
        fit = train.assign(weight=train.weight * multiplier)
        # A holdout with unrelated masses must never set the scale of fit.
        pd.concat([fit, train.assign(split="test", weight=train.weight[::-1].to_numpy())]).to_parquet(path)
        output = tmp_path / f"output{i}"
        result = train_scorecard(DataBackend(tmp_path), path, config, out_dir=output)
        artifact = result.artifact
        artifacts.append(artifact)
        model = joblib.load(output / artifact.model_path)
        encoded = _encode_with_woe(train, config, model["woe_maps"])
        predictions.append(model["model"].predict_proba(encoded))
    a, b = artifacts
    assert a.scorecard_table == b.scorecard_table
    assert a.woe_maps == b.woe_maps
    rows = [r for r in a.scorecard_table if r["feature"] == "x"]
    assert len(rows) >= 3 and any(r["bin_label"] == "missing" for r in rows)
    assert sum(r["count"] for r in rows) == pytest.approx(len(train))
    assert sum(r["bad_count"] for r in rows) == pytest.approx(
        len(train) * train.loc[train.y == 1, "weight"].sum() / train.weight.sum()
    )
    np.testing.assert_allclose(predictions[0], predictions[1], rtol=1e-13)
    assert a.params["woe_weighting"]["count_unit"] == "normalized_sample_weight_sum"
    assert a.params["woe_weighting"]["version"] == "marvis.woe.sampling_weighted.v1"


@pytest.mark.parametrize("mode, weights", [("sampling", None), ("unknown", [1, 2]), ("sampling", [0, 0]),
                                           ("sampling", [np.inf, 1]), ("sampling", [-1, 1])])
def test_sampling_weight_contract_rejects_invalid_requests(mode, weights):
    from marvis.feature.weights import woe_fit_weights

    with pytest.raises(FeatureError):
        woe_fit_weights(weights, (2,), mode)


def test_sampling_mass_is_defined_for_large_finite_weights_and_ignores_zero_rows():
    from marvis.feature.weights import woe_fit_weights

    np.testing.assert_allclose(woe_fit_weights([1e308, 0, 1e308, 5e307], (4,), "sampling"),
                               [1.2, 0, 1.2, .6])


@pytest.mark.parametrize("space", ["raw", "woe"])
def test_sampling_feature_selection_respects_weight_units(tmp_path, space):
    from marvis.feature.screen import screen_features
    from marvis.packs.modeling.select import select_features

    values, target = _sample()
    frame = pd.DataFrame({"x": values, "y": target, "weight": np.tile([1, 7, 2, 3], 8)})
    scores = []
    for scale in (1, .03):
        path = tmp_path / "rows.parquet"
        frame.assign(weight=frame.weight * scale).to_parquet(path)
        common = dict(features=["x"], target_col="y", sample_weight_col="weight",
                      allow_full_fit=True, woe_weight_mode="sampling")
        selected = select_features(DataBackend(tmp_path), path, **common, space=space, iv_min=0)
        screened = screen_features(DataBackend(tmp_path), path, **common, leakage_ks=1)
        scores.append((selected.scores["x"], screened.scores["x"]))
    for first, scaled in zip(*scores, strict=True):
        assert first["iv_weighting_version"] == "marvis.woe.sampling_weighted.v1"
        assert first["iv"] == pytest.approx(scaled["iv"])
