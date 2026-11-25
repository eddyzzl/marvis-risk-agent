from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from marvis.risk_context.feature_factory_contracts import DetailFeatureFactoryContract, parse_timestamp


def contract_payload():
    return {
        "observation": {"observation_id": "application", "entity": "customer", "observation_at": "applied_at"},
        "detail": {"entity": "customer", "event_id": "transaction", "event_at": "occurred_at", "known_at": "available_at", "amount": "amount", "distinct_value": "merchant"},
        "entity_namespace": "synthetic_customer", "timezone": "Asia/Shanghai",
        "amount_unit": "CNY", "amount_scale": 2,
        "coverage_start": "2023-01-01T00:00:00+08:00", "coverage_end": "2026-01-01T00:00:00+08:00",
        "coverage_basis": "Synthetic complete feed declaration", "known_at_basis": "Synthetic source availability timestamp",
    }


@pytest.mark.parametrize("mutation", [
    {"windows_days": [30, 7]}, {"windows_days": [7, 7]}, {"windows_days": [True]},
    {"windows_days": [8]}, {"windows_days": []}, {"amount_scale": True},
    {"availability_mode": "platform_observed"}, {"event_identity_policy": "keep_last"},
    {"coverage_end": "2020-01-01T00:00:00Z"}, {"coverage_end": "2026-01-01"},
    {"timezone": "Unknown/Invented"}, {"prefix": "a\nb"},
])
def test_invalid_temporal_or_identity_contracts_fail(mutation):
    with pytest.raises(ValidationError):
        DetailFeatureFactoryContract.model_validate({**contract_payload(), **mutation})


def test_complete_contract_freezes_explicit_semantics_without_promoting_visibility():
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    assert contract.windows_days == (7, 30, 90, 180, 360)
    assert len(contract.output_columns()) == len(set(contract.output_columns())) == 70
    definitions = contract.statistic_definitions()
    assert definitions["historical_platform_visibility"] == "unverified"
    assert definitions["count_share"]["denominator"] == "360 day count"
    assert definitions["count_growth"]["zero_denominator"] == "unavailable"
    assert contract.coverage_bounds()[0] == datetime(2022, 12, 31, 16, tzinfo=UTC)


@pytest.mark.parametrize("value", ["2026-03-08T02:30:00", "2026-11-01T01:30:00"])
def test_dst_ambiguity_requires_an_explicit_offset(value):
    with pytest.raises(ValueError, match="ambiguous or nonexistent"):
        parse_timestamp(value, "America/New_York")


def test_offset_timestamps_and_declared_naive_zone_refer_to_same_instant():
    expected = datetime(2026, 1, 1, tzinfo=UTC)
    assert parse_timestamp("2026-01-01T08:00:00", "Asia/Shanghai") == expected
    assert parse_timestamp("2025-12-31T19:00:00-05:00", "Asia/Shanghai") == expected
