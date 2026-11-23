"""Verified local TLS wire acceptance; no external recipients or credentials."""

from contextlib import contextmanager
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socketserver
import ssl
import subprocess
import threading
from datetime import UTC, datetime, timedelta

import pytest

from marvis.operations.notifications import NotificationDeliveryError
from marvis.operations.outbound import send_outlet
from test_operations_outbound import (
    _notice,
    _smtp,
    _webhook,
    _outlets,
    _queue,
    _notification,
)


@pytest.fixture
def tls(tmp_path, monkeypatch):
    cert = tmp_path / "test-cert.pem"
    key = tmp_path / "test-key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
        ],
        check=True,
        capture_output=True,
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    create = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda: create(cafile=str(cert)))
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    return server


@contextmanager
def _server(handler, context, server_class):
    server = server_class(("127.0.0.1", 0), handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive()


def test_real_smtps_accepts_only_redacted_message_with_stable_id(tls):
    messages = []

    class SMTP(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 localhost test SMTP\r\n")
            while line := self.rfile.readline():
                command = line.split(b" ", 1)[0].strip().upper()
                if command == b"EHLO":
                    self.wfile.write(b"250-localhost\r\n250 SIZE 65536\r\n")
                elif command in {b"MAIL", b"RCPT"}:
                    self.wfile.write(b"250 ok\r\n")
                elif command == b"DATA":
                    self.wfile.write(b"354 data\r\n")
                    body = []
                    while (part := self.rfile.readline()) != b".\r\n":
                        body.append(part)
                    messages.append(message_from_bytes(b"".join(body)))
                    self.wfile.write(b"250 accepted\r\n")
                elif command == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    return
                else:
                    self.wfile.write(b"500 unknown\r\n")

    with _server(SMTP, tls, socketserver.TCPServer) as port:
        channel = _smtp(host="localhost", port=port)
        for _ in range(2):
            assert send_outlet(channel, _notice()) == "smtp_server_accepted"
    assert len(messages) == 2
    assert messages[0]["Message-ID"] == messages[1]["Message-ID"]
    assert messages[0]["To"] == "review@example.invalid"
    assert (
        "MARVIS monitoring completed" in messages[0].get_payload(decode=True).decode()
    )


def test_real_https_provider_error_retries_with_durable_receipt(
    tls, tmp_path, monkeypatch
):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(
                (
                    self.path,
                    self.headers["Idempotency-Key"],
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
            )
            result = {"code": 19024 if len(received) == 1 else 0}
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with _server(Handler, tls, HTTPServer) as port:
        monkeypatch.setenv("TEST_OUTLET_URL", f"https://localhost:{port}/hook")
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
        queue = _queue(tmp_path, _outlets(_webhook()), send_outlet)
        first = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
        assert first.notifications_failed == 1 and len(queue.inbox.list()) == 1
        queue.current[0] += timedelta(seconds=5)
        assert (
            queue.scheduler.tick(
                catch_up_budget=1, notification_budget=1
            ).notifications_sent
            == 1
        )
    assert received[0] == received[1]
    records = queue.adapter.store.records(_notification(queue).notification_id)
    assert len(records["receipts"]) == 1
    assert records["receipts"][0]["acknowledgement"] == "webhook_provider_accepted"


def test_real_https_redirect_does_not_forward_notification_or_bearer(tls, monkeypatch):
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            paths.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(302)
            self.send_header("Location", "/must-not-receive")
            self.send_header("Content-Length", "0")
            self.end_headers()

    with _server(Handler, tls, HTTPServer) as port:
        monkeypatch.setenv("TEST_OUTLET_URL", f"https://localhost:{port}/redirect")
        monkeypatch.setenv("TEST_OUTLET_TOKEN", "synthetic-token")
        with pytest.raises(NotificationDeliveryError):
            send_outlet(
                _webhook(provider="generic", bearer_token_env="TEST_OUTLET_TOKEN"),
                _notice(),
            )
    assert paths == ["/redirect"]


def test_standalone_process_delivers_and_authenticated_api_exposes_receipt(
    tls, tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient

    from marvis.app import create_app
    from marvis.db_schema import init_db
    from marvis.operations.contracts import (
        FixedIntervalCalendar,
        MonitoringOutcome,
        RetryPolicy,
        ScheduleContract,
    )
    from marvis.operations.integration import build_operations_runtime
    from marvis.settings import build_settings
    from test_operations_api import _claim_role
    from test_operations_tick_cli import _tick

    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Length", "10")
            self.end_headers()
            self.wfile.write(b'{"code":0}')

    settings = build_settings(tmp_path / "worker")
    init_db(settings.db_path)
    directory = settings.workspace / "settings"
    directory.mkdir(exist_ok=True)
    (directory / "operations-notifications.json").write_text(
        _outlets(_webhook()).model_dump_json()
    )
    now = datetime.now(UTC)
    anchor = now - timedelta(minutes=2)
    with _server(Handler, tls, HTTPServer) as port:
        monkeypatch.setenv("TEST_OUTLET_URL", f"https://localhost:{port}/hook")
        runtime = build_operations_runtime(
            settings,
            executor_allowlist={
                "bound": lambda _: MonitoringOutcome(
                    level="red", evidence_ref="private-evidence", evidence_hash="e" * 64
                )
            },
        )
        contract = ScheduleContract(
            schedule_id="private-schedule",
            revision=1,
            monitoring_ref="bound",
            active_from=anchor,
            active_until=now - timedelta(minutes=1),
            calendar=FixedIntervalCalendar(anchor_at=anchor, interval_seconds=60),
            catch_up_budget=1,
            lease_seconds=30,
            retry_policy=RetryPolicy(
                max_attempts=1,
                initial_backoff_seconds=0,
                multiplier=1,
                max_backoff_seconds=0,
            ),
        )
        runtime.publish_schedule(contract, expected_revision=0)
        assert runtime.tick(catch_up_budget=1, notification_budget=0).succeeded == 1
        period = contract.calendar.period(0)
        outcome = runtime.store.get_outcome(contract.schedule_id, period.key)
        result = _tick(settings.workspace, "--notification-budget", "1")
        assert result.returncode == 0, result.stderr
        report = json.loads(result.stdout)
        assert report["notifications_sent"] == 1 and report["attempted"] == 0
        assert runtime.store.get_outcome(contract.schedule_id, period.key) == outcome
        assert len(runtime.store.list_runs(contract.schedule_id, period.key)) == 1

    assert len(received) == 1
    assert "private-schedule" not in json.dumps(received)
    app = create_app(settings, operations_scheduler="external")
    endpoint = f"/api/operations/schedules/{contract.schedule_id}/period"
    params = {"period_key": period.key}
    with TestClient(app) as client:
        assert client.get(endpoint, params=params).status_code == 403
        _claim_role(app, client, "admin")
        response = client.get(endpoint, params=params)
        assert response.status_code == 200, response.text
        detail = response.json()["notifications"][0]["external_delivery"]
        assert detail["human_read_confirmed"] is False
        assert len(detail["attempts"]) == len(detail["receipts"]) == 1
        assert detail["attempts"][0]["status"] == "accepted"
        assert detail["receipts"][0]["acknowledgement"] == "webhook_provider_accepted"
        assert "localhost" not in json.dumps(detail)
        assert client.get("/api/operations/capabilities").json()[
            "external_notification_channels"
        ] == [{"id": "im", "kind": "webhook"}]
