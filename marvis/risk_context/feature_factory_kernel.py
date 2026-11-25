"""Disk-backed detail aggregation over private, authenticated input snapshots.

This is a calculation primitive, not a dataset authorization or publication API.
Only the service may authenticate inputs and register the resulting artifact.
"""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import os
from pathlib import Path
import tempfile
import threading
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from marvis.risk_context.feature_factory_contracts import STATISTICS
from marvis.risk_context.feature_factory_inputs import FeatureInputError, exact_amount, normalize_input, timestamp_us


DAY_US = 86_400_000_000


@dataclass(frozen=True)
class FactoryBudget:
    batch_rows: int = 8192
    memory_mb: int = 256
    temporary_bytes: int = 4 * 1024**3
    output_bytes: int = 4 * 1024**3
    max_columns: int = 2048
    timeout_seconds: float = 300

    def __post_init__(self):
        for value, lower, upper in (
            (self.batch_rows, 1, 65536), (self.memory_mb, 32, 16384),
            (self.temporary_bytes, 65536, 1024**4), (self.output_bytes, 1, 1024**4),
            (self.max_columns, 1, 16384),
        ):
            if type(value) is not int or not lower <= value <= upper:
                raise ValueError("invalid feature resource budget")
        if type(self.timeout_seconds) not in (int, float) or not 0 < self.timeout_seconds < float("inf"):
            raise ValueError("invalid feature time budget")


@dataclass(frozen=True)
class FactoryResult:
    observation_rows: int
    detail_rows: int
    output_bytes: int
    content_hash: str
    status_counts: dict
    availability_mode: str = "retrospective_declared"
    historical_platform_visibility: str = "unverified"


class _BudgetWatch:
    """Cooperative cancellation, including while a native query is running.

    Disk is sampled; a native write may briefly exceed the budget before abort.
    DuckDB's buffer limit is not a process RSS limit. No partial file is returned.
    """

    def __init__(self, folder, budget):
        self.folder, self.budget = folder, budget
        self.deadline = time.monotonic() + budget.timeout_seconds
        self.error = None
        self.connection = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True)

    def inspect(self):
        if time.monotonic() >= self.deadline:
            self.error = "feature_factory_timeout"
        total = 0
        for path in self.folder.rglob("*"):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except FileNotFoundError:
                pass  # DuckDB and normalization clean temporary files concurrently.
        if total > self.budget.temporary_bytes:
            self.error = self.error or "feature_factory_disk_budget"
        output = self.folder / "output.parquet"
        if output.exists() and output.stat().st_size > self.budget.output_bytes:
            self.error = self.error or "feature_factory_output_budget"

    def check(self):
        self.inspect()
        if self.error:
            raise FeatureInputError(self.error)

    def _watch(self):
        while not self.stop.wait(0.05):
            self.inspect()
            if self.error and self.connection is not None:
                self.connection.interrupt()

    def close(self):
        self.stop.set()
        self.thread.join()


def _literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def _aggregate_query(folder, windows):
    # All identifiers and expressions are platform-owned. Only private paths and
    # validated integer window sizes enter SQL; source column names never do.
    expressions = ["o.ordinal", "o.at"]
    for days in windows:
        width = days * DAY_US
        current = f"d.at > o.at - {width}"
        previous = f"d.at <= o.at - {width} AND d.at > o.at - {2 * width}"
        for name, expression, condition in (
            ("count", "count(d.id)", current),
            ("sum", "sum(d.amount)", current),
            ("max", "max(d.amount)", current),
            ("latest", "max(d.at)", current),
            ("distinct", "count(DISTINCT d.distinct_value)", current),
            ("missing_amount", "count(d.id)", f"{current} AND d.amount IS NULL"),
            ("missing_distinct", "count(d.id)", f"{current} AND d.distinct_value IS NULL"),
            ("previous", "count(d.id)", previous),
        ):
            expressions.append(f"{expression} FILTER (WHERE {condition}) AS {name}_{days}")
    return f"""SELECT {', '.join(expressions)}
        FROM read_parquet({_literal(folder / 'observations.parquet')}) o
        LEFT JOIN read_parquet({_literal(folder / 'details.parquet')}) d
          ON d.entity = o.entity AND d.at <= o.at AND d.known_at <= o.at
          AND d.at > o.at - {2 * max(windows) * DAY_US}
        GROUP BY o.ordinal, o.at ORDER BY o.ordinal"""


def _feature_schema(contract):
    types = {"count": pa.int64(), "distinct_count": pa.int64(),
             "amount_sum": pa.decimal128(38, contract.amount_scale),
             "amount_max": pa.decimal128(38, contract.amount_scale)}
    return pa.schema([(f"{contract.prefix}__{stat}_{days}d{suffix}",
                       pa.string() if suffix else types.get(stat, pa.float64()))
                      for days in contract.windows_days for stat in STATISTICS
                      for suffix in ("", "__status")])


def _features(row, contract, coverage):
    result = {}
    start, end = coverage
    at = row["at"]
    largest = max(contract.windows_days)

    def covered(days):
        return start <= at - days * DAY_US and end >= at

    for days in contract.windows_days:
        count = row[f"count_{days}"]
        for statistic in STATISTICS:
            name = f"{contract.prefix}__{statistic}_{days}d"
            value, status = None, "ok"
            required = 2 * days if statistic == "count_growth" else largest if statistic == "count_share" else days
            if not covered(required):
                status = "insufficient_coverage"
            elif statistic == "count":
                value = count
            elif statistic in ("amount_sum", "amount_max"):
                if row[f"missing_amount_{days}"]:
                    status = "missing_amount"
                elif not count:
                    value, status = (Decimal(0), "ok") if statistic == "amount_sum" else (None, "no_events")
                else:
                    value = exact_amount(row[f"{'sum' if statistic == 'amount_sum' else 'max'}_{days}"], contract.amount_scale)
            elif statistic == "distinct_count":
                if row[f"missing_distinct_{days}"]:
                    status = "missing_distinct"
                else:
                    value = row[f"distinct_{days}"]
            elif statistic == "recency_days":
                if not count:
                    status = "no_events"
                else:
                    value = (at - row[f"latest_{days}"]) / DAY_US
            else:
                denominator = row[f"previous_{days}" if statistic == "count_growth" else f"count_{largest}"]
                if denominator == 0:
                    status = "zero_denominator"
                else:
                    value = count / denominator - (1 if statistic == "count_growth" else 0)
            result[name], result[name + "__status"] = value, status
    return result


def _write_output(observations, folder, contract, budget, watch):
    schema = _feature_schema(contract)
    counts = {field.name: Counter() for field in schema if field.name.endswith("__status")}
    coverage = tuple(timestamp_us(value, contract.timezone) for value in (contract.coverage_start, contract.coverage_end))
    ordinal = 0
    with pq.ParquetFile(observations) as source, pq.ParquetFile(folder / "aggregates.parquet") as aggregates:
        source_schema = source.schema_arrow
        if set(name.casefold() for name in source_schema.names) & set(name.casefold() for name in schema.names):
            raise FeatureInputError("feature_output_column_collision")
        output_schema = pa.schema(list(source_schema) + list(schema), metadata=source_schema.metadata)
        feature_batches = iter(aggregates.iter_batches(batch_size=budget.batch_rows))
        with pq.ParquetWriter(folder / "output.parquet", output_schema) as writer:
            for batch in source.iter_batches(batch_size=budget.batch_rows):
                watch.check()
                if batch.nbytes > min(budget.temporary_bytes, 64 * 1024**2):
                    raise FeatureInputError("feature_output_batch_budget")
                aggregate_batch = next(feature_batches, None)
                if aggregate_batch is None or batch.num_rows != aggregate_batch.num_rows:
                    raise FeatureInputError("feature_observation_alignment_failed")
                values = []
                for row in aggregate_batch.to_pylist():
                    if row["ordinal"] != ordinal:
                        raise FeatureInputError("feature_observation_alignment_failed")
                    ordinal += 1
                    item = _features(row, contract, coverage)
                    for name, counter in counts.items():
                        counter[item[name]] += 1
                    values.append(item)
                features = pa.Table.from_pylist(values, schema=schema)
                combined = pa.Table.from_arrays(list(batch.columns) + list(features.columns), schema=output_schema)
                writer.write_table(combined)
                watch.check()
            if next(feature_batches, None) is not None:
                raise FeatureInputError("feature_observation_alignment_failed")
    return ordinal, {name: dict(counter) for name, counter in counts.items()}


def build_feature_table(observations, details, destination, contract, *, budget=None):
    """Return the complete wide Parquet or preserve the previous destination.

    Caller must keep both private snapshots immutable throughout this call.
    Every original observation column and its physical row order is retained.
    """
    budget = budget or FactoryBudget()
    observations, details, destination = map(Path, (observations, details, destination))
    if destination.resolve() in (observations.resolve(), details.resolve()):
        raise ValueError("feature output must differ from inputs")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with pq.ParquetFile(observations) as reader:
            names = reader.schema_arrow.names
            if len(names) + len(contract.output_columns()) > budget.max_columns:
                raise FeatureInputError("feature_output_column_budget")
            if set(name.casefold() for name in names) & set(name.casefold() for name in contract.output_columns()):
                raise FeatureInputError("feature_output_column_collision")
    except (pa.ArrowException, OSError):
        raise FeatureInputError("feature_factory_input_unreadable") from None
    with tempfile.TemporaryDirectory(prefix=".feature-factory-", dir=destination.parent) as temporary:
        folder = Path(temporary)
        watch = _BudgetWatch(folder, budget)
        watch.thread.start()
        connection = None
        try:
            normalized = []
            for source, name, is_detail in ((observations, "observations", False), (details, "details", True)):
                watch.check()
                normalized.append(normalize_input(
                    source, folder / f"{name}.parquet", contract, detail=is_detail,
                    batch_rows=budget.batch_rows, max_bytes=budget.temporary_bytes,
                    timeout_seconds=max(0.001, watch.deadline - time.monotonic()),
                ))
            if all(item.entity_kind for item in normalized) and normalized[0].entity_kind != normalized[1].entity_kind:
                raise FeatureInputError("feature_entity_type_mismatch")
            watch.check()
            connection = duckdb.connect(":memory:", config={"autoload_known_extensions": False, "autoinstall_known_extensions": False})
            watch.connection = connection
            connection.execute(f"SET memory_limit='{budget.memory_mb}MB'")
            connection.execute("SET threads=2")
            connection.execute(f"SET temp_directory={_literal(folder / 'spill')}")
            connection.execute(f"SET max_temp_directory_size='{budget.temporary_bytes}B'")
            query = _aggregate_query(folder, contract.windows_days)
            connection.execute(f"COPY ({query}) TO {_literal(folder / 'aggregates.parquet')} (FORMAT PARQUET)")
            watch.check()
            rows, status_counts = _write_output(observations, folder, contract, budget, watch)
            if rows != normalized[0].rows:
                raise FeatureInputError("feature_observation_alignment_failed")
            digest = hashlib.sha256()
            with (folder / "output.parquet").open("rb") as handle:
                while block := handle.read(1024**2):
                    digest.update(block)
                    watch.check()
            size = (folder / "output.parquet").stat().st_size
            watch.check()
            result = FactoryResult(rows, normalized[1].rows, size, digest.hexdigest(), status_counts)
        except (duckdb.Error, pa.ArrowException, OSError):
            watch.check()
            raise FeatureInputError("feature_factory_materialization_failed") from None
        finally:
            watch.close()
            if connection is not None:
                connection.close()
        watch.check()
        try:
            os.replace(folder / "output.parquet", destination)
        except OSError:
            raise FeatureInputError("feature_factory_output_unwritable") from None
    return result
