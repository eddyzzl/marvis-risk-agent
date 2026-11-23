"""Operations v4: immutable route snapshots, attempt history and acknowledgements."""


def migrate_delivery_v4(conn):
    statements = (
        """CREATE TABLE operations_notification_routes (
            notification_id TEXT PRIMARY KEY REFERENCES operations_notification_outbox(notification_id),
            payload_hash TEXT NOT NULL, routes_json TEXT NOT NULL, routes_hash TEXT NOT NULL,
            created_at TEXT NOT NULL)""",
        """CREATE TABLE operations_notification_channel_attempts (
            attempt_id TEXT PRIMARY KEY,
            notification_id TEXT NOT NULL REFERENCES operations_notification_routes(notification_id),
            channel_id TEXT NOT NULL, transport TEXT NOT NULL, target_hash TEXT NOT NULL,
            payload_hash TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
            status TEXT NOT NULL CHECK(status IN ('sending','accepted','failed','unknown')),
            error_code TEXT, acknowledgement TEXT,
            CHECK((status='sending' AND finished_at IS NULL) OR (status!='sending' AND finished_at IS NOT NULL)))""",
        """CREATE INDEX operations_channel_attempts_notification_idx
            ON operations_notification_channel_attempts(notification_id, started_at)""",
        """CREATE TABLE operations_notification_channel_receipts (
            notification_id TEXT NOT NULL REFERENCES operations_notification_routes(notification_id),
            channel_id TEXT NOT NULL, transport TEXT NOT NULL, target_hash TEXT NOT NULL,
            payload_hash TEXT NOT NULL, accepted_at TEXT NOT NULL, acknowledgement TEXT NOT NULL,
            attempt_id TEXT NOT NULL REFERENCES operations_notification_channel_attempts(attempt_id),
            PRIMARY KEY(notification_id, channel_id))""",
        """CREATE TRIGGER operations_channel_attempt_identity BEFORE UPDATE ON operations_notification_channel_attempts
            WHEN NEW.attempt_id IS NOT OLD.attempt_id OR NEW.notification_id IS NOT OLD.notification_id
            OR NEW.channel_id IS NOT OLD.channel_id OR NEW.transport IS NOT OLD.transport
            OR NEW.target_hash IS NOT OLD.target_hash OR NEW.payload_hash IS NOT OLD.payload_hash
            OR NEW.started_at IS NOT OLD.started_at OR OLD.status != 'sending'
            OR NEW.status NOT IN ('accepted','failed','unknown')
            BEGIN SELECT RAISE(ABORT,'notification attempt is immutable'); END""",
    )
    for sql in statements:
        conn.execute(sql)
    for table in (
        "operations_notification_routes",
        "operations_notification_channel_receipts",
    ):
        conn.execute(f"""CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table}
            BEGIN SELECT RAISE(ABORT,'notification delivery record is immutable'); END""")
    for table in (
        "operations_notification_routes",
        "operations_notification_channel_receipts",
        "operations_notification_channel_attempts",
    ):
        conn.execute(f"""CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
            BEGIN SELECT RAISE(ABORT,'notification delivery record is retained'); END""")
