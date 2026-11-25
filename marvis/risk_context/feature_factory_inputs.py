"""Bounded typed inputs for the batch factory, not an authentication boundary.

Callers must supply authenticated private snapshots. This module validates and
normalizes them; it never registers datasets or claims historical visibility.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

import pyarrow as pa
import pyarrow.parquet as pq

from marvis.risk_context.feature_factory_contracts import parse_timestamp


class FeatureInputError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)  # Never include identifiers or source values.


@dataclass(frozen=True)
class NormalizedInput:
    rows: int
    entity_kind: str | None
    missing_amount: int
    missing_distinct: int


def typed_identity(value):
    if type(value) is str and value:
        encoded = value.encode("utf-8")
        kind = "string"
    elif type(value) is int:
        encoded = str(value).encode("ascii")
        kind = "integer"
    else:
        raise FeatureInputError("feature_identity_type_invalid")
    if len(encoded) > 4096:
        raise FeatureInputError("feature_identity_too_large")
    return kind, (b"s:" if kind == "string" else b"i:") + encoded


def exact_amount(value, scale):
    if value is None:
        return None
    if type(value) not in {int, Decimal}:
        raise FeatureInputError("feature_amount_requires_exact_numeric")
    decimal = Decimal(value)
    if not decimal.is_finite():
        raise FeatureInputError("feature_amount_not_finite")
    sign, digits, exponent = decimal.as_tuple()
    coefficient = int("".join(map(str, digits)))
    shift = exponent + scale
    if shift >= 0:
        if coefficient and len(str(coefficient)) + shift > 38:
            raise FeatureInputError("feature_amount_precision_exceeded")
        coefficient = coefficient * 10 ** shift if coefficient else 0
    else:
        # Avoid allocating enormous powers for hostile Decimal exponents.
        if -shift > len(digits):
            if coefficient:
                raise FeatureInputError("feature_amount_scale_mismatch")
            coefficient = 0
        else:
            divisor = 10 ** (-shift)
            coefficient, remainder = divmod(coefficient, divisor)
            if remainder:
                raise FeatureInputError("feature_amount_scale_mismatch")
    if len(str(coefficient)) > 38:
        raise FeatureInputError("feature_amount_precision_exceeded")
    return Decimal((sign, tuple(map(int, str(coefficient))), -scale))


def timestamp_us(value, zone):
    try:
        fraction = re.search(r"[.,](\d+)", value) if isinstance(value, str) else None
        if fraction and any(char != "0" for char in fraction.group(1)[6:]):
            raise ValueError("submicrosecond timestamp")
        if getattr(value, "nanosecond", 0):
            raise ValueError("submicrosecond timestamp")
        instant = parse_timestamp(value, zone)
        delta = instant - datetime(1970, 1, 1, tzinfo=UTC)
        return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    except (TypeError, ValueError, OverflowError):
        raise FeatureInputError("feature_timestamp_invalid") from None


def normalize_input(source, destination, contract, *, detail, batch_rows=8192,
                    max_bytes=4 * 1024**3, timeout_seconds=300):
    """Produce typed Parquet in source row order, or leave destination intact.

    Unique IDs use a disk index rather than an unbounded Python set. Budgets
    apply to staging files and decoded Arrow batches, not the whole process.
    A single oversized cell may be allocated by the reader before inspection.
    """
    if type(batch_rows) is not int or not 1 <= batch_rows <= 65536:
        raise ValueError("invalid batch_rows")
    if type(max_bytes) is not int or max_bytes < 65536:
        raise ValueError("invalid max_bytes")
    if type(timeout_seconds) not in {float, int} or not 0 < timeout_seconds < float("inf"):
        raise ValueError("invalid timeout_seconds")
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("input and output must differ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    columns = contract.detail if detail else contract.observation
    mapping = columns.model_dump()
    schema = pa.schema([("ordinal", pa.int64()), ("id", pa.binary()), ("entity", pa.binary()),
                        ("at", pa.int64())] + ([
                            ("known_at", pa.int64()), ("amount", pa.decimal128(38, contract.amount_scale)),
                            ("distinct_value", pa.binary())] if detail else []))
    deadline = time.monotonic() + timeout_seconds
    count = missing_amount = missing_distinct = 0
    entity_kind = None
    with tempfile.TemporaryDirectory(prefix=".feature-input-", dir=destination.parent) as folder:
        folder = Path(folder)
        def budget():
            if time.monotonic() >= deadline:
                raise FeatureInputError("feature_input_timeout")
            if sum(p.stat().st_size for p in folder.iterdir() if p.is_file()) > max_bytes:
                raise FeatureInputError("feature_input_disk_budget")
        index = sqlite3.connect(folder / "identity.sqlite")
        try:
            index.execute("PRAGMA cache_size=-4096")
            index.execute("PRAGMA temp_store=FILE")
            index.execute(f"PRAGMA max_page_count={max_bytes // 4096}")
            index.execute("CREATE TABLE ids (id BLOB PRIMARY KEY) WITHOUT ROWID")
            with pq.ParquetFile(source) as reader, pq.ParquetWriter(folder / "normalized.parquet", schema) as writer:
                if len(reader.schema_arrow.names) != len(set(reader.schema_arrow.names)) or not set(mapping.values()) <= set(reader.schema_arrow.names):
                    raise FeatureInputError("feature_input_columns_invalid")
                for batch in reader.iter_batches(batch_size=batch_rows, columns=list(dict.fromkeys(mapping.values()))):
                    budget()
                    if batch.nbytes > min(max_bytes, 64 * 1024**2):
                        raise FeatureInputError("feature_input_batch_budget")
                    normalized = []
                    for row in batch.to_pylist():
                        if time.monotonic() >= deadline:
                            raise FeatureInputError("feature_input_timeout")
                        kind, entity = typed_identity(row[columns.entity])
                        if entity_kind is not None and kind != entity_kind:
                            raise FeatureInputError("feature_entity_type_mixed")
                        entity_kind = kind
                        _, identity = typed_identity(row[columns.event_id if detail else columns.observation_id])
                        try:
                            index.execute("INSERT INTO ids VALUES (?)", (identity,))
                        except sqlite3.IntegrityError:
                            raise FeatureInputError("feature_duplicate_id") from None
                        item = {"ordinal": count, "id": identity, "entity": entity,
                                "at": timestamp_us(row[columns.event_at if detail else columns.observation_at], contract.timezone)}
                        if detail:
                            amount = exact_amount(row[columns.amount], contract.amount_scale)
                            distinct = row[columns.distinct_value]
                            item.update(known_at=timestamp_us(row[columns.known_at], contract.timezone),
                                        amount=amount, distinct_value=None if distinct is None else typed_identity(distinct)[1])
                            missing_amount += amount is None
                            missing_distinct += distinct is None
                        normalized.append(item)
                        count += 1
                    writer.write_table(pa.Table.from_pylist(normalized, schema=schema))
                    index.commit()
                    budget()
            budget()
            os.replace(folder / "normalized.parquet", destination)
        except (pa.ArrowException, sqlite3.DatabaseError):
            raise FeatureInputError("feature_input_materialization_failed") from None
        finally:
            index.close()
    return NormalizedInput(count, entity_kind, missing_amount, missing_distinct)
