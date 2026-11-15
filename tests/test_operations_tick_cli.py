"""Independent process scheduling shares the actual governed Tool runtime."""

from datetime import UTC, datetime, timedelta
import json
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from marvis import __main__ as cli
from marvis.app import create_app
from marvis.db_schema import init_db
from marvis.operations.cli import build_standalone_runtime
from marvis.settings import build_settings

from test_operations_api import _claim_role
from test_operations_default_runtime import _publish, trained_source as _trained_source


trained_source = _trained_source

def _tick(workspace, *args):
    return subprocess.run(
        [sys.executable, '-m', 'marvis', 'operations-tick', '--workspace', str(workspace), *args],
        capture_output=True, text=True, timeout=90,
    )


def test_tick_process_does_not_require_http_server(tmp_path):
    settings = build_settings(tmp_path / 'worker')
    init_db(settings.db_path)
    result = _tick(settings.workspace)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['schema_version'] == 'operations.tick.v1'
    assert report['attempted'] == report['notifications_sent'] == 0
    assert 'claimed_period_keys' not in report
    assert 'http' not in result.stdout.lower()


@pytest.mark.parametrize('args', [('--catch-up-budget', '0'), ('--notification-budget', '101')])
def test_invalid_budget_and_missing_workspace_do_not_create_state(tmp_path, args):
    workspace = tmp_path / 'missing'
    result = _tick(workspace, *args)
    assert result.returncode != 0
    assert not workspace.exists()
    result = _tick(workspace)
    assert result.returncode != 0
    assert not workspace.exists()


def test_external_mode_keeps_http_runtime_without_starting_scheduler(tmp_path):
    app = create_app(tmp_path / 'app', operations_scheduler='external')
    with TestClient(app) as client:
        assert client.get('/api/health').status_code == 200
        assert app.state.operations_runtime.allowed_monitoring_refs
        assert not app.state.operations_runtime.loop.status()['alive']
        _claim_role(app, client, 'admin')
        assert client.get('/api/operations/capabilities').json()['scheduler_mode'] == 'external'
    with pytest.raises(ValueError, match='scheduler'):
        create_app(tmp_path / 'invalid', operations_scheduler='invalid')
    assert not (tmp_path / 'invalid').exists()


def test_cli_mode_is_explicit_and_default_is_compatible():
    assert cli._parse_args(['serve']).operations_scheduler == 'embedded'
    assert cli._parse_args(['serve', '--operations-scheduler', 'external']).operations_scheduler == 'external'


def test_subprocess_tick_runs_bound_monitor_once_and_recovers_delivery(trained_source):
    settings, task, dataset, target = trained_source
    app = create_app(settings, operations_scheduler='external')
    with TestClient(app) as client:
        _claim_role(app, client, 'admin')
        _publish(client, task, dataset, target, schedule_id='independent-monitor')
        assert not app.state.operations_runtime.loop.status()['alive']
    # No HTTP lifecycle is open while the independent worker runs.
    first = _tick(settings.workspace, '--catch-up-budget', '1', '--notification-budget', '0')
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout)['succeeded'] == 1
    store = app.state.operations_runtime.store
    schedule = store.get_schedule('independent-monitor').contract
    period = schedule.calendar.period(0)
    outcome = store.get_outcome(schedule.schedule_id, period.key)
    assert outcome.outcome.evidence_hash
    assert len(store.list_runs(schedule.schedule_id, period.key)) == 1
    second = _tick(settings.workspace, '--catch-up-budget', '1', '--notification-budget', '1')
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)['notifications_sent'] == 1
    assert store.get_outcome(schedule.schedule_id, period.key) == outcome
    assert len(store.list_runs(schedule.schedule_id, period.key)) == 1
    assert len(app.state.operations_runtime.local_inbox.list()) == 1


def test_worker_reports_errors_without_leaking_source_details(tmp_path, monkeypatch, capsys):
    settings = build_settings(tmp_path / 'worker')
    init_db(settings.db_path)
    from marvis.operations import cli as worker_cli
    def fail(_settings):
        raise ValueError('credential-and-private-source')
    monkeypatch.setattr(worker_cli, 'build_standalone_runtime', fail)
    with pytest.raises(SystemExit, match='^operations_tick_failed$'):
        cli.main(['operations-tick', '--workspace', str(settings.workspace)])
    captured = capsys.readouterr()
    assert 'credential' not in captured.out + captured.err


def test_worker_preserves_a_live_competing_period_lease(trained_source):
    settings, task, dataset, target = trained_source
    app = create_app(settings, operations_scheduler='external')
    with TestClient(app) as client:
        _claim_role(app, client, 'admin')
        _publish(client, task, dataset, target, schedule_id='already-leased-monitor')
    store = app.state.operations_runtime.store
    schedule = store.get_schedule('already-leased-monitor').contract
    claim = store.claim_period(schedule, schedule.calendar.period(0), owner_id='other-process')
    assert claim.lease_expires_at > datetime.now(UTC) - timedelta(seconds=1)
    runtime = build_standalone_runtime(settings)
    # Shared SQLite claim excludes the already-running period; other due periods
    # remain independently eligible, so assert the exact claimed period identity.
    report = runtime.tick(catch_up_budget=1, notification_budget=0)
    assert schedule.calendar.period(0).key not in report.claimed_period_keys
    assert len(store.list_runs(schedule.schedule_id, schedule.calendar.period(0).key)) == 1
