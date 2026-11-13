import pandas as pd
import pytest

import marvis.packs.strategy as strategy_pack
from marvis.data.errors import ScoreDirectionConflictError
from marvis.packs.strategy import (
    ProfitParams,
    TradeoffPoint,
    recommend_operating_point,
    tradeoff_view,
)


def _profit_params() -> ProfitParams:
    return ProfitParams(
        annual_rate=0.12,
        funding_rate=0.03,
        lgd=0.5,
        operating_cost_per_loan=10.0,
        term_months=6,
        default_timing_fraction=0.5,
        pd_horizon_months=6,
    )


def test_tradeoff_view_scans_cutoffs_and_calculates_platform_metrics():
    frame = pd.DataFrame({
        "score": [500, 620, 730, 760],
        "bad": [1, 0, 0, 1],
        "ead": [1000.0, 2000.0, 1000.0, 500.0],
        "pd": [0.20, 0.05, 0.02, 0.10],
    })

    points = tradeoff_view(
        frame,
        score_col="score",
        target_col="bad",
        cutoffs=[550, 650, 750],
        profit_params=_profit_params(),
        ead_col="ead",
        pd_col="pd",
    )

    # Six-month PD/term and default at month 3 give per-loan net profits:
    # score 620: 117 - 50 - 30 - 10 = 27;
    # score 730: 59.4 - 10 - 15 - 10 = 24.4;
    # score 760: 28.5 - 25 - 7.5 - 10 = -14.
    assert points == [
        TradeoffPoint(cutoff=550.0, approval_rate=0.75, bad_rate=pytest.approx(1 / 3), expected_profit=pytest.approx(37.4)),
        TradeoffPoint(cutoff=650.0, approval_rate=0.5, bad_rate=0.5, expected_profit=pytest.approx(10.4)),
        TradeoffPoint(cutoff=750.0, approval_rate=0.25, bad_rate=1.0, expected_profit=pytest.approx(-14.0)),
    ]


def test_tradeoff_view_defaults_profit_to_zero_and_sorts_cutoffs():
    frame = pd.DataFrame({"score": [500, 620, 730, 760], "bad": [1, 0, 0, 1]})

    points = tradeoff_view(frame, score_col="score", target_col="bad", cutoffs=[750, 550])

    assert [point.cutoff for point in points] == [550.0, 750.0]
    assert [point.expected_profit for point in points] == [0.0, 0.0]


def test_recommend_operating_point_respects_objective_and_bad_rate_constraint():
    points = [
        TradeoffPoint(cutoff=500.0, approval_rate=0.9, bad_rate=0.08, expected_profit=100.0),
        TradeoffPoint(cutoff=600.0, approval_rate=0.7, bad_rate=0.04, expected_profit=120.0),
        TradeoffPoint(cutoff=700.0, approval_rate=0.5, bad_rate=0.02, expected_profit=90.0),
    ]

    assert recommend_operating_point(points, objective="max_profit", max_bad_rate=0.05).cutoff == 600.0
    assert recommend_operating_point(points, objective="max_approval", max_bad_rate=0.05).cutoff == 600.0
    assert recommend_operating_point(points, objective="max_profit", max_bad_rate=0.01).cutoff == 700.0
    with pytest.raises(ValueError, match="objective"):
        recommend_operating_point(points, objective="unknown")


def test_strategy_package_exports_tradeoff_surface():
    assert strategy_pack.tradeoff_view is tradeoff_view
    assert strategy_pack.recommend_operating_point is recommend_operating_point


def _direction_conflict_frame(n: int = 60) -> pd.DataFrame:
    """score positively correlates with bad -> implied direction higher_is_riskier."""
    scores = [float(i) for i in range(n)]
    bad = [1 if i >= n // 2 else 0 for i in range(n)]
    return pd.DataFrame({"score": scores, "bad": bad})


def _direction_consistent_frame(n: int = 60) -> pd.DataFrame:
    """score negatively correlates with bad -> implied direction higher_is_better."""
    scores = [float(i) for i in range(n)]
    bad = [1 if i < n // 2 else 0 for i in range(n)]
    return pd.DataFrame({"score": scores, "bad": bad})


def test_tradeoff_view_score_direction_default_matches_legacy_behavior():
    frame = pd.DataFrame({"score": [500, 620, 730, 760], "bad": [1, 0, 0, 1]})

    default_points = tradeoff_view(frame, score_col="score", target_col="bad", cutoffs=[550, 650, 750])
    explicit_points = tradeoff_view(
        frame,
        score_col="score",
        target_col="bad",
        cutoffs=[550, 650, 750],
        score_direction="higher_is_better",
    )

    assert default_points == explicit_points


def test_tradeoff_view_score_direction_higher_is_riskier_flips_approval():
    frame = pd.DataFrame({"score": [500, 620, 730, 760], "bad": [1, 0, 0, 1]})

    points = tradeoff_view(
        frame,
        score_col="score",
        target_col="bad",
        cutoffs=[650],
        score_direction="higher_is_riskier",
    )

    # higher_is_riskier -> approved means score < cutoff (low score = low risk).
    assert points[0].approval_rate == pytest.approx(0.5)


def test_tradeoff_view_raises_on_direction_conflict():
    frame = _direction_conflict_frame()

    with pytest.raises(ScoreDirectionConflictError):
        tradeoff_view(frame, score_col="score", target_col="bad", score_direction="higher_is_better")


def test_tradeoff_view_confirm_direction_conflict_bypasses_gate():
    frame = _direction_conflict_frame()

    points = tradeoff_view(
        frame,
        score_col="score",
        target_col="bad",
        score_direction="higher_is_better",
        confirm_direction_conflict=True,
    )

    assert points  # did not raise, proceeded with declared direction


def test_tradeoff_view_does_not_raise_when_declared_direction_matches_data():
    frame = _direction_consistent_frame()

    points = tradeoff_view(frame, score_col="score", target_col="bad", score_direction="higher_is_better")

    assert points
