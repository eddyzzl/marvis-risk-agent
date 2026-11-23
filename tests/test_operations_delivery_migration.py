"""Existing operations v3 upgrades atomically and retains its independent version."""

from pathlib import Path
import sqlite3

import pytest

from marvis.operations.schema import (
    install_operations_schema,
    OperationsSchemaVersionError,
)
from marvis.operations import delivery_schema


def _legacy(path):
    with sqlite3.connect(path) as conn:
        conn.executescript(
            (Path(__file__).parent / "fixtures/operations_v3_schema.sql").read_text()
        )


def _snapshot(path):
    with sqlite3.connect(path) as conn:
        return conn.execute(
            "SELECT schema_version FROM operations_schema_meta"
        ).fetchone()[0], conn.execute(
            "SELECT name,sql FROM sqlite_master ORDER BY name"
        ).fetchall()


def test_v3_upgrade_installs_receipts_once_and_preserves_old_schema(tmp_path):
    path = tmp_path / "ledger.sqlite"
    _legacy(path)
    before = _snapshot(path)
    install_operations_schema(path)
    current = _snapshot(path)
    assert current[0] == 4
    old = dict(before[1])
    new = dict(current[1])
    assert all(new[name] == sql for name, sql in old.items())
    assert "operations_notification_channel_receipts" in new
    install_operations_schema(path)
    assert _snapshot(path) == current


def test_failed_v4_upgrade_rolls_back_all_ddl_and_version(tmp_path, monkeypatch):
    path = tmp_path / "ledger.sqlite"
    _legacy(path)
    before = _snapshot(path)
    original = delivery_schema.migrate_delivery_v4

    def fail(conn):
        original(conn)
        raise RuntimeError("injected migration failure")

    monkeypatch.setattr(delivery_schema, "migrate_delivery_v4", fail)
    with pytest.raises(RuntimeError, match="injected"):
        install_operations_schema(path)
    assert _snapshot(path) == before


def test_future_operations_schema_is_rejected_without_mutation(tmp_path):
    path = tmp_path / "ledger.sqlite"
    _legacy(path)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE operations_schema_meta SET schema_version=999")
    before = _snapshot(path)
    with pytest.raises(OperationsSchemaVersionError):
        install_operations_schema(path)
    assert _snapshot(path) == before
