"""New governed cleanup semantics, checked against independent source rows."""

import hashlib

import pandas as pd
import pytest

from marvis.data.dedup import two_level_dedup
from marvis.data.transforms import TransformInputError, transform_parquet


def _run(tmp_path, frame, operations):
    source = tmp_path / "source.parquet"
    frame.to_parquet(source, index=False)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / "result.parquet"
    evidence = transform_parquet(source, output, temp_directory=tmp_path / "scratch", operations=operations)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    return pd.read_parquet(output), evidence


@pytest.mark.parametrize("method", ["strip", "lower", "upper"])
def test_text_cleanup_matches_unicode_python_rules_and_preserves_nulls(tmp_path, method):
    frame = pd.DataFrame({"id": range(7), "text": ["\t Ａbc\u00a0", "Straße", "İstanbul", "Σς", "", None, "中文\n"]})
    result, evidence = _run(tmp_path, frame, [{"op": "format_columns", "formats": [{"column": "text", "method": method}]}])
    expected = frame.copy()
    expected["text"] = expected["text"].map(lambda value: getattr(value, method)() if isinstance(value, str) else value)
    pd.testing.assert_frame_equal(result, expected)
    detail = evidence["steps"][0]["impact"]["by_column"]["text"]
    assert detail == {"method": method, "non_null_input_count": 6,
                      "changed_count": sum(a != b for a, b in zip(frame.text, expected.text) if isinstance(a, str))}


def test_text_cleanup_keeps_ordered_same_column_steps_and_quoted_identifier(tmp_path):
    field = 'text"; DROP TABLE x;--'
    frame = pd.DataFrame({field: ["  Straße\t", " X "], "number": [1, 2]})
    operations = [{"op": "format_columns", "formats": [{"column": field, "method": method}]} for method in ("strip", "upper")]
    result, evidence = _run(tmp_path, frame, operations)
    assert result[field].tolist() == ["STRASSE", "X"]
    assert result.number.tolist() == [1, 2]
    assert evidence["operations"] == operations


@pytest.mark.parametrize("formats", [
    [{"column": "number", "method": "strip"}],
    [{"column": "text", "method": "eval"}],
    [{"column": "text", "method": "upper", "sql": "anything"}],
    [{"column": "ghost", "method": "upper"}],
    [{"column": "text", "method": "upper"}, {"column": "text", "method": "strip"}],
    [],
])
def test_invalid_text_cleanup_leaves_no_output(tmp_path, formats):
    with pytest.raises(TransformInputError):
        _run(tmp_path, pd.DataFrame({"text": [" A "], "number": [1]}), [{"op": "format_columns", "formats": formats}])
    assert not (tmp_path / "result.parquet").exists()


@pytest.mark.parametrize("keys", [["key"], ["key", "month"]])
def test_exact_dedup_preserves_conflicts_and_source_order(tmp_path, keys):
    frame = pd.DataFrame({
        "key": ["B", "A", "B", "A", None, None, None, "A"],
        "month": [2, 1, 2, 1, 1, 1, 1, 2],
        "amount": [20., 10., 20., 11., 4., None, 4., 10.],
    })
    result, evidence = _run(tmp_path, frame, [{"op": "deduplicate_exact", "keys": keys}])
    expected, old_report = two_level_dedup(frame, keys)
    pd.testing.assert_frame_equal(result, expected.reset_index(drop=True))
    impact = evidence["steps"][0]["impact"]
    assert impact["safe_dropped"] == old_report.safe_dropped == 2
    assert impact["kept_rows"] == 6
    assert impact["conflict_key_count"] == 2
    assert impact["conflict_row_count"] == (5 if len(keys) == 1 else 4)
    assert impact["missing_key_conflict_count"] == 1
    assert impact["conflict_columns"] == (["month", "amount"] if len(keys) == 1 else ["amount"])
    assert impact["needs_conflict_review"] is True
    assert impact["conflict_resolution"] == "preserved"
    assert "sample_keys" not in impact


@pytest.mark.parametrize("values", [["B", "A", "B", None, None], []])
def test_exact_dedup_key_only_and_empty_tables_have_no_conflicts(tmp_path, values):
    frame = pd.DataFrame({"n": pd.Series(values, dtype="str")})
    result, evidence = _run(tmp_path, frame, [{"op": "deduplicate_exact", "keys": ["n"]}])
    pd.testing.assert_frame_equal(result, frame.drop_duplicates().reset_index(drop=True))
    impact = evidence["steps"][0]["impact"]
    assert impact["needs_conflict_review"] is False
    assert impact["conflict_row_count"] == 0
    assert impact["conflict_columns"] == []


@pytest.mark.parametrize("extra", [{"strategy": "first"}, {"order_by": [{"column": "key"}]}])
def test_exact_dedup_rejects_silent_conflict_resolution(tmp_path, extra):
    with pytest.raises(TransformInputError):
        _run(tmp_path, pd.DataFrame({"key": [1, 1], "value": [10, 20]}),
             [{"op": "deduplicate_exact", "keys": ["key"], **extra}])
    assert not (tmp_path / "result.parquet").exists()
