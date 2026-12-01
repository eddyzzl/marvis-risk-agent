from copy import deepcopy
from dataclasses import asdict

import pandas as pd
import pytest

from marvis.packs.strategy.price_response import (
    OfferColumns,
    PriceResponseBinding,
    PriceResponseTrainingRequest,
    score_price_response,
    train_price_response,
)
from marvis.packs.strategy.pricing import PricingParams, limit_pricing_matrix


@pytest.fixture
def history():
    rows = []
    splits = {}
    for i, part in enumerate(("train", "validation", "oot"), start=1):
        t = pd.Timestamp(year=2026, month=i, day=1, tz="UTC")
        splits[part] = {
            "observation_start": t.isoformat(),
            "observation_end_exclusive": (t + pd.Timedelta(days=2)).isoformat(),
            "knowledge_cutoff": (t + pd.Timedelta(days=7)).isoformat(),
        }
        for rate, amounts in [
            (0.1, [1000.0, 0.0, 500.0, 750.0]),
            (0.3, [250.0, 0.0, 0.0, 0.0]),
        ]:
            for j, amount in enumerate(amounts):
                key = f"SYNTH-{part}-{rate}-{j}"
                rows.append(
                    {
                        "offer_id": key,
                        "entity_id": key,
                        "offered_at": t,
                        "features_available_at": t,
                        "segment": "A",
                        "annual_rate": rate,
                        "offered_limit": 1000.0,
                        "drawn_amount": amount,
                        "window_complete": True,
                        "outcome_available_at": t + pd.Timedelta(days=6),
                    }
                )
    request = {
        "columns": {name: name for name in OfferColumns.model_fields},
        "observation_days": 5,
        "min_offers": 3,
        "min_draws": 1,
        "account_overlap": "disjoint_accounts",
        **splits,
    }
    return pd.DataFrame(rows), request


def train(frame, req):
    return train_price_response(
        frame, PriceResponseTrainingRequest(**req), dataset_content_hash="a" * 64
    )


def test_frozen_interpolation_and_out_of_time_measures(history):
    df, req = history
    delivery = train(df, req)
    report, model = delivery["report"], delivery["model"]
    assert "SYNTH" not in str(delivery)
    assert report["causal_price_effect_verified"] is False
    assert report["training_price_elasticities"][0][
        "observed_draw_arc_elasticity"
    ] == pytest.approx(-1.0)
    pred = score_price_response(
        model,
        expected_model_hash=delivery["model_hash"],
        segment="A",
        offered_limit=1000.0,
        annual_rate=0.2,
    )
    assert pred["draw_probability"] == pytest.approx(0.5)
    assert pred["utilization_if_drawn"] == pytest.approx(0.5)
    stats = report["partitions"]["oot"]
    assert stats["supported"] == 8 and stats["brier_score"] == pytest.approx(0.1875)
    assert stats["utilization_mae_if_drawn"] == pytest.approx(0.125)
    # OOT-only draw/downstream availability changes cannot leak into prices or parameters.
    df.loc[16, "drawn_amount"] = 0
    df.loc[17, "window_complete"] = False
    df.loc[18, "outcome_available_at"] = pd.Timestamp("2026-06-10", tz="UTC")
    df.loc[19, "features_available_at"] = pd.Timestamp("2026-03-03", tz="UTC")
    df.loc[20, "offered_limit"] = 2000
    df.loc[21, "drawn_amount"] = 250
    modified = train(df, req)
    assert (
        modified["model_hash"] == delivery["model_hash"]
        and stats["brier_score"]
        != modified["report"]["partitions"]["oot"]["brier_score"]
    )
    measured = modified["report"]["partitions"]["oot"]
    assert (
        measured["offered"] == 8
        and measured["supported"] == 4
        and measured["outside_support"] == 1
    )
    assert measured["exclusions"] == {
        "late_or_missing_features": 1,
        "incomplete_outcome": 2,
    }
    for values in [
        dict(expected_model_hash="b" * 64, offered_limit=1000, annual_rate=0.2),
        dict(
            expected_model_hash=delivery["model_hash"],
            offered_limit=1000,
            annual_rate=0.4,
        ),
        dict(
            expected_model_hash=delivery["model_hash"],
            offered_limit=5000,
            annual_rate=0.2,
        ),
    ]:
        with pytest.raises(ValueError):
            score_price_response(model, segment="A", **values)


def test_each_grid_cell_uses_its_own_price_response_and_unsupported_cells_remain_unknown(
    history,
):
    df, req = history
    delivery = train(df, req)
    application = df.iloc[-2:].copy().assign(pd=0.0, score=0.5)
    binding = PriceResponseBinding(
        model=delivery["model"],
        model_hash=delivery["model_hash"],
        segment_col="segment",
        observed_at_col="offered_at",
        features_available_at_col="features_available_at",
    )
    params = PricingParams(
        lgd=0.5,
        funding_rate=0,
        term_months=1,
        cost_per_loan=1,
        pd_horizon_months=1,
        monthly_prepayment_rate=0,
        cashflow_utilization_rate=1,
    )

    def grid(frame):
        return limit_pricing_matrix(
            frame,
            score_col="score",
            pd_col="pd",
            band_edges=[0, 1],
            limit_grid=[1000],
            rate_grid=[0.1, 0.2, 0.3, 0.4],
            params=params,
            price_response=binding,
        )

    result = grid(application)
    assert result.response_model_hash == delivery["model_hash"]
    low, mid, high, outside = result.matrix
    assert [low.ead, mid.ead, high.ead] == pytest.approx([1125, 500, 125])
    assert [
        low.expected_draws,
        mid.expected_draws,
        high.expected_draws,
    ] == pytest.approx([1.5, 1, 0.5])
    assert low.expected_profit == pytest.approx(1125 * 0.1 / 12 - 1.5)
    assert mid.expected_profit == pytest.approx(500 * 0.2 / 12 - 1)
    assert result.recommended[0]["rate"] == 0.1
    assert (
        outside.expected_profit is None
        and not outside.feasible
        and outside.supported_offers == 0
    )
    # One missing member prevents publishing a partial portfolio as a full price cell.
    application.iloc[0, application.columns.get_loc("segment")] = "other"
    partial = grid(application)
    assert (
        not partial.recommended
        and partial.matrix[0].supported_offers == 1
        and partial.matrix[0].ead is None
    )
    old = grid(df.iloc[:2].assign(pd=0.0, score=0.5))
    assert all(cell.supported_offers == 0 for cell in old.matrix)
    assert asdict(old)["formula_version"] == "profit.v3"


def test_timing_identity_and_label_coverage_are_explicit(history):
    df, req = history
    changed = deepcopy(req)
    changed["train"]["knowledge_cutoff"] = changed["validation"][
        "observation_end_exclusive"
    ]
    with pytest.raises(ValueError, match="prior label cutoff"):
        train(df, changed)
    df.loc[16, "entity_id"] = df.loc[0, "entity_id"]
    with pytest.raises(ValueError, match="overlapping accounts"):
        train(df, req)
    req["account_overlap"] = "allow_repeat_accounts"
    assert train(df, req)["report"]["account_overlap_counts"]["train_oot"] == 1
    df.loc[16, "outcome_available_at"] = df.loc[16, "offered_at"]
    with pytest.raises(ValueError, match="predate"):
        train(df, req)
    df.loc[16, "offer_id"] = df.loc[0, "offer_id"]
    with pytest.raises(ValueError, match="duplicate offer"):
        train(df, req)
