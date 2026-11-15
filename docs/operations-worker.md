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
