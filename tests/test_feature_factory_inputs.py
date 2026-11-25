from decimal import Decimal, localcontext

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from marvis.risk_context.feature_factory_contracts import DetailFeatureFactoryContract
from marvis.risk_context.feature_factory_inputs import FeatureInputError, exact_amount, normalize_input, timestamp_us, typed_identity
from tests.test_feature_factory_contracts import contract_payload


def test_exact_money_does_not_depend_on_global_decimal_precision():
    with localcontext() as context:
        context.prec = 3
        assert exact_amount(Decimal("123456789012345678901234567890.12"), 2) == Decimal("123456789012345678901234567890.12")
        assert exact_amount(Decimal("1.2300"), 2) == Decimal("1.23")
        assert exact_amount(-12, 2) == Decimal("-12.00")
    for value in [0.1, True, "1.00", Decimal("NaN"), Decimal("Infinity"), Decimal("1.001"), 10**38]:
        with pytest.raises(FeatureInputError):
            exact_amount(value, 2)


def test_identity_and_time_preserve_precision_and_type():
    assert len({typed_identity("001")[1], typed_identity("1")[1], typed_identity(1)[1]}) == 3
    for value in [None, "", True, 1.0]:
        with pytest.raises(FeatureInputError):
            typed_identity(value)
    assert timestamp_us("1970-01-01T08:00:00.000001+08:00", "UTC") == 1
    assert timestamp_us("1969-12-31T23:59:59.999999Z", "UTC") == -1
    with pytest.raises(FeatureInputError):
        timestamp_us("2025-01-01T00:00:00.0000001Z", "UTC")


def observations():
    return [{"application": "a", "customer": "001", "applied_at": "2025-01-01T00:00:00Z", "keep": 7},
            {"application": "b", "customer": "001", "applied_at": "2025-02-01T00:00:00Z", "keep": 8}]


def test_normalization_streams_keeps_order_and_rejects_late_duplicate(tmp_path):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    source, output = tmp_path / "source.parquet", tmp_path / "output.parquet"
    pq.write_table(pa.Table.from_pylist(observations()), source)
    result = normalize_input(source, output, contract, detail=False, batch_rows=1)
    assert result.rows == 2 and result.entity_kind == "string"
    frame = pq.read_table(output).to_pydict()
    assert frame["ordinal"] == [0, 1] and frame["id"] == [b"s:a", b"s:b"]
    assert frame["entity"] == [b"s:001", b"s:001"]
    original = output.read_bytes()
    pq.write_table(pa.Table.from_pylist(observations() + [observations()[0]]), source)
    with pytest.raises(FeatureInputError, match="feature_duplicate_id"):
        normalize_input(source, output, contract, detail=False, batch_rows=1)
    assert output.read_bytes() == original
    assert not list(tmp_path.glob(".feature-input-*"))


def test_detail_nulls_stay_unknown_and_bad_timestamp_cleans_staging(tmp_path):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    source, output = tmp_path / "source.parquet", tmp_path / "output.parquet"
    rows = [{"transaction": "t1", "customer": "001", "occurred_at": "2024-12-31T08:00:00+08:00",
             "available_at": "2025-01-02T00:00:00Z", "amount": None, "merchant": None},
            {"transaction": "t2", "customer": "001", "occurred_at": "2024-12-30T00:00:00Z",
             "available_at": "2024-12-30T00:00:00Z", "amount": Decimal("12.34"), "merchant": "0007"}]
    pq.write_table(pa.Table.from_pylist(rows), source)
    result = normalize_input(source, output, contract, detail=True, batch_rows=1)
    assert (result.missing_amount, result.missing_distinct) == (1, 1)
    frame = pq.read_table(output).to_pydict()
    assert frame["amount"] == [None, Decimal("12.34")]
    assert frame["distinct_value"] == [None, b"s:0007"]
    assert frame["known_at"][0] > frame["at"][0]  # retained; kernel filters by each observation
    original = output.read_bytes()
    rows[1]["available_at"] = None
    pq.write_table(pa.Table.from_pylist(rows), source)
    with pytest.raises(FeatureInputError, match="feature_timestamp_invalid"):
        normalize_input(source, output, contract, detail=True, batch_rows=1)
    assert output.read_bytes() == original
    assert not list(tmp_path.glob(".feature-input-*"))


@pytest.mark.parametrize("failure", ["disk", "timeout", "columns"])
def test_resource_or_schema_failure_never_replaces_previous_output(tmp_path, monkeypatch, failure):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    source, output = tmp_path / "source.parquet", tmp_path / "output.parquet"
    rows = [{**observations()[0], "application": str(i) + "a" * 4000} for i in range(100)]
    if failure == "columns":
        for row in rows:
            row.pop("applied_at")
    pq.write_table(pa.Table.from_pylist(rows), source)
    output.write_bytes(b"preserved previous artifact")
    if failure == "timeout":
        moments = iter([0, 301])
        monkeypatch.setattr("marvis.risk_context.feature_factory_inputs.time.monotonic", lambda: next(moments))
    with pytest.raises(FeatureInputError):
        normalize_input(source, output, contract, detail=False, batch_rows=1,
                        max_bytes=65536 if failure == "disk" else 4 * 1024**3)
    assert output.read_bytes() == b"preserved previous artifact"
    assert not list(tmp_path.glob(".feature-input-*"))


def test_empty_input_has_explicit_schema_without_fabricating_entities(tmp_path):
    contract = DetailFeatureFactoryContract.model_validate(contract_payload())
    source, output = tmp_path / "source.parquet", tmp_path / "output.parquet"
    pq.write_table(pa.Table.from_pylist(observations()).slice(0, 0), source)
    result = normalize_input(source, output, contract, detail=False)
    assert result.rows == 0 and result.entity_kind is None
    assert pq.read_table(output).schema.names == ["ordinal", "id", "entity", "at"]
