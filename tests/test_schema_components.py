import sqlite3

import pytest

from marvis import agent_memory_schema, db_schema
from marvis.institution import schema as institution_schema
from marvis.plugins import capability_versions
from marvis.reference_decision import schema as reference_schema
from marvis.risk_context import source_schema
from marvis.scoring_service import schema as scoring_schema
from tests.schema_fixture_support import install_historical_schema


COMPONENTS = {
    "agent_memory": agent_memory_schema,
    "institution": institution_schema,
    "source": source_schema,
    "scoring_service": scoring_schema,
    "reference_decision": reference_schema,
    "capability": capability_versions,
}


def objects(path):
    with sqlite3.connect(path) as conn:
        return conn.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' AND name!='schema_components' ORDER BY type,name"
        ).fetchall()


def versions(path):
    with sqlite3.connect(path) as conn:
        return dict(conn.execute("SELECT name,version FROM schema_components"))


def legacy_database(path, *, lazy_schemas=True):
    with sqlite3.connect(path) as conn:
        install_historical_schema(conn, 46)
    if lazy_schemas:
        source_schema.ensure_source_schema(path)
        reference_schema.initialize(path)
    # The historical workspace had no per-component registry.
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE IF EXISTS schema_components")


def test_fresh_and_existing_v301_schema_match_without_rewriting_component_records(tmp_path):
    fresh, existing = tmp_path / "fresh.sqlite", tmp_path / "existing.sqlite"
    legacy_database(existing)
    with sqlite3.connect(existing) as conn:
        conn.execute("INSERT INTO source_profiles(id,payload,created_by,created_at) VALUES('source','{}','test',1)")
        conn.execute("INSERT INTO reference_decision_packages VALUES('pkg','{}','test-signature','test','2026-01-01')")
        before = conn.execute("SELECT * FROM source_profiles").fetchall()
        packages = conn.execute("SELECT * FROM reference_decision_packages").fetchall()
    db_schema.init_db(fresh)
    db_schema.init_db(existing)
    assert versions(fresh) == versions(existing) == {name: module.SCHEMA_VERSION for name, module in COMPONENTS.items()}
    assert objects(fresh) == objects(existing)
    with sqlite3.connect(existing) as conn:
        assert conn.execute("SELECT * FROM source_profiles").fetchall() == before
        assert conn.execute("SELECT * FROM reference_decision_packages").fetchall() == packages
    original = objects(existing)
    db_schema.init_db(existing)
    assert objects(existing) == original


@pytest.mark.parametrize("component", [*COMPONENTS, "future_component"])
def test_any_newer_component_is_rejected_before_main_schema_changes(tmp_path, component):
    path = tmp_path / "future.sqlite"
    legacy_database(path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE schema_components(name TEXT PRIMARY KEY,version INTEGER NOT NULL)")
        conn.execute("INSERT INTO schema_components VALUES(?,99)", (component,))
    before = objects(path)
    with pytest.raises(db_schema.SchemaDowngradeError, match=component):
        db_schema.init_db(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 46
    assert objects(path) == before
    assert versions(path) == {component: 99}


def test_component_failure_rolls_back_all_pending_main_and_component_changes(tmp_path, monkeypatch):
    path = tmp_path / "atomic.sqlite"
    db_schema.init_db(path)
    before = objects(path)
    initial_versions = versions(path)
    original_main_version = db_schema.SCHEMA_VERSION

    def main_change(conn):
        conn.execute("CREATE TABLE main_upgrade_probe(value TEXT)")

    def source_change(conn):
        conn.execute("ALTER TABLE source_profiles ADD COLUMN upgrade_probe TEXT")

    def failure(conn):
        conn.execute("CREATE TABLE component_upgrade_probe(value TEXT)")
        raise RuntimeError("component migration interrupted")

    monkeypatch.setattr(db_schema, "SCHEMA_VERSION", original_main_version + 1)
    monkeypatch.setattr(db_schema, "_MIGRATIONS", [*db_schema._MIGRATIONS, (original_main_version + 1, main_change)])
    monkeypatch.setattr(source_schema, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(source_schema, "_MIGRATIONS", [*source_schema._MIGRATIONS, (2, source_change)])
    monkeypatch.setattr(reference_schema, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(reference_schema, "_MIGRATIONS", [*reference_schema._MIGRATIONS, (2, failure)])
    with pytest.raises(RuntimeError, match="component migration interrupted"):
        db_schema.init_db(path)
    assert objects(path) == before
    assert versions(path) == initial_versions
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == original_main_version


@pytest.mark.parametrize("module", [source_schema, reference_schema])
def test_baseline_script_and_trigger_statements_stay_inside_caller_transaction(module, tmp_path):
    path = tmp_path / "ddl.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        module.migrate(conn, 0)
        assert conn.in_transaction
        if module is reference_schema:
            conn.execute("INSERT INTO reference_decision_packages VALUES('pkg','{}','test','actor','now')")
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                conn.execute("UPDATE reference_decision_packages SET canonical_json='changed'")
        conn.rollback()
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []


@pytest.mark.parametrize("installer", [source_schema.ensure_source_schema, reference_schema.initialize])
def test_compatibility_installers_cannot_bypass_other_component_downgrade(tmp_path, installer):
    path = tmp_path / "guard.sqlite"
    db_schema.init_db(path)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE schema_components SET version=99 WHERE name='agent_memory'")
    before = objects(path)
    with pytest.raises(db_schema.SchemaDowngradeError, match="agent_memory"):
        installer(path)
    assert objects(path) == before


@pytest.mark.parametrize("entry", ["init", "ensure"])
def test_missing_component_migration_is_rejected_before_any_ddl(tmp_path, monkeypatch, entry):
    path = tmp_path / "missing.sqlite"
    db_schema.init_db(path)
    before = objects(path)
    monkeypatch.setattr(source_schema, "SCHEMA_VERSION", 2)
    with pytest.raises(RuntimeError, match="source.*migration"):
        if entry == "init":
            db_schema.init_db(path)
        else:
            source_schema.ensure_source_schema(path)
    assert objects(path) == before
    assert versions(path)["source"] == 1


def test_registered_component_installer_never_reapplies_unversioned_baseline(tmp_path, monkeypatch):
    path = tmp_path / "registered.sqlite"
    db_schema.init_db(path)

    def unexpected(conn):
        pytest.fail("latest component must not rerun its baseline installer")

    monkeypatch.setattr(source_schema, "_MIGRATIONS", [(1, unexpected)])
    source_schema.ensure_source_schema(path)
    assert versions(path)["source"] == 1
