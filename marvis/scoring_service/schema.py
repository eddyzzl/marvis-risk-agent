"""Install the immutable local scoring evidence ledger in the application database."""

from marvis.schema_components import run_migrations

SCHEMA_VERSION = 1


def _migration_001(conn):
    conn.execute("""CREATE TABLE local_scoring_batches (
        task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
        request_id TEXT NOT NULL,
        owner TEXT NOT NULL,
        request_json TEXT NOT NULL,
        summary_json TEXT NOT NULL,
        result BLOB NOT NULL,
        pmml BLOB NOT NULL,
        PRIMARY KEY(task_id, request_id)
    )""")
    conn.execute("""CREATE TRIGGER local_scoring_immutable BEFORE UPDATE ON local_scoring_batches
        BEGIN SELECT RAISE(ABORT, 'completed scoring evidence is immutable'); END""")


_MIGRATIONS = [(1, _migration_001)]


def migrate(conn, from_version):
    run_migrations(
        conn,
        from_version,
        name="scoring_service",
        target_version=SCHEMA_VERSION,
        migrations=_MIGRATIONS,
    )
