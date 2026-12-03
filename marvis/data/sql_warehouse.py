"""Optional Oracle Thin and HiveServer2 HTTPS connectors with bounded schemas.

    Oracle uses a database read-only transaction. Hive's read-only account is
    an explicit administrator declaration, not a transaction guarantee. Both
    execute only the platform's restricted SELECT grammar over listed tables.
"""

import copy
from contextlib import nullcontext
from dataclasses import replace
from decimal import Decimal
import logging
import math
import re
import threading
import time
from urllib.parse import urlsplit

from marvis.data.sql_ingest import MissingSqlDriverError, SqlIngestError
from marvis.data.sql_query import compile_select, parse_manual_select


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
MAX_COLUMNS = 2048
SCHEMA_TIMEOUT_SECONDS = 30.0


class SqlWarehouseError(SqlIngestError):
    def __init__(self, code):
        self.code = code
        super().__init__("SQL 数仓来源不可用，请核对驱动、连接权限及允许的表。")


def validate_warehouse_spec(spec):
    def invalid(code="sql_warehouse_config_invalid"):
        raise SqlWarehouseError(code)

    if spec.backend not in {"oracle", "hive"}:
        invalid()
    if not isinstance(spec.user, str) or not spec.user.strip() or ":" in spec.user:
        invalid()
    if not isinstance(spec.password, str) or not spec.password:
        invalid()
    if spec.path is not None or spec.password_env is not None:
        invalid()
    tables = spec.allowed_tables
    if not isinstance(tables, (list, tuple)) or not 1 <= len(tables) <= 128:
        invalid("sql_warehouse_table_allowlist_required")
    if any(not isinstance(name, str) or len(name.split(".")) != 2
           or any(not _NAME.fullmatch(part) for part in name.split(".")) for name in tables):
        invalid("sql_warehouse_table_name_invalid")
    tables = tuple(name.upper() if spec.backend == "oracle" else name.lower() for name in tables)
    if len(set(tables)) != len(tables):
        invalid("sql_warehouse_duplicate_table")
    if spec.backend == "oracle":
        if spec.auth not in {None, "password"} or spec.https_url is not None or spec.tls_ca_file is not None:
            invalid("sql_oracle_auth_unsupported")
        if spec.read_only_account is not None:
            invalid()
        if spec.dsn:
            if not isinstance(spec.dsn, str) or any(value is not None for value in (spec.host, spec.port, spec.database)):
                invalid()
        elif (not isinstance(spec.host, str) or not spec.host.strip()
              or not isinstance(spec.database, str) or not spec.database.strip()):
            invalid()
        if spec.port is not None and (type(spec.port) is not int or not 1 <= spec.port <= 65535):
            invalid()
        return replace(spec, auth="password", allowed_tables=tables)
    if spec.auth != "basic" or spec.read_only_account is not True:
        invalid("sql_hive_read_only_basic_required")
    if any(value is not None for value in (spec.host, spec.port, spec.dsn)):
        invalid()
    if spec.database is not None and (not isinstance(spec.database, str) or not _NAME.fullmatch(spec.database)):
        invalid()
    try:
        url = urlsplit(spec.https_url)
        valid = (url.scheme == "https" and url.hostname and url.path not in {"", "/"}
                 and url.username is None and url.password is None and not url.query and not url.fragment
                 and (url.port is None or 1 <= url.port <= 65535)
                 and not any(char.isspace() for char in spec.https_url))
    except (TypeError, ValueError, AttributeError):
        valid = False
    if not valid:
        invalid("sql_hive_verified_https_required")
    if spec.tls_ca_file is not None and (not isinstance(spec.tls_ca_file, str) or not spec.tls_ca_file.strip()):
        invalid()
    return replace(spec, allowed_tables=tables)


class _DiscardDriverLog(logging.Filter):
    def filter(self, record):
        return False


def _silence_hive_payload_logs():
    # PyHive logs SQL and Thrift requests, including the session's username.
    # Keep these exact driver loggers filtered for the whole connection life.
    for name in ("pyhive.hive", "pyhive.common", "TCLIService.TCLIService"):
        logger = logging.getLogger(name)
        if not any(isinstance(item, _DiscardDriverLog) for item in logger.filters):
            logger.addFilter(_DiscardDriverLog())


class _WarehouseConnection:
    def __init__(self, raw, spec, *, driver=None, states=None, transport=None, cancelled=None):
        self.raw = raw
        self.spec = spec
        self.driver = driver
        self.states = states
        self.transport = transport
        self.cancelled = cancelled if cancelled is not None else threading.Event()
        self.tables = []
        self._timeout_seconds = 300.0

    @property
    def timeout_seconds(self):
        return self._timeout_seconds

    @timeout_seconds.setter
    def timeout_seconds(self, seconds):
        # Oracle's call_timeout bounds every round trip. Leaving it at the
        # discovery value would fail any query whose first rows take longer
        # than that, well inside the streaming budget the caller set.
        value = float(seconds)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("timeout_seconds must be positive and finite")
        self._timeout_seconds = value
        if self.spec.backend == "oracle":
            self.raw.call_timeout = max(1000, int(value * 1000))

    def cursor(self):
        try:
            cursor = self.raw.cursor()
            if self.spec.backend == "oracle":
                cursor.outputtypehandler = self._oracle_output
            return _WarehouseCursor(cursor, self)
        except Exception:
            raise SqlWarehouseError("sql_warehouse_cursor_failed") from None

    def _oracle_output(self, cursor, metadata):
        if metadata.type_code == self.driver.DB_TYPE_NUMBER:
            return cursor.var(Decimal, arraysize=cursor.arraysize)
        allowed = ("VARCHAR", "NVARCHAR", "CHAR", "NCHAR", "BINARY_DOUBLE", "BINARY_FLOAT",
                   "DATE", "TIMESTAMP", "TIMESTAMP_LTZ", "TIMESTAMP_TZ", "RAW")
        if metadata.type_code not in {getattr(self.driver, "DB_TYPE_" + name) for name in allowed}:
            raise SqlWarehouseError("sql_oracle_column_type_unsupported")
        return None

    def cancel(self):
        self.cancelled.set()
        if self.spec.backend == "oracle":
            self.raw.cancel()

    def close(self):
        try:
            with self.transport.cleanup_rpc() if self.transport is not None else nullcontext():
                self.raw.close()
        except Exception:
            pass
        finally:
            if self.transport is not None:
                try:
                    self.transport.close()
                except Exception:
                    pass


class _WarehouseCursor:
    def __init__(self, raw, connection):
        self.raw = raw
        self.connection = connection
        self._cancel_attempted = False

    def _cancel_hive(self):
        if self.connection.spec.backend == "hive" and not self._cancel_attempted:
            self._cancel_attempted = True
            transport = self.connection.transport
            try:
                with transport.cleanup_rpc() if transport is not None else nullcontext():
                    self.raw.cancel()
            except Exception:
                pass

    @property
    def description(self):
        try:
            return self.raw.description
        except Exception:
            raise SqlWarehouseError("sql_warehouse_metadata_failed") from None

    @property
    def arraysize(self):
        return self.raw.arraysize

    @arraysize.setter
    def arraysize(self, value):
        self.raw.arraysize = value
        if self.connection.spec.backend == "oracle":
            self.raw.prefetchrows = value

    def execute(self, sql):
        backend = self.connection.spec.backend
        spec = parse_manual_select(sql, self.connection.tables, max_rows=None, backend=backend)
        query = compile_select(spec, self.connection.tables, max_rows=None, backend=backend)
        self._start(query, deadline=time.monotonic() + self.connection.timeout_seconds)
        return self

    def _check_cancelled(self):
        if self.connection.cancelled.is_set():
            raise SqlWarehouseError("sql_warehouse_cancelled")

    def _start(self, query, *, deadline, parameters=None):
        self._check_cancelled()
        try:
            if self.connection.spec.backend == "oracle":
                self.raw.execute(query, parameters) if parameters is not None else self.raw.execute(query)
            else:
                self.raw.execute(query, async_=True)
                states = self.connection.states
                running = {states.INITIALIZED_STATE, states.RUNNING_STATE, states.PENDING_STATE}
                while True:
                    self._check_cancelled()
                    if time.monotonic() >= deadline:
                        raise SqlWarehouseError("sql_warehouse_deadline")
                    state = self.raw.poll().operationState
                    if state == states.FINISHED_STATE:
                        break
                    if state not in running:
                        raise SqlWarehouseError("sql_hive_operation_failed")
                    self.connection.cancelled.wait(.05)
            self._check_cancelled()
        except Exception:
            # Only the owning thread touches Hive's Thrift client. A timer
            # merely sets an event; do not race CancelOperation with GetStatus.
            self._cancel_hive()
            raise SqlWarehouseError("sql_warehouse_query_failed") from None

    def fetchmany(self, size):
        self._check_cancelled()
        try:
            result = self.raw.fetchmany(size)
            self._check_cancelled()
            return result
        except Exception:
            raise SqlWarehouseError("sql_warehouse_fetch_failed") from None

    def close(self):
        if self.connection.cancelled.is_set():
            self._cancel_hive()
        try:
            transport = self.connection.transport
            with transport.cleanup_rpc() if transport is not None else nullcontext():
                self.raw.close()
        except Exception:
            pass


def _discover_tables(connection):
    tables, count = [], 0
    deadline = time.monotonic() + SCHEMA_TIMEOUT_SECONDS
    for name in connection.spec.allowed_tables:
        if time.monotonic() >= deadline:
            raise SqlWarehouseError("sql_warehouse_schema_deadline")
        namespace, relation = name.split(".")
        cursor = connection.cursor()
        cursor.arraysize = 256
        try:
            if connection.spec.backend == "oracle":
                cursor._start("SELECT COLUMN_NAME, DATA_TYPE FROM ALL_TAB_COLUMNS "
                              "WHERE OWNER=:owner AND TABLE_NAME=:table_name ORDER BY COLUMN_ID",
                              parameters={"owner": namespace, "table_name": relation}, deadline=deadline)
            else:
                cursor._start(f"DESCRIBE `{namespace}`.`{relation}`", deadline=deadline)
            columns, seen, partition_section = [], set(), False
            while True:
                rows = cursor.fetchmany(256)
                if time.monotonic() >= deadline:
                    raise SqlWarehouseError("sql_warehouse_schema_deadline")
                if not rows:
                    break
                for row in rows:
                    column, dtype = str(row[0] or "").strip(), str(row[1] or "").strip()
                    if connection.spec.backend == "hive":
                        if column.startswith("#"):
                            partition_section = True
                        if not column or partition_section:
                            continue
                    if not column or column in seen or not dtype:
                        raise SqlWarehouseError("sql_warehouse_schema_invalid")
                    seen.add(column)
                    columns.append({"name": column, "dtype": dtype})
                    count += 1
                    if count > MAX_COLUMNS:
                        raise SqlWarehouseError("sql_warehouse_schema_limit")
            if not columns:
                raise SqlWarehouseError("sql_warehouse_table_unavailable")
            tables.append({"table": name, "namespace": namespace, "relation": relation, "columns": columns})
        finally:
            cursor.close()
    return tables


def read_warehouse_schema(spec, connection):
    return copy.deepcopy(connection.tables)


def connect_warehouse(spec):
    spec = validate_warehouse_spec(spec)
    raw = transport = connection = None
    try:
        if spec.backend == "oracle":
            try:
                import oracledb as driver
            except ImportError:
                raise MissingSqlDriverError("Oracle 来源需要安装 sql-oracle 可选依赖。") from None
            if not driver.is_thin_mode():
                raise SqlWarehouseError("sql_oracle_thin_required")
            dsn = spec.dsn or driver.makedsn(spec.host, spec.port or 1521, service_name=spec.database)
            raw = driver.connect(user=spec.user, password=spec.password, dsn=dsn,
                                 tcp_connect_timeout=10, retry_count=0)
            if not raw.thin:
                raise SqlWarehouseError("sql_oracle_thin_required")
            raw.call_timeout = 30000
            cursor = raw.cursor()
            try:
                cursor.execute("SET TRANSACTION READ ONLY")
            finally:
                cursor.close()
            connection = _WarehouseConnection(raw, spec, driver=driver)
        else:
            try:
                from pyhive import hive
                from TCLIService.ttypes import TOperationState
            except ImportError:
                raise MissingSqlDriverError("Hive 来源需要安装 sql-hive 可选依赖。") from None
            from marvis.data.sql_hive_transport import HiveHTTPTransport
            _silence_hive_payload_logs()
            cancelled = threading.Event()
            transport = HiveHTTPTransport(spec, cancelled)
            raw = hive.Connection(thrift_transport=transport, username=spec.user, database=spec.database or "default")
            connection = _WarehouseConnection(raw, spec, states=TOperationState,
                                              transport=transport, cancelled=cancelled)
        connection.tables = _discover_tables(connection)
        return connection
    except Exception as error:
        if connection is not None:
            connection.close()
        else:
            if raw is not None:
                try:
                    raw.close()
                except Exception:
                    pass
            if transport is not None:
                transport.close()
        if isinstance(error, (MissingSqlDriverError, SqlWarehouseError)):
            raise
        raise SqlWarehouseError("sql_warehouse_connection_failed") from None
