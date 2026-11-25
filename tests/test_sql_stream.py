from datetime import datetime, timezone
from decimal import Decimal
import sqlite3

import duckdb
import pyarrow.parquet as pq
import pytest

from marvis.data.errors import DatasetTooLargeError
from marvis.data.sql_ingest import SqlQueryTimeoutError
from marvis.data.sql_stream import SqlStreamError, stream_query_to_parquet


class BatchCursor:
    def __init__(self, rows, columns=("value",), *, failure=None):
        self.rows = list(rows)
        self.description = [(name,) for name in columns]
        self.failure = failure
        self.closed = False
        self.reads = []

    def execute(self, sql):
        self.sql = sql

    def fetchmany(self, size):
        self.reads.append(size)
        if not self.rows and self.failure:
            raise self.failure
        batch, self.rows = self.rows[:size], self.rows[size:]
        return batch

    def fetchall(self):
        raise AssertionError("full-result reads are forbidden")

    def close(self):
        self.closed = True


class BatchConnection:
    def __init__(self, cursor):
        self.result = cursor
        self.autocommit = True
        self.names = []

    def cursor(self, **kwargs):
        self.names.append(kwargs.get("name"))
        return self.result

    def interrupt(self):
        pass

    def cancel(self):
        pass


def test_actual_duckdb_over_one_million_rows_reaches_parquet(tmp_path):
    source = tmp_path / "source.duckdb"
    with duckdb.connect(str(source)) as db:
        db.execute("CREATE TABLE events AS SELECT i, '客户-' || i::VARCHAR AS entity FROM range(1000017) t(i)")
    output = tmp_path / "events.parquet"
    with duckdb.connect(str(source), read_only=True) as db:
        result = stream_query_to_parquet(db, "duckdb", "SELECT * FROM events ORDER BY i", output)
    assert result.row_count == 1_000_017
    assert result.batches > 1
    assert result.bytes_written == output.stat().st_size
    with duckdb.connect() as db:
        assert db.execute("SELECT count(*), min(i), max(i), sum(i) FROM read_parquet(?)", [str(output)]).fetchone() == (
            1_000_017, 0, 1_000_016, 1_000_016 * 1_000_017 // 2,
        )
        assert db.execute("SELECT entity FROM read_parquet(?) ORDER BY i DESC LIMIT 1", [str(output)]).fetchone() == ("客户-1000016",)
    assert not list(tmp_path.glob(".sql-stream-*"))


def test_actual_sqlite_null_first_batch_preserves_later_values(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE events (key TEXT, amount INTEGER)")
    connection.executemany("INSERT INTO events VALUES (?, ?)", [("001", None), ("002", None), ("003", 9007199254740993), ("004", -2)])
    connection.execute("PRAGMA query_only=ON")
    try:
        result = stream_query_to_parquet(connection, "sqlite", "SELECT * FROM events", tmp_path / "result.parquet", batch_rows=2)
    finally:
        connection.close()
    assert pq.read_table(result.path).to_pydict() == {"key": ["001", "002", "003", "004"], "amount": [None, None, 9007199254740993, -2]}


def test_null_decimal_and_time_batches_unify_without_loss(tmp_path):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    cursor = BatchCursor([(None, None), (Decimal("1.25"), now), (Decimal("999.001"), now)], ("amount", "known_at"))
    result = stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT amount, known_at FROM events", tmp_path / "result.parquet", batch_rows=1)
    assert pq.read_table(result.path).to_pydict() == {"amount": [None, Decimal("1.25"), Decimal("999.001")], "known_at": [None, now, now]}
    assert cursor.closed


@pytest.mark.parametrize("rows,code", [
    ([(9007199254740993,), (0.5,)], "sql_result_schema_lossy"),
    ([(Decimal("9007199254740993.01"),), (0.5,)], "sql_result_schema_lossy"),
    ([(0.5,), (Decimal("9007199254740993.01"),)], "sql_result_schema_lossy"),
    ([(1,), ("001",)], "sql_result_schema_incompatible"),
])
def test_incompatible_or_lossy_later_batch_preserves_destination(tmp_path, rows, code):
    destination = tmp_path / "result.parquet"
    destination.write_bytes(b"earlier result")
    cursor = BatchCursor(rows)
    with pytest.raises(SqlStreamError) as error:
        stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT value FROM events", destination, batch_rows=1)
    assert error.value.code == code
    assert destination.read_bytes() == b"earlier result"
    assert cursor.closed
    assert not list(tmp_path.glob(".sql-stream-*"))


def test_mixed_integer_float_in_one_batch_cannot_round_customer_identifiers(tmp_path):
    cursor = BatchCursor([(9007199254740993,), (0.5,)])
    with pytest.raises(SqlStreamError) as error:
        stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT value FROM events", tmp_path / "result.parquet")
    assert error.value.code == "sql_result_schema_lossy"
    assert not (tmp_path / "result.parquet").exists()


@pytest.mark.parametrize("budget", [{"max_rows": 1}, {"max_bytes": 4}, {"max_batch_bytes": 4}])
def test_explicit_budgets_fail_instead_of_publishing_a_truncated_result(tmp_path, budget):
    destination = tmp_path / "result.parquet"
    cursor = BatchCursor([("first long value",), ("second long value",)])
    with pytest.raises(DatasetTooLargeError):
        stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT value FROM events", destination, **budget)
    assert not destination.exists()
    assert cursor.closed
    assert not list(tmp_path.glob(".sql-stream-*"))


def test_driver_failure_after_some_batches_does_not_publish_or_echo_values(tmp_path):
    cursor = BatchCursor([(1,), (2,)], failure=RuntimeError("password=private-secret; raw customer=private-value"))
    with pytest.raises(SqlStreamError) as error:
        stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT value FROM events", tmp_path / "result.parquet", batch_rows=1)
    assert error.value.code == "sql_stream_failed"
    assert "private" not in str(error.value)
    assert not (tmp_path / "result.parquet").exists()
    assert cursor.closed


def test_postgres_uses_server_side_cursor_in_read_only_connection_transaction(tmp_path):
    cursor = BatchCursor([(1,), (2,)])
    connection = BatchConnection(cursor)
    stream_query_to_parquet(connection, "postgresql", "SELECT value FROM events", tmp_path / "result.parquet", batch_rows=1)
    assert connection.autocommit is False
    assert len(connection.names) == 1 and connection.names[0].startswith("marvis_ingest_")
    assert cursor.itersize == 1
    assert cursor.reads == [1, 1, 1]
    assert cursor.closed


@pytest.mark.parametrize("rows", [[], [(1,), (2,)]])
def test_postgres_metadata_can_arrive_only_after_first_fetch(tmp_path, rows):
    class DelayedMetadataCursor(BatchCursor):
        def execute(self, sql):
            super().execute(sql)
            self.description = None

        def fetchmany(self, size):
            self.description = [("value",)]
            return super().fetchmany(size)

    cursor = DelayedMetadataCursor(rows)
    result = stream_query_to_parquet(BatchConnection(cursor), "postgresql", "SELECT value FROM events", tmp_path / "result.parquet", batch_rows=1)
    assert pq.read_table(result.path).to_pydict() == {"value": [row[0] for row in rows]}


def test_actual_sqlite_deadline_interrupts_slow_query_and_cleans_up(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE numbers (n INTEGER)")
    connection.executemany("INSERT INTO numbers VALUES (?)", [(number,) for number in range(1000)])
    connection.execute("PRAGMA query_only=ON")
    try:
        with pytest.raises(SqlQueryTimeoutError):
            stream_query_to_parquet(connection, "sqlite", "SELECT SUM(a.n * b.n * c.n) FROM numbers a CROSS JOIN numbers b CROSS JOIN numbers c", tmp_path / "result.parquet", timeout_seconds=0.03)
    finally:
        connection.close()
    assert not (tmp_path / "result.parquet").exists()
    assert not list(tmp_path.glob(".sql-stream-*"))


def test_empty_result_keeps_columns(tmp_path):
    result = stream_query_to_parquet(BatchConnection(BatchCursor([], ("a", "b"))), "sqlite", "SELECT a,b FROM events", tmp_path / "result.parquet")
    assert result.row_count == 0
    assert pq.read_table(result.path).column_names == ["a", "b"]


def test_duplicate_columns_are_rejected_before_publication(tmp_path):
    with pytest.raises(SqlStreamError) as error:
        stream_query_to_parquet(BatchConnection(BatchCursor([(1, 2)], ("a", "a"))), "sqlite", "SELECT * FROM events", tmp_path / "result.parquet")
    assert error.value.code == "sql_result_columns_invalid"
    assert not (tmp_path / "result.parquet").exists()


@pytest.mark.parametrize("options", [{"max_rows": 0}, {"max_rows": True}, {"timeout_seconds": float("nan")}, {"batch_rows": 65537}])
def test_invalid_budgets_do_not_execute(tmp_path, options):
    cursor = BatchCursor([(1,)])
    with pytest.raises(ValueError):
        stream_query_to_parquet(BatchConnection(cursor), "sqlite", "SELECT value FROM events", tmp_path / "result.parquet", **options)
    assert not hasattr(cursor, "sql")
