# Independent monitoring worker

Run one bounded scheduler pass against an existing workspace:

```bash
python -m marvis operations-tick --workspace /absolute/path/workspace \
  --catch-up-budget 5 --notification-budget 10
```

This command loads the same trusted tools, execution environment, governance,
actor bindings and SQLite leases used by the application. It does not start an
HTTP server or an in-process scheduling loop. Its JSON output contains counts,
not task names, period identities, source paths or exception text. Exit status
is zero when the pass succeeds; failed monitoring attempts or notification
attempts return status 1. A failure remains recorded in the existing operations
ledger and follows its configured retry policy on a later tick.

To let an operating-system scheduler own the cadence, start the application with:

```bash
python -m marvis serve --workspace /absolute/path/workspace \
  --operations-scheduler external
```

The notification panel identifies external scheduling. That label describes the
selected mode; it does not assert that an operating-system job is installed,
running, or on time. The default remains `embedded` for existing deployments.
The application and independent workers may overlap safely at the SQLite claim
boundary, but normally configure one scheduling owner to make operations clear.
Both processes must use the same absolute workspace and installed MARVIS version.

For cron, use the full Python path from the installed environment; shell profile
activation is not reliable in scheduled jobs. For example, a once-per-minute
entry is:

```cron
* * * * * /absolute/path/environment/bin/python -m marvis operations-tick --workspace /absolute/path/workspace --catch-up-budget 5 --notification-budget 10 >> /absolute/path/logs/operations-tick.log 2>&1
```

The log directory must already exist. Limit access to the workspace and logs;
rotate logs with the host's normal tooling. For launchd, use the same executable
and separate arguments in `ProgramArguments`, with `StartInterval` set to 60.
For Windows Task Scheduler, use the environment's `python.exe` as the program,
the remaining command as arguments, and an explicit working directory. Install
these host jobs yourself under the account that owns the workspace; creating a
job is separate from testing the command.

A tick is bounded by attempted periods and notification count, not a wall-clock
SLA. Individual tools retain their existing timeouts and leases. If a process
stops, the next worker recovers expired leases. A completed monitoring result is
not recomputed merely because its local inbox delivery needs retrying. Local
inbox delivery records mean the application received the notification; they do
not establish that a person read it or an external message was delivered.

## Optional email and webhook outlets

Create `settings/operations-notifications.json` inside the selected workspace:

```json
{
  "schema_version": "operations.outlets.v1",
  "channels": [
    {
      "id": "risk-email",
      "kind": "smtp",
      "host": "smtp.example.invalid",
      "port": 465,
      "security": "tls",
      "sender": "marvis@example.invalid",
      "recipient": "review@example.invalid",
      "username_env": "MARVIS_SMTP_USER",
      "password_env": "MARVIS_SMTP_PASSWORD"
    },
    {
      "id": "risk-im",
      "kind": "webhook",
      "provider": "feishu",
      "url_env": "MARVIS_MONITOR_WEBHOOK"
    }
  ]
}
```

These are placeholders; configure destinations you control. Supply the named
environment variables to both the application and its scheduler account, using
the host's protected credential mechanism. Do not put passwords or webhook URLs
in this JSON, cron command lines or logs. Restart the application to load changed
channel configuration; a standalone tick reads it each time. An absent file or
an empty channels array keeps local-inbox-only delivery.

SMTP supports `tls` or `starttls` with certificate verification. Authentication
is optional, but username and password references must be supplied together.
HTTPS webhooks support `feishu` (requiring response `code: 0`) and `generic`
(accepting HTTP 2xx), with an optional `bearer_token_env`. Outbound requests do
not follow redirects or environment proxy settings. Each channel has an optional
`timeout_seconds` from 1 to 10 (default 5); at most eight channels are allowed.

The first delivery attempt freezes the destinations for that notification.
Changing a destination does not redirect a pending notification. A destination
that could not initially be resolved stays unbound for that notification;
repair the configuration for subsequent notifications. Until the first attempt,
the currently configured destinations apply. Keep the workspace secret stable
across application and worker processes: rotating it also changes destination
identity checks for pending notifications.

Healthy channels continue when another channel fails. Accepted channels are
skipped on retry, and the local inbox stays available. Period details at
`GET /api/operations/schedules/{schedule_id}/period?period_key=...` expose the
authorized notification's `external_delivery` attempts and receipts; the same
period's events contain preparation failures and late confirmations. Existing
session role and task access checks apply. A final exhausted retry or a crash
does not alter the underlying monitoring result.

An SMTP acknowledgement means the SMTP server accepted the message. A webhook
acknowledgement means the HTTP service or provider accepted it. Neither means
the recipient read it. If a process dies after sending but before receiving an
acknowledgement, history records `unknown`. A retry can duplicate that message
when the destination does not honor its stable Message-ID or Idempotency-Key;
delivery is not guaranteed to be exactly once.
