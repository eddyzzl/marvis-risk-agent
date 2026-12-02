"""Write-side invalidation counters installed by main schema migration 49."""

from __future__ import annotations

import sqlite3


def install_task_pulse_schema(conn: sqlite3.Connection) -> None:
    tables = {
        row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    # Historical repair fixtures may contain only a subset of the task schema.
    if "tasks" not in tables:
        return
    conn.execute("""
        CREATE TABLE task_pulse_revisions (
            task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
            task INTEGER NOT NULL DEFAULT 0,
            messages INTEGER NOT NULL DEFAULT 0,
            report_fields INTEGER NOT NULL DEFAULT 0,
            contract INTEGER NOT NULL DEFAULT 0,
            plans INTEGER NOT NULL DEFAULT 0,
            batch INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("INSERT INTO task_pulse_revisions(task_id) SELECT id FROM tasks")
    conn.execute("""
        CREATE TABLE task_pulse_list_revision (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
            revision INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("INSERT INTO task_pulse_list_revision(singleton) VALUES(1)")

    def bump(task_expression: str, channels: tuple[str, ...], *, condition: str = "1") -> str:
        columns = ", ".join(channels)
        values = ", ".join("1" for _ in channels)
        increments = ", ".join(f"{key}={key}+1" for key in channels)
        # The existence check prevents cascading deletes from resurrecting a
        # revision after its owning task has been removed.
        return (
            f"INSERT INTO task_pulse_revisions(task_id, {columns}) "
            f"SELECT id, {values} FROM tasks WHERE id=({task_expression}) AND ({condition}) "
            f"ON CONFLICT(task_id) DO UPDATE SET {increments};"
        )

    def track(
        table: str,
        task_expression: str,
        channels: tuple[str, ...],
        *,
        list_changed: bool = False,
        ignore_update_columns: tuple[str, ...] = (),
        row_filter: str | None = None,
        suffix: str = "",
    ) -> None:
        if table not in tables:
            return
        columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
        for operation in ("INSERT", "UPDATE", "DELETE"):
            side = "OLD" if operation == "DELETE" else "NEW"
            target = task_expression.format(row=side)
            conditions = []
            if operation == "UPDATE":
                compared = [key for key in columns if key not in ignore_update_columns]
                # Null-safe equality also detects same-length stream rewrites.
                conditions.append(" OR ".join(
                    f'OLD."{key}" IS NOT NEW."{key}"' for key in compared
                ))
            if row_filter:
                relevant = row_filter.format(row=side)
                if operation == "UPDATE":
                    relevant = f"({relevant}) OR ({row_filter.format(row='OLD')})"
                conditions.append(relevant)
            when = "WHEN " + " AND ".join(f"({part})" for part in conditions) if conditions else ""
            body = bump(target, channels)
            # Moving a row between owners invalidates both projections.
            if operation == "UPDATE" and any(key in columns for key in ("task_id", "parent_task_id", "plan_id", "step_id")):
                old_target = task_expression.format(row="OLD")
                body += bump(old_target, channels, condition=f"({old_target}) IS NOT ({target})")
            if list_changed:
                body += "UPDATE task_pulse_list_revision SET revision=revision+1 WHERE singleton=1;"
            if "task" in channels and "validation_batch_items" in tables:
                body += bump(
                    "SELECT parent_task_id FROM validation_batch_items "
                    f"WHERE child_task_id=({target})",
                    ("batch", "task"),
                )
            conn.execute(
                f"CREATE TRIGGER task_pulse_{table}{suffix}_{operation.lower()} "
                f"AFTER {operation} ON {table} {when} BEGIN {body} END"
            )

    track("tasks", "{row}.id", ("task",), list_changed=True)
    track("jobs", "{row}.task_id", ("task", "plans"), list_changed=True,
          ignore_update_columns=("heartbeat_at",))
    track("agent_messages", "{row}.task_id", ("messages",))
    # Only report interactions affect the task's delivery projection; ordinary
    # streamed prose must not invalidate the whole task list on every chunk.
    track("agent_messages", "{row}.task_id", ("task",), list_changed=True,
          suffix="_delivery", row_filter="{row}.role='assistant' AND {row}.stage IN "
          "('word_conclusion_draft','word_conclusion_confirmed','word_conclusion_generated','word_report_ready')")
    if "validation_batch_items" in tables:
        track("agent_messages", "SELECT parent_task_id FROM validation_batch_items "
              "WHERE child_task_id={row}.task_id", ("batch",), suffix="_repair",
              row_filter="CASE WHEN json_valid({row}.metadata_json) THEN "
              "json_type({row}.metadata_json, '$.repair_report')='object' OR "
              "json_type({row}.metadata_json, '$.repair_undo')='object' ELSE 0 END")
    track("validation_input_contracts", "{row}.task_id", ("contract", "task"), list_changed=True)
    track("plans", "{row}.task_id", ("plans", "task"), list_changed=True)
    track("plan_steps", "SELECT task_id FROM plans WHERE id={row}.plan_id",
          ("plans", "task"), list_changed=True)
    track("plan_step_runs", "SELECT task_id FROM plans WHERE id={row}.plan_id", ("plans",))
    track("plan_summaries", "SELECT task_id FROM plans WHERE id={row}.plan_id", ("plans",))
    track("sub_agents", "{row}.parent_task_id", ("plans",))
    track("execution_reconciliation_completions", "SELECT task_id FROM plans WHERE id={row}.plan_id", ("plans",))
    for table in ("plan_step_outputs", "plan_step_output_versions"):
        track(table, "SELECT p.task_id FROM plan_steps s JOIN plans p ON p.id=s.plan_id "
              "WHERE s.id={row}.step_id", ("plans",))
    for table in ("validation_batches", "validation_batch_items"):
        track(table, "{row}.parent_task_id", ("batch", "task"), list_changed=True)
    # Sharing can alter another task's list visibility while the selected task
    # continues unchanged. Keep these metadata-only invalidators off sessions.
    for table in ("institution_resource_owners", "institution_resource_grants"):
        if table not in tables:
            continue
        for operation in ("INSERT", "UPDATE", "DELETE"):
            conn.execute(
                # Both identifiers come from the fixed table and operation tuples above.
                f"CREATE TRIGGER task_pulse_{table}_{operation.lower()} AFTER {operation} ON {table} "  # nosec B608
                "BEGIN UPDATE task_pulse_list_revision SET revision=revision+1 WHERE singleton=1; END"
            )
    if "institution_resource_grants" in tables:
        conn.execute(
            "CREATE INDEX idx_task_pulse_grant_expiry ON "
            "institution_resource_grants(subject_id, revoked_at, expires_at)"
        )
    # Report values are stored on tasks. Keep their dedicated revision separate
    # from unrelated task metadata writes without reading report JSON on GET.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    report_columns = sorted(columns & {"report_values_json", "report_values_revision"})
    if report_columns:
        changed = " OR ".join(f'OLD."{key}" IS NOT NEW."{key}"' for key in report_columns)
        conn.execute(
            "CREATE TRIGGER task_pulse_report_fields_update AFTER UPDATE ON tasks "
            f"WHEN {changed} BEGIN {bump('NEW.id', ('report_fields',))} END"
        )
