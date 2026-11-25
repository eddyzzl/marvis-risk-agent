"""Bounded SQL cursor batches to complete Parquet files, without a full frame.

The caller supplies an already governed read-only connection and owns its
transaction/closure. Batch fragments allow a NULL-only first batch to acquire
its eventual type without collecting result rows in memory. Publication into
the dataset registry remains the caller's atomic unit of work.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid

import pyarrow as pa
import pyarrow.parquet as pq

from marvis.data.errors import DatasetTooLargeError
from marvis.data.sql_ingest import (
    SqlIngestError,
    SqlQueryTimeoutError,
    UnsupportedSqlBackendError,
    validate_single_select,
)


DEFAULT_BATCH_ROWS = 8192
DEFAULT_MAX_BYTES = 4 * 1024**3
DEFAULT_MAX_BATCH_BYTES = 64 * 1024**2


@dataclass(frozen=True)
class SqlStreamResult:
    path: Path
    row_count: int
    columns: tuple[str, ...]
    batches: int
    bytes_written: int


class SqlStreamError(SqlIngestError):
    """Stable errors deliberately omit driver messages and result values."""

    def __init__(self, code: str):
        self.code = code
        super().__init__("SQL 结果未完整导入，请核对字段类型、连接和资源预算后重试。")


def _positive_int(value, name, *, upper=None):
    if type(value) is not int or value < 1 or (upper is not None and value > upper):
        raise ValueError(f"{name} must be a positive integer within its supported bound")


def _cursor(connection, backend, batch_rows):
    if backend == "duckdb":
        # A DuckDB duplicate cursor is another connection with independent
        # interrupt state. Keep the exact connection the deadline can cancel.
        return connection, False
    if backend == "postgresql":
        # Named cursors require a transaction and avoid libpq buffering all
        # rows. The factory already set default_transaction_read_only=on.
        connection.autocommit = False
        cursor = connection.cursor(name="marvis_ingest_" + uuid.uuid4().hex)
        cursor.itersize = batch_rows
        return cursor, True
    if backend == "sqlite":
        return connection.cursor(), True
    if backend in {"oracle", "hive"}:
        cursor = connection.cursor()
        cursor.arraysize = batch_rows
        return cursor, True
    raise UnsupportedSqlBackendError(backend)


def _interrupt(connection, backend):
    if backend in {"duckdb", "sqlite"}:
        return connection.interrupt
    if backend in {"postgresql", "oracle", "hive"}:
        return connection.cancel
    raise UnsupportedSqlBackendError(backend)


def _array(values):
    # Arrow infers double for a mixed int/float batch before cast(safe=True)
    # can inspect it. Refuse integer precision loss at that first conversion.
    if any(type(value) is float for value in values) and any(
        type(value) is int and (not math.isfinite(float(value)) or float(value) != value)
        for value in values
    ):
        raise SqlStreamError("sql_result_schema_lossy")
    return pa.array(values)


def _merge_schema(previous, current):
    if previous is None:
        return current
    for left, right in zip(previous, current):
        # Arrow considers decimal -> double a safe cast, even when cents or
        # large integral digits are lost. Preserve decimal source precision.
        if (pa.types.is_decimal(left.type) and pa.types.is_floating(right.type)) or (
            pa.types.is_floating(left.type) and pa.types.is_decimal(right.type)
        ):
            raise SqlStreamError("sql_result_schema_lossy")
    return pa.unify_schemas([previous, current], promote_options="permissive")


def stream_query_to_parquet(
    connection,
    backend: str,
    query: str,
    destination: str | Path,
    *,
    timeout_seconds: float = 300.0,
    max_rows: int | None = None,
    batch_rows: int = DEFAULT_BATCH_ROWS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_batch_bytes: int = DEFAULT_MAX_BATCH_BYTES,
) -> SqlStreamResult:
    """Write every row or fail, retaining an existing destination on failure.

    ``max_bytes`` bounds both logical Arrow bytes and peak staged file bytes;
    ``max_batch_bytes`` checks each decoded batch. A driver can still allocate
    a single oversized cell before it is inspected. Driver buffering, process
    limits and downstream dataset profiling remain separate resource layers.
    """
    _positive_int(batch_rows, "batch_rows", upper=65536)
    _positive_int(max_bytes, "max_bytes")
    _positive_int(max_batch_bytes, "max_batch_bytes")
    if max_rows is not None:
        _positive_int(max_rows, "max_rows")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive and finite")
    sql = validate_single_select(query, backend=backend).rstrip().removesuffix(";")
    destination = Path(destination)
    # No destination file is opened until the result is complete.
    destination.parent.mkdir(parents=True, exist_ok=True)
    cancel = _interrupt(connection, backend)
    if backend in {"oracle", "hive"}:
        connection.timeout_seconds = timeout_seconds
    deadline = time.monotonic() + timeout_seconds
    timed_out = threading.Event()

    def expire():
        timed_out.set()
        try:
            cancel()
        except Exception:
            # The main path reports the deadline independently of cancellation.
            pass

    def check_time():
        if timed_out.is_set() or time.monotonic() >= deadline:
            raise SqlQueryTimeoutError(timeout_seconds=timeout_seconds)

    def check_bytes(actual, limit, reason):
        if actual > limit:
            raise DatasetTooLargeError(reason=reason, limit=limit, actual=actual)

    timer = threading.Timer(timeout_seconds, expire)
    timer.daemon = True
    cursor = None
    close_cursor = False
    timer.start()
    try:
        with tempfile.TemporaryDirectory(prefix=".sql-stream-", dir=destination.parent) as staging:
            staging = Path(staging)
            cursor, close_cursor = _cursor(connection, backend, batch_rows)
            cursor.execute(sql)
            check_time()
            # psycopg2 named cursors only receive result metadata after their
            # first FETCH, including when that FETCH returns zero rows.
            rows = cursor.fetchmany(batch_rows)
            check_time()
            columns = tuple(str(row[0]) for row in (cursor.description or ()))
            if not columns or len(set(columns)) != len(columns):
                raise SqlStreamError("sql_result_columns_invalid")
            count = batches = logical_bytes = fragment_bytes = 0
            schema = None
            while True:
                check_time()
                if not rows:
                    break
                if len(rows) > batch_rows or any(len(row) != len(columns) for row in rows):
                    raise SqlStreamError("sql_cursor_batch_invalid")
                count += len(rows)
                if max_rows is not None and count > max_rows:
                    raise DatasetTooLargeError(reason="SQL 查询结果行数超过显式预算", limit=max_rows, actual=count, unit="rows")
                try:
                    table = pa.Table.from_arrays([_array(values) for values in zip(*rows)], names=columns)
                    schema = _merge_schema(schema, table.schema)
                except (pa.ArrowException, TypeError, ValueError, OverflowError):
                    raise SqlStreamError("sql_result_schema_incompatible") from None
                del rows
                check_bytes(table.nbytes, max_batch_bytes, "SQL 单批数据超过字节预算")
                logical_bytes += table.nbytes
                check_bytes(logical_bytes, max_bytes, "SQL 结果超过字节预算")
                fragment = staging / f"{batches:09d}.parquet"
                pq.write_table(table, fragment, compression="snappy")
                del table
                batches += 1
                fragment_bytes += fragment.stat().st_size
                check_bytes(fragment_bytes, max_bytes, "SQL 临时文件超过字节预算")
                rows = cursor.fetchmany(batch_rows)
                check_time()
            check_time()
            schema = schema if schema is not None else pa.schema([(name, pa.null()) for name in columns])
            complete = staging / "complete.parquet"
            with pq.ParquetWriter(complete, schema, compression="snappy") as writer:
                for number in range(batches):
                    fragment = staging / f"{number:09d}.parquet"
                    with pq.ParquetFile(fragment) as reader:
                        for batch in reader.iter_batches(batch_size=batch_rows):
                            check_time()
                            try:
                                table = pa.Table.from_batches([batch]).cast(schema, safe=True)
                            except (pa.ArrowException, ValueError, OverflowError):
                                raise SqlStreamError("sql_result_schema_lossy") from None
                            check_bytes(table.nbytes, max_batch_bytes, "SQL 单批数据超过字节预算")
                            writer.write_table(table)
                            check_bytes(fragment_bytes + complete.stat().st_size, max_bytes, "SQL 临时文件超过字节预算")
                    fragment_bytes -= fragment.stat().st_size
                    fragment.unlink()
            check_time()
            size = complete.stat().st_size
            check_bytes(size, max_bytes, "SQL 结果文件超过字节预算")
            # Destination belongs to the caller's staging UoW; replacement is
            # atomic and only performed for a fully closed Parquet file.
            os.replace(complete, destination)
            return SqlStreamResult(destination, count, columns, batches, size)
    except (SqlStreamError, DatasetTooLargeError, SqlQueryTimeoutError, UnsupportedSqlBackendError):
        raise
    except Exception:
        check_time()
        raise SqlStreamError("sql_stream_failed") from None
    finally:
        timer.cancel()
        if close_cursor and cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass


__all__ = ["SqlStreamError", "SqlStreamResult", "stream_query_to_parquet"]
