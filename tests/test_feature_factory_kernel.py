from datetime import UTC, datetime, timedelta
from decimal import Decimal
import hashlib

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from marvis.risk_context.feature_factory_contracts import DetailFeatureFactoryContract
from marvis.risk_context.feature_factory_inputs import FeatureInputError
from marvis.risk_context.feature_factory_kernel import FactoryBudget, build_feature_table
from tests.test_feature_factory_contracts import contract_payload


T = datetime(2025, 6, 1, tzinfo=UTC)


def observation(identity="a", entity="001", instant=T):
    return {"application": identity, "customer": entity, "applied_at": instant.isoformat(), "original": identity + "-preserved"}


def event(identity="e", days=0, entity="001", amount=Decimal("1.25"), merchant="0007", known=None):
    occurred = T - timedelta(days=days)
    return {"transaction": identity, "customer": entity, "occurred_at": occurred.isoformat(),
            "available_at": (known or occurred).isoformat(), "amount": amount, "merchant": merchant}


def run(tmp_path, observations=None, events=None, *, overrides=None, budget=None):
    contract = DetailFeatureFactoryContract.model_validate({**contract_payload(), **(overrides or {})})
    original = pa.Table.from_pylist([observation()] if observations is None else observations)
    detail = pa.Table.from_pylist([event()] if events is None else events)
    pq.write_table(original, tmp_path / "observations.parquet", row_group_size=2)
    pq.write_table(detail, tmp_path / "details.parquet", row_group_size=3)
    result = build_feature_table(tmp_path / "observations.parquet", tmp_path / "details.parquet", tmp_path / "result.parquet", contract, budget=budget)
    return pq.read_table(tmp_path / "result.parquet").to_pylist(), result


def test_all_windows_match_independent_oracle_with_boundaries_late_and_future_events(tmp_path):
    observations = [observation("second", instant=T + timedelta(days=1)), observation("first"), observation("other", entity="1")]
    events = [event(str(index), days=days, amount=Decimal(index + 1), merchant=str(index % 3))
              for index, days in enumerate([0, 0.5, 6, 7, 7.5, 14, 29, 30, 60, 89, 90, 179, 180, 359, 360, 719, 720])]
    events.extend([event("late", days=2, known=T + timedelta(hours=12)), event("future", days=-0.5), event("other", entity="1")])
    rows, result = run(tmp_path, observations, events, budget=FactoryBudget(batch_rows=1))
    assert result.observation_rows == 3 and result.detail_rows == 20
    assert result.availability_mode == "retrospective_declared" and result.historical_platform_visibility == "unverified"
    assert result.content_hash == hashlib.sha256((tmp_path / "result.parquet").read_bytes()).hexdigest()
    for actual, obs in zip(rows, observations, strict=True):
        assert {key: actual[key] for key in obs} == obs
        at = datetime.fromisoformat(obs["applied_at"])
        eligible = [e for e in events if e["customer"] == obs["customer"] and datetime.fromisoformat(e["available_at"]) <= at]
        def selected(lower, upper):
            return [e for e in eligible if lower < datetime.fromisoformat(e["occurred_at"]) <= upper]
        largest = selected(at - timedelta(days=360), at)
        for days in (7, 30, 90, 180, 360):
            current = selected(at - timedelta(days=days), at)
            previous = selected(at - timedelta(days=2 * days), at - timedelta(days=days))
            expected = {
                "count": len(current), "amount_sum": sum(e["amount"] for e in current),
                "amount_max": max((e["amount"] for e in current), default=None),
                "distinct_count": len({e["merchant"] for e in current}),
                "recency_days": (at - max(datetime.fromisoformat(e["occurred_at"]) for e in current)).total_seconds() / 86400 if current else None,
                "count_share": len(current) / len(largest) if largest else None,
                "count_growth": len(current) / len(previous) - 1 if previous else None,
            }
            for stat, value in expected.items():
                name = f"event__{stat}_{days}d"
                assert actual[name] == value, name
                assert actual[name + "__status"] == ("zero_denominator" if value is None and stat in ("count_share", "count_growth") else "ok")
    assert all(sum(counts.values()) == 3 for counts in result.status_counts.values())


def test_coverage_missing_values_and_no_events_are_separate(tmp_path):
    rows, _ = run(tmp_path, [observation(), observation("empty", entity="no-events")],
                  [event("null", amount=None, merchant=None), event("valid", days=1)],
                  overrides={"coverage_start": (T - timedelta(days=14)).isoformat()})
    first, empty = rows
    assert first["event__count_7d"] == 2
    assert first["event__amount_sum_7d"] is None and first["event__amount_sum_7d__status"] == "missing_amount"
    assert first["event__amount_max_7d"] is None and first["event__amount_max_7d__status"] == "missing_amount"
    assert first["event__distinct_count_7d"] is None and first["event__distinct_count_7d__status"] == "missing_distinct"
    assert first["event__count_30d"] is None and first["event__count_30d__status"] == "insufficient_coverage"
    assert first["event__count_share_7d"] is None and first["event__count_share_7d__status"] == "insufficient_coverage"
    assert first["event__count_growth_7d__status"] == "zero_denominator"
    assert empty["event__count_7d"] == empty["event__amount_sum_7d"] == empty["event__distinct_count_7d"] == 0
    assert empty["event__amount_max_7d"] is None and empty["event__amount_max_7d__status"] == "no_events"
    assert empty["event__recency_days_7d"] is None and empty["event__recency_days_7d__status"] == "no_events"


def test_source_end_and_growth_need_their_own_coverage(tmp_path):
    rows, _ = run(tmp_path, overrides={"coverage_start": (T - timedelta(days=360)).isoformat()})
    assert rows[0]["event__count_360d"] == 1
    assert rows[0]["event__count_growth_360d__status"] == "insufficient_coverage"
    rows, _ = run(tmp_path, overrides={"coverage_end": (T - timedelta(microseconds=1)).isoformat()})
    assert rows[0]["event__count_7d__status"] == "insufficient_coverage"


def test_fractional_recency_and_exact_large_amounts(tmp_path):
    rows, _ = run(tmp_path, events=[event("one", days=0.5, amount=Decimal("123456789012345678901234567890.12")),
                                  event("two", days=1, amount=Decimal("-0.11"))])
    assert rows[0]["event__amount_sum_7d"] == Decimal("123456789012345678901234567890.01")
    assert rows[0]["event__amount_max_7d"] == Decimal("123456789012345678901234567890.12")
    assert rows[0]["event__recency_days_7d"] == 0.5


@pytest.mark.parametrize("case", ["duplicate", "collision", "entity_type", "overflow", "output_budget", "column_budget", "timeout", "writer"])
def test_failures_preserve_previous_output_and_remove_staging(tmp_path, monkeypatch, case):
    target = tmp_path / "result.parquet"
    target.write_bytes(b"old artifact")
    obs, events, budget = [observation()], [event()], None
    if case == "duplicate":
        events.append(event())
    elif case == "collision":
        obs[0]["event__count_7d"] = 999
    elif case == "entity_type":
        events[0]["customer"] = 1
    elif case == "overflow":
        events = [event("a", amount=Decimal("600000000000000000000000000000000000.00")),
                  event("b", amount=Decimal("600000000000000000000000000000000000.00"))]
    elif case == "output_budget":
        budget = FactoryBudget(output_bytes=1)
    elif case == "column_budget":
        budget = FactoryBudget(max_columns=10)
    elif case == "timeout":
        budget = FactoryBudget(timeout_seconds=1e-12)
    elif case == "writer":
        original = pq.ParquetWriter.write_table
        def failing(self, table, *args, **kwargs):
            if "event__count_7d" in table.schema.names:
                raise OSError("private path must not escape")
            return original(self, table, *args, **kwargs)
        monkeypatch.setattr(pq.ParquetWriter, "write_table", failing)
    with pytest.raises(FeatureInputError) as caught:
        run(tmp_path, obs, events, budget=budget)
    assert "private path" not in str(caught.value)
    assert target.read_bytes() == b"old artifact"
    assert not list(tmp_path.glob(".feature-factory-*"))


@pytest.mark.parametrize("empty", ["observation", "detail", "both"])
def test_empty_inputs_keep_full_schema(tmp_path, empty):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    obs, detail = pa.Table.from_pylist([observation()]), pa.Table.from_pylist([event()])
    pq.write_table(obs.slice(0, 0) if empty in ("observation", "both") else obs, tmp_path / "obs.parquet")
    pq.write_table(detail.slice(0, 0) if empty in ("detail", "both") else detail, tmp_path / "detail.parquet")
    result = build_feature_table(tmp_path / "obs.parquet", tmp_path / "detail.parquet", tmp_path / "out.parquet", contract)
    output = pq.read_table(tmp_path / "out.parquet")
    assert output.num_rows == result.observation_rows == (1 if empty == "detail" else 0)
    assert output.schema.names == obs.schema.names + list(contract.output_columns())
    if output.num_rows:
        assert output["event__count_7d"].to_pylist() == [0]
        assert output["event__count_share_7d__status"].to_pylist() == ["zero_denominator"]


def test_native_query_is_interrupted_and_previous_output_survives(tmp_path, monkeypatch):
    from marvis.risk_context import feature_factory_kernel as kernel

    entered = []
    def slow_query(*args):
        entered.append(True)
        return "SELECT sum(sin(i)) FROM range(10000000000) r(i)"
    monkeypatch.setattr(kernel, "_aggregate_query", slow_query)
    (tmp_path / "result.parquet").write_bytes(b"previous")
    with pytest.raises(FeatureInputError, match="feature_factory_timeout"):
        run(tmp_path, budget=FactoryBudget(timeout_seconds=0.5))
    assert entered and (tmp_path / "result.parquet").read_bytes() == b"previous"
    assert not list(tmp_path.glob(".feature-factory-*"))


def test_unreadable_input_is_sanitized_without_replacing_destination(tmp_path):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    destination = tmp_path / "output.parquet"
    destination.write_bytes(b"previous")
    with pytest.raises(FeatureInputError, match="^feature_factory_input_unreadable$"):
        build_feature_table(tmp_path / "sensitive-customer-path.parquet", tmp_path / "details.parquet", destination, contract)
    assert destination.read_bytes() == b"previous"


def test_output_rename_failure_preserves_destination(tmp_path, monkeypatch):
    from marvis.risk_context import feature_factory_kernel as kernel

    original = kernel.os.replace
    def failure(source, destination):
        if Path(destination).name == "result.parquet":
            raise OSError("private destination name")
        return original(source, destination)
    from pathlib import Path
    monkeypatch.setattr(kernel.os, "replace", failure)
    (tmp_path / "result.parquet").write_bytes(b"previous")
    with pytest.raises(FeatureInputError, match="^feature_factory_output_unwritable$"):
        run(tmp_path)
    assert (tmp_path / "result.parquet").read_bytes() == b"previous"
    assert not list(tmp_path.glob(".feature-factory-*"))


def test_matches_existing_event_engine_for_identical_count_sum_distinct_semantics(tmp_path):
    from marvis.risk_context.event_replay import evaluate_event_snapshot
    from tests import test_event_features as legacy

    at = datetime.fromisoformat(legacy.T)
    days = [0, 1, 6, 7, 9, 30]
    old_events = [legacy.event(str(index), event_at=(at - timedelta(days=age)).isoformat(),
                               available_at=(at - timedelta(days=age)).isoformat(),
                               values={"amount_minor": index + 1}, device=legacy.identity("device", str(index % 2)))
                  for index, age in enumerate(days)]
    prior = evaluate_event_snapshot(legacy.snapshot(
        old_events, [legacy.coverage(start_exclusive=(at - timedelta(days=7)).isoformat())],
        contract=legacy.query(window_seconds=7 * 86400),
    ))["features"]
    details = [{"transaction": str(index), "customer": "001", "occurred_at": e.event_at,
                "available_at": e.available_at, "amount": index + 1, "merchant": str(index % 2)}
               for index, e in enumerate(old_events)]
    rows, _ = run(tmp_path, [observation(instant=at)], details,
                  overrides={"windows_days": [7], "amount_scale": 0, "amount_unit": "CNY_minor", "coverage_end": at.isoformat()})
    for statistic, old_name in [("count", "transactions"), ("amount_sum", "amount"), ("distinct_count", "devices")]:
        assert prior[old_name]["status"] == "measured"
        assert rows[0][f"event__{statistic}_7d"] == prior[old_name]["value"]
