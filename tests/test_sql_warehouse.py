"""Warehouse contracts at actual compiler/cursor/Parquet boundaries; no real DB."""

from contextlib import nullcontext
from dataclasses import replace
from decimal import Decimal
import json
import logging
import sys
import threading
from types import SimpleNamespace

import pyarrow.parquet as pq
import pytest

from marvis.data.sql_ingest import SqlSourceSpec, read_only_connect, resolve_source_spec, validate_single_select
from marvis.data.sql_query import SqlQueryError, compile_select, parse_manual_select
from marvis.data.sql_stream import stream_query_to_parquet
from marvis.data.sql_warehouse import SqlWarehouseError, validate_warehouse_spec


def oracle_spec(**changes):
    return replace(SqlSourceSpec(backend="oracle", user="reader", password="synthetic-only",
                                dsn="db.invalid/service", allowed_tables=("risk.loans",)), **changes)


def hive_spec(**changes):
    return replace(SqlSourceSpec(backend="hive", user="reader", password="synthetic-only",
                                auth="basic", https_url="https://db.invalid/cliservice/",
                                read_only_account=True, allowed_tables=("risk.loans",)), **changes)


class FakeCursor:
    def __init__(self, owner):
        self.owner = owner
        self.rows = []
        self.arraysize = 1
        self.closed = False
        self.description = None

    def execute(self, query, parameters=None, *, async_=False):
        self.owner.queries.append((query, parameters, async_))
        logging.getLogger("pyhive.hive").debug("driver-query %s", query)
        if "ALL_TAB_COLUMNS" in query:
            self.rows = [("ID", "NUMBER"), ("NOTE", "VARCHAR2")]
            self.description = [("COLUMN_NAME",), ("DATA_TYPE",)]
        elif query.startswith("DESCRIBE"):
            self.rows = [("id", "bigint", ""), ("note", "string", ""),
                         ("# Partition Information", "", ""), ("# col_name", "data_type", "comment"),
                         ("id", "bigint", "")]
            self.description = [("col_name",), ("data_type",), ("comment",)]
        elif query.startswith("SELECT"):
            self.rows = [(Decimal("100000000000000000000.12"), "甲;O'Reilly\\值"), (None, "乙")]
            self.description = [("ID" if self.owner.backend == "oracle" else "id",),
                                ("NOTE" if self.owner.backend == "oracle" else "note",)]
        return self

    def fetchmany(self, count):
        self.owner.batch_sizes.append(count)
        rows, self.rows = self.rows[:count], self.rows[count:]
        return rows

    def poll(self):
        return SimpleNamespace(operationState=1 if self.owner.running else 2)

    def var(self, kind, **kwargs):
        return kind, kwargs

    def cancel(self):
        self.owner.cancel_threads.append(threading.get_ident())

    def close(self):
        self.closed = True


class FakeConnection:
    thin = True

    def __init__(self, backend):
        self.backend = backend
        self.queries, self.cursors, self.batch_sizes, self.cancel_threads = [], [], [], []
        self.closed = self.running = False

    def cursor(self):
        cursor = FakeCursor(self)
        self.cursors.append(cursor)
        return cursor

    def cancel(self):
        self.cancel_threads.append(threading.get_ident())

    def close(self):
        self.closed = True


@pytest.fixture
def drivers(monkeypatch):
    oracle, hive = FakeConnection("oracle"), FakeConnection("hive")
    options = {}
    def connect_oracle(**kwargs):
        options["oracle"] = kwargs
        return oracle
    def connect_hive(**kwargs):
        options["hive"] = kwargs
        return hive
    driver = SimpleNamespace(connect=connect_oracle, is_thin_mode=lambda: True)
    for name in ("NUMBER", "VARCHAR", "NVARCHAR", "CHAR", "NCHAR", "BINARY_DOUBLE", "BINARY_FLOAT",
                 "DATE", "TIMESTAMP", "TIMESTAMP_LTZ", "TIMESTAMP_TZ", "RAW", "BLOB"):
        setattr(driver, "DB_TYPE_" + name, name)
    monkeypatch.setitem(sys.modules, "oracledb", driver)
    monkeypatch.setitem(sys.modules, "pyhive", SimpleNamespace(hive=SimpleNamespace(Connection=connect_hive)))
    states = SimpleNamespace(INITIALIZED_STATE=0, RUNNING_STATE=1, FINISHED_STATE=2, PENDING_STATE=7)
    monkeypatch.setitem(sys.modules, "TCLIService.ttypes", SimpleNamespace(TOperationState=states))
    monkeypatch.setattr("marvis.data.sql_hive_transport.HiveHTTPTransport", lambda *_args: SimpleNamespace(
        close=lambda: None, cleanup_rpc=nullcontext))
    return oracle, hive, driver, options


@pytest.mark.parametrize("backend", ["oracle", "hive"])
def test_connector_discovery_compiled_query_and_exact_decimal_stream(drivers, tmp_path, backend, caplog):
    caplog.set_level(logging.DEBUG, logger="pyhive.hive")
    spec = oracle_spec() if backend == "oracle" else hive_spec()
    connection = read_only_connect(spec)
    raw = drivers[0 if backend == "oracle" else 1]
    try:
        assert len(connection.tables) == 1
        table = connection.tables[0]
        assert [row["name"] for row in table["columns"]] == (["ID", "NOTE"] if backend == "oracle" else ["id", "note"])
        query = compile_select({"table": table["table"], "select": [{"column": "*"}], "limit": 5000000},
                               connection.tables, max_rows=None, backend=backend)
        result = stream_query_to_parquet(connection, backend, query, tmp_path / "out.parquet", batch_rows=2)
        values = pq.read_table(result.path).to_pydict()
        assert next(iter(values.values())) == [Decimal("100000000000000000000.12"), None]
        assert result.row_count == 2
        assert raw.cursors[-1].arraysize == 2 and raw.cursors[-1].closed
        if backend == "oracle":
            assert raw.queries[0][0] == "SET TRANSACTION READ ONLY"
            assert raw.queries[1][1] == {"owner": "RISK", "table_name": "LOANS"}
            assert raw.call_timeout == 300000 and raw.cursors[-1].prefetchrows == 2  # follows the 300 s stream budget
            assert "FETCH FIRST 5000000 ROWS ONLY" in query
            cursor = connection.cursor()
            assert cursor.raw.outputtypehandler(cursor.raw, SimpleNamespace(type_code="NUMBER"))[0] is Decimal
            with pytest.raises(SqlWarehouseError):
                cursor.raw.outputtypehandler(cursor.raw, SimpleNamespace(type_code="BLOB"))
        else:
            assert all(async_ for _, _, async_ in raw.queries)
            assert "password" not in drivers[3]["hive"] and "host" not in drivers[3]["hive"]
            assert not caplog.text
        before = len(raw.queries)
        cursor = connection.cursor()
        for query in ("DELETE FROM loans", "SELECT * FROM other.loans", "SELECT * INTO stolen FROM risk.loans"):
            with pytest.raises(SqlQueryError):
                cursor.execute(query)
        assert len(raw.queries) == before
    finally:
        connection.close()
    assert raw.closed


@pytest.mark.parametrize("changes", [
    {"auth": "kerberos"}, {"read_only_account": False}, {"read_only_account": 1},
    {"https_url": "http://db.invalid/path"}, {"https_url": "https://user:secret@db.invalid/path"},
    {"https_url": "https://db.invalid/path?token=x"}, {"https_url": "https://db.invalid/"},
    {"allowed_tables": []}, {"allowed_tables": ["risk.loans;drop table x"]},
    {"allowed_tables": ["risk.loans", "RISK.LOANS"]}, {"password": None},
])
def test_hive_unsupported_configuration_is_rejected(changes):
    with pytest.raises(SqlWarehouseError) as error:
        validate_warehouse_spec(hive_spec(**changes))
    assert "secret" not in str(error.value)


def test_hive_cancellation_uses_owning_thread(drivers):
    connection = read_only_connect(hive_spec())
    raw = drivers[1]
    raw.running = True
    cursor = connection.cursor()
    owner = threading.get_ident()
    timer = threading.Timer(.02, connection.cancel)
    timer.start()
    try:
        with pytest.raises(SqlWarehouseError):
            cursor.execute("SELECT * FROM risk.loans")
        assert raw.cancel_threads == [owner]
    finally:
        timer.join()
        cursor.close()
        connection.close()


@pytest.mark.parametrize("backend", ["hive", "oracle"])
def test_dialect_roundtrip_preserves_values_and_denies_other_functions(backend):
    tables = [{"table": "risk.loans", "namespace": "risk", "relation": "loans", "columns": [{"name": "note"}]}]
    value = "O'Reilly;\\中文\n\t"
    spec = {"table": "risk.loans", "select": [{"column": "note"}],
            "filters": [{"column": "note", "op": "=", "value": value}], "limit": 1500001}
    sql = compile_select(spec, tables, max_rows=None, backend=backend)
    assert validate_single_select(sql, backend=backend) == sql
    assert parse_manual_select(sql, tables, max_rows=None, backend=backend) == spec
    with pytest.raises(SqlQueryError):
        parse_manual_select("SELECT evil(note) FROM risk.loans", tables, backend=backend)
    if backend == "oracle":
        spec["filters"][0]["value"] = True
        with pytest.raises(SqlQueryError, match="单表 SELECT"):
            compile_select(spec, tables, max_rows=None, backend=backend)


def test_password_environment_rotation_invalidates_source_fingerprint(monkeypatch, tmp_path):
    from marvis.data.sql_sources import resolve_sql_source, source_identity
    from marvis.settings import build_settings
    settings = build_settings(tmp_path / "workspace")
    config = {"source": {"backend": "oracle", "user": "reader", "dsn": "private-host/service",
                         "password_env": "MARVIS_TEST_WAREHOUSE_PASSWORD", "allowed_tables": ["risk.loans"]}}
    (settings.workspace / "sql_sources.json").write_text(json.dumps(config))
    monkeypatch.setattr("marvis.data.sql_sources.read_source_schema", lambda spec: [
        {"table": "RISK.LOANS", "namespace": "RISK", "relation": "LOANS", "columns": [{"name": "ID", "dtype": "number"}]}])
    monkeypatch.setenv("MARVIS_TEST_WAREHOUSE_PASSWORD", "first-private-value")
    first = resolve_sql_source(settings, source_identity("source"), "maker", secret=b"synthetic-key")
    monkeypatch.setenv("MARVIS_TEST_WAREHOUSE_PASSWORD", "second-private-value")
    second = resolve_sql_source(settings, source_identity("source"), "maker", secret=b"synthetic-key")
    assert first.source_fingerprint != second.source_fingerprint
    assert first.schema_hash == second.schema_hash
    public = json.dumps(second.public())
    assert all(secret not in public for secret in ("private-host", "second-private-value", "MARVIS_TEST_WAREHOUSE_PASSWORD"))
    with pytest.raises(Exception):
        resolve_source_spec(replace(oracle_spec(), password_env="MARVIS_TEST_WAREHOUSE_PASSWORD"))


@pytest.mark.parametrize("backend", ["oracle", "hive"])
def test_task_http_proposal_import_and_idempotent_reopen(drivers, monkeypatch, tmp_path, backend):
    from dataclasses import asdict
    from tests.test_sql_product import _confirm, _proposal, _runtime
    client, settings, task, _ = _runtime(tmp_path)
    connections = []
    def connect(**kwargs):
        raw = FakeConnection(backend)
        connections.append(raw)
        return raw
    if backend == "oracle":
        monkeypatch.setattr(drivers[2], "connect", connect)
    else:
        monkeypatch.setattr(sys.modules["pyhive"].hive, "Connection", connect)
    spec = oracle_spec() if backend == "oracle" else hive_spec()
    config = {key: value for key, value in asdict(spec).items() if value is not None}
    (settings.workspace / "sql_sources.json").write_text(json.dumps({"business source": config}))
    query = 'SELECT "ID", "NOTE" FROM "RISK"."LOANS" LIMIT 1500001' if backend == "oracle" else "SELECT id, note FROM risk.loans LIMIT 1500001"
    proposal = _proposal(client, task, query=query)
    assert proposal["max_rows"] is None and proposal["max_bytes"] == 4 * 1024**3
    assert proposal["read_only_assurance"] == ("declared_account" if backend == "hive" else "database_connection")
    imported = _confirm(client, task, proposal)
    assert imported.status_code == 200, imported.text
    assert imported.json()["evidence"]["row_count"] == 2
    assert _confirm(client, task, proposal).json()["replayed"] is True
    queries = [query for raw in connections for query, _, _ in raw.queries
               if query.startswith("SELECT") and "ALL_TAB_COLUMNS" not in query]
    assert len(queries) == 1
    assert all(raw.closed for raw in connections)
    assert spec.password not in imported.text and spec.password not in json.dumps(proposal)


def test_oracle_round_trip_timeout_follows_the_query_budget():
    from types import SimpleNamespace
    from marvis.data.sql_warehouse import _WarehouseConnection

    raw = SimpleNamespace(call_timeout=30000)
    connection = _WarehouseConnection(raw, SimpleNamespace(backend="oracle"))
    connection.timeout_seconds = 300
    assert raw.call_timeout == 300000 and connection.timeout_seconds == 300
    hive = SimpleNamespace(call_timeout=None)
    _WarehouseConnection(hive, SimpleNamespace(backend="hive")).timeout_seconds = 300
    assert hive.call_timeout is None


def test_lease_timestamps_sort_by_time_within_one_second():
    from datetime import UTC, datetime
    from marvis.operations.repository import _iso_z

    whole = _iso_z(datetime(2026, 11, 26, 10, 0, 0, tzinfo=UTC))
    half = _iso_z(datetime(2026, 11, 26, 10, 0, 0, 500000, tzinfo=UTC))
    assert whole < half and len(whole) == len(half)
