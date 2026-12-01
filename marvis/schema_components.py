"""Versioned auxiliary schemas; callers own the surrounding upgrade transaction."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
import uuid


class SchemaDowngradeError(RuntimeError):
    """A newer main or component schema cannot be opened by this runtime."""


class SchemaMigrationError(RuntimeError):
    """The declared component version does not have a complete migration path."""


def _components():
    # Import lazily: schemas stay below their repositories and Agent runtime,
    # while capability_versions itself uses db_schema.connect for runtime work.
    from marvis import agent_memory_schema
    from marvis.institution import schema as institution
    from marvis.risk_context import source_schema
    from marvis.scoring_service import schema as scoring_service
    from marvis.reference_decision import schema as reference_decision
    from marvis.plugins import capability_versions

    return {
        "agent_memory": agent_memory_schema,
        "institution": institution,
        "source": source_schema,
        "reference_decision": reference_decision,
        "capability": capability_versions,
        "scoring_service": scoring_service,
    }


def _validate_path(name, target_version, migrations) -> None:
    if (type(target_version) is not int or target_version < 1
            or [version for version, _ in migrations] != list(range(1, target_version + 1))
            or any(not callable(migration) for _, migration in migrations)):
        raise SchemaMigrationError(f"{name} schema migration chain does not reach its declared version")


def component_versions(conn) -> dict[str, int]:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_components'").fetchone() is None:
        return {}
    versions = dict(conn.execute("SELECT name,version FROM schema_components"))
    if any(not isinstance(name, str) or type(version) is not int or version < 0
           for name, version in versions.items()):
        raise SchemaMigrationError("invalid schema_components version registry")
    return versions


def preflight_components(conn):
    """Read every component before any DDL, including unknown future components."""
    modules = _components()
    versions = component_versions(conn)
    for name, current in versions.items():
        if name not in modules or current > modules[name].SCHEMA_VERSION:
            supported = modules[name].SCHEMA_VERSION if name in modules else "unsupported"
            raise SchemaDowngradeError(
                f"component {name} schema_version={current} exceeds supported version {supported}; "
                "请升级 MARVIS，不支持降级迁移。"
            )
    for name, module in modules.items():
        _validate_path(name, module.SCHEMA_VERSION, module._MIGRATIONS)
    return modules, versions


def preflight_database(conn, main_version: int) -> int:
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if current > main_version:
        raise SchemaDowngradeError(
            f"database schema_version={current} 高于当前代码支持的 SCHEMA_VERSION={main_version}；"
            "请升级 MARVIS，不支持降级迁移。"
        )
    preflight_components(conn)
    return current


def preflight_database_path(db_path: Path, main_version: int) -> None:
    """Reject known downgrades before connection setup can change journal mode."""
    path = Path(db_path)
    if not path.exists():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        preflight_database(conn, main_version)


def run_migrations(conn, from_version, *, name, target_version, migrations) -> None:
    """Apply a module's explicit chain without committing or stamping versions."""
    _validate_path(name, target_version, migrations)
    if type(from_version) is not int or from_version < 0:
        raise SchemaMigrationError(f"{name} schema migration has an invalid starting version")
    if from_version > target_version:
        raise SchemaDowngradeError(f"component {name} schema_version={from_version} exceeds {target_version}")
    if not conn.in_transaction:
        raise SchemaMigrationError(f"{name} schema migration requires an active transaction")
    for version, migration in migrations:
        if version > from_version:
            migration(conn)
            if not conn.in_transaction:
                raise SchemaMigrationError(f"{name} schema migration unexpectedly committed its transaction")


def migrate_components(conn, *, only: str | None = None) -> None:
    """Atomically install/update components inside the caller's transaction."""
    if not conn.in_transaction:
        raise SchemaMigrationError("component migrations require an active transaction")
    modules, versions = preflight_components(conn)
    if only is not None and only not in modules:
        raise SchemaMigrationError(f"unknown schema component: {only}")
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_components (
        name TEXT PRIMARY KEY, version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version >= 0)
    )""")
    for name, module in modules.items():
        if only is not None and name != only:
            continue
        current = versions.get(name, 0)
        if current == module.SCHEMA_VERSION:
            continue
        module.migrate(conn, current)
        conn.execute(
            "INSERT INTO schema_components(name,version) VALUES(?,?) "
            "ON CONFLICT(name) DO UPDATE SET version=excluded.version",
            (name, module.SCHEMA_VERSION),
        )


def ensure_component_schema(conn, name: str) -> None:
    """Compatibility installers also check every main/component version first."""
    from marvis.db_schema import SCHEMA_VERSION

    own_transaction = not conn.in_transaction
    savepoint = f"schema_component_{uuid.uuid4().hex}"
    conn.execute("BEGIN IMMEDIATE" if own_transaction else f"SAVEPOINT {savepoint}")
    try:
        preflight_database(conn, SCHEMA_VERSION)
        migrate_components(conn, only=name)
        if own_transaction:
            conn.commit()
        else:
            conn.execute(f"RELEASE {savepoint}")
    except BaseException:
        if own_transaction:
            conn.rollback()
        else:
            conn.execute(f"ROLLBACK TO {savepoint}")
            conn.execute(f"RELEASE {savepoint}")
        raise


def ensure_component_at_path(db_path, name: str) -> None:
    from marvis.db_schema import SCHEMA_VERSION, connect

    preflight_database_path(db_path, SCHEMA_VERSION)
    with connect(db_path) as conn:
        ensure_component_schema(conn, name)


def execute_schema_script(conn, script: str) -> None:
    """Execute complete statements without executescript's implicit COMMIT.

    sqlite3.complete_statement understands quoted semicolons and BEGIN/END in
    triggers; splitting on every semicolon would break immutable-ledger guards.
    """
    pending = ""
    for character in script:
        pending += character
        if character == ";" and sqlite3.complete_statement(pending):
            conn.execute(pending)
            pending = ""
    if pending.strip():
        if not sqlite3.complete_statement(pending + ";"):
            raise SchemaMigrationError("incomplete component schema statement")
        conn.execute(pending)
