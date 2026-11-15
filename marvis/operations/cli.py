"""One bounded, externally scheduled operations tick; never starts HTTP."""

from dataclasses import asdict
import json


def build_standalone_runtime(settings):
    from marvis.db_schema import init_db
    from marvis.governance.repository import GovernanceRepository
    from marvis.operations.integration import build_operations_runtime
    from marvis.plugins.assembly import build_tool_runtime
    from marvis.routers.plugins import ensure_plugin_admin_token

    init_db(settings.db_path)
    governance = GovernanceRepository(settings.db_path)
    tools = build_tool_runtime(settings, governance)
    return build_operations_runtime(
        settings,
        tool_runner=tools.tool_runner,
        notification_secret=ensure_plugin_admin_token(
            settings.plugin_admin_token_path,
        ).encode(),
    )


def operations_tick(args):
    from marvis.operations.contracts import MAX_CATCH_UP_BUDGET
    from marvis.settings import build_settings

    if not 1 <= args.catch_up_budget <= MAX_CATCH_UP_BUDGET:
        raise RuntimeError(f"catch-up-budget must be between 1 and {MAX_CATCH_UP_BUDGET}")
    if not 0 <= args.notification_budget <= 100:
        raise RuntimeError("notification-budget must be between 0 and 100")
    # A mistyped cron path must not silently create a second empty workspace.
    workspace = args.workspace.expanduser().resolve()
    if not (workspace / "marvis.sqlite").is_file():
        raise RuntimeError("operations-tick requires an existing MARVIS workspace")
    try:
        runtime = build_standalone_runtime(build_settings(workspace))
        try:
            report = runtime.tick(
                catch_up_budget=args.catch_up_budget,
                notification_budget=args.notification_budget,
            )
        finally:
            runtime.stop_event.set()
    except Exception:
        # Scheduler/executor exceptions can contain source paths or secrets.
        raise RuntimeError("operations_tick_failed") from None
    payload = asdict(report)
    payload.pop("claimed_period_keys", None)
    print(json.dumps({"schema_version": "operations.tick.v1", **payload}, sort_keys=True))
    if report.failed or report.notifications_failed:
        raise SystemExit(1)
