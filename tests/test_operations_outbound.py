"""Outbound contracts and durable fanout, without contacting real recipients."""

from datetime import UTC, datetime, timedelta
from dataclasses import replace
import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from marvis.db_schema import connect
from marvis.operations.contracts import (
    FixedIntervalCalendar,
    MonitoringOutcome,
    ScheduleContract,
    RetryPolicy,
)
from marvis.operations.delivery import DeliveryStore, DurableFanoutAdapter
from marvis.operations.local_inbox import LocalInboxAdapter
from marvis.operations.notifications import (
    NotificationDeliveryError,
    NotificationRedactor,
    RedactedNotification,
)
from marvis.operations.outbound import (
    NotificationConfigurationError,
    NotificationOutlets,
    SMTPOutlet,
    WebhookOutlet,
    load_notification_outlets,
    send_outlet,
)
from marvis.operations.repository import OperationsStore, StaleNotificationLeaseError
from marvis.operations.scheduler import LocalScheduler

SECRET = b"unit-test-redaction-key-not-a-real-credential"


def _notice():
    return RedactedNotification(
        "notification-1", *["tok_" + c * 32 for c in "abcd"], "red", True
    )


def _smtp(**changes):
    return SMTPOutlet.model_validate(
        {
            "id": "email",
            "kind": "smtp",
            "host": "mail.invalid",
            "port": 465,
            "security": "tls",
            "sender": "marvis@example.invalid",
            "recipient": "review@example.invalid",
            **changes,
        }
    )


def _webhook(**changes):
    return WebhookOutlet.model_validate(
        {
            "id": "im",
            "kind": "webhook",
            "provider": "feishu",
            "url_env": "TEST_OUTLET_URL",
            **changes,
        }
    )


def _outlets(*channels):
    return NotificationOutlets(
        schema_version="operations.outlets.v1", channels=channels
    )


class _SMTP:
    def __init__(self, refused=None):
        self.refused = refused or {}
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, **kwargs):
        self.calls.append(("starttls", kwargs["context"].verify_mode))

    def login(self, *args):
        self.calls.append(("login", args))

    def send_message(self, message, **kwargs):
        self.calls.append(("send", message, kwargs))
        return self.refused


class _Response:
    def __init__(self, body=b'{"code":0}', status=200):
        self.status, self.body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, limit):
        return self.body[:limit]


class _Opener:
    def __init__(self, body=b'{"code":0}', status=200):
        self.response, self.calls = _Response(body, status), []

    def open(self, request, **kwargs):
        self.calls.append((request, kwargs))
        return self.response


def test_smtp_uses_verified_tls_single_recipient_and_stable_message_id(monkeypatch):
    import ssl

    calls = []
    client = _SMTP()

    def factory(*args, **kwargs):
        calls.append((args, kwargs))
        return client

    channel = _smtp(username_env="TEST_MAIL_USER", password_env="TEST_MAIL_PASS")
    monkeypatch.setenv("TEST_MAIL_USER", "user")
    monkeypatch.setenv("TEST_MAIL_PASS", "synthetic-secret")
    assert (
        send_outlet(channel, _notice(), smtp_factory=factory) == "smtp_server_accepted"
    )
    assert (
        send_outlet(channel, _notice(), smtp_factory=factory) == "smtp_server_accepted"
    )
    assert calls[0][1]["context"].verify_mode == ssl.CERT_REQUIRED
    sent = [
        call for call in client.calls if isinstance(call, tuple) and call[0] == "send"
    ]
    assert sent[0][1]["Message-ID"] == sent[1][1]["Message-ID"]
    assert sent[0][2]["to_addrs"] == ["review@example.invalid"]
    assert "synthetic-secret" not in sent[0][1].as_string()
    assert "Human review required: true" in sent[0][1].get_content()
    assert ("login", ("user", "synthetic-secret")) in client.calls


def test_starttls_does_not_authenticate_before_tls(monkeypatch):
    channel = _smtp(
        security="starttls",
        port=587,
        username_env="TEST_MAIL_USER",
        password_env="TEST_MAIL_PASS",
    )
    monkeypatch.setenv("TEST_MAIL_USER", "user")
    monkeypatch.setenv("TEST_MAIL_PASS", "secret")
    client = _SMTP()
    send_outlet(channel, _notice(), smtp_factory=lambda *args, **kwargs: client)
    assert client.calls[:3] == ["ehlo", ("starttls", 2), "ehlo"]
    assert client.calls[3][0] == "login"


def test_smtp_refusal_and_secret_exception_are_content_free():
    client = _SMTP({"review@example.invalid": (550, b"sensitive reply")})
    with pytest.raises(
        NotificationDeliveryError, match="^notification_recipient_rejected$"
    ):
        send_outlet(_smtp(), _notice(), smtp_factory=lambda *args, **kwargs: client)

    def fail(*args, **kwargs):
        raise OSError("smtp-user-password-private")

    with pytest.raises(
        NotificationDeliveryError, match="^notification_transport_failed$"
    ):
        send_outlet(_smtp(), _notice(), smtp_factory=fail)


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        (b'{"code":19024,"msg":"private"}', 200, "notification_provider_rejected"),
        (b'{"code":false}', 200, "notification_provider_rejected"),
        (b"{}", 200, "notification_provider_rejected"),
        (b"not json", 200, "notification_response_invalid"),
        (b"x" * 8193, 200, "notification_response_invalid"),
        (b"{}", 302, "notification_http_rejected"),
        (b"{}", 500, "notification_http_rejected"),
    ],
)
def test_http_and_provider_failures_are_not_delivery(body, status, code, monkeypatch):
    monkeypatch.setenv("TEST_OUTLET_URL", "https://hooks.invalid/secret")
    with pytest.raises(NotificationDeliveryError, match="^" + code + "$"):
        send_outlet(_webhook(), _notice(), opener=_Opener(body, status))


def test_webhook_redacted_payload_stable_key_and_feishu_shape(monkeypatch):
    monkeypatch.setenv("TEST_OUTLET_URL", "https://hooks.invalid/secret")
    generic = _Opener(b"")
    assert (
        send_outlet(_webhook(provider="generic"), _notice(), opener=generic)
        == "webhook_http_accepted"
    )
    request, kwargs = generic.calls[0]
    assert json.loads(request.data) == _notice().to_dict()
    assert request.get_header("Idempotency-key") == "notification-1"
    assert kwargs["timeout"] == 5
    im = _Opener()
    assert send_outlet(_webhook(), _notice(), opener=im) == "webhook_provider_accepted"
    payload = json.loads(im.calls[0][0].data)
    assert payload["msg_type"] == "text" and "MARVIS" in payload["content"]["text"]
    assert "hooks.invalid" not in payload["content"]["text"]


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/hook",
        "https://user:pass@hooks.invalid/a",
        "https://hooks.invalid/a#secret",
        "file:///tmp/hook",
        "https://hooks.invalid:99999/hook",
    ],
)
def test_only_explicit_https_destination_without_userinfo_or_fragment(url, monkeypatch):
    monkeypatch.setenv("TEST_OUTLET_URL", url)
    with pytest.raises(
        NotificationDeliveryError, match="^notification_endpoint_invalid$"
    ):
        send_outlet(_webhook(), _notice(), opener=_Opener())


def test_configuration_is_explicit_closed_and_secret_references_only(tmp_path):
    assert load_notification_outlets(tmp_path).channels == ()
    directory = tmp_path / "settings"
    directory.mkdir()
    path = directory / "operations-notifications.json"
    for payload in [
        {
            "schema_version": "operations.outlets.v1",
            "channels": [_smtp().model_dump() | {"password": "raw-secret"}],
        },
        {
            "schema_version": "operations.outlets.v1",
            "channels": [_smtp().model_dump(), _smtp().model_dump()],
        },
        {
            "schema_version": "operations.outlets.v1",
            "channels": [_webhook().model_dump() | {"url_env": "https://secret"}],
        },
        {"schema_version": "future", "channels": []},
    ]:
        path.write_text(json.dumps(payload))
        with pytest.raises(
            NotificationConfigurationError,
            match="^operations_notification_configuration_invalid$",
        ):
            load_notification_outlets(tmp_path)
    path.write_text(_outlets(_smtp(), _webhook()).model_dump_json())
    assert len(load_notification_outlets(tmp_path).channels) == 2


def _queue(tmp_path, channels, send, *, clock=None):
    current = [datetime.now(UTC)]
    clock = clock or (lambda: current[0])
    store = OperationsStore(tmp_path / "ledger.sqlite", clock=clock)
    now = clock()
    anchor = now - timedelta(minutes=2)
    contract = ScheduleContract(
        schedule_id="private-schedule",
        revision=1,
        monitoring_ref="private-monitor",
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
    store.publish_schedule(contract, expected_revision=0)
    inbox = LocalInboxAdapter(store.db_path, clock=clock)
    adapter = DurableFanoutAdapter(
        inbox, channels, secret=SECRET, clock=clock, send=send
    )
    scheduler = LocalScheduler(
        store,
        executor=lambda request: MonitoringOutcome(
            level="red", evidence_ref="private-evidence", evidence_hash="e" * 64
        ),
        owner_id="worker-one",
        clock=clock,
        notification_adapter=adapter,
        notification_redactor=NotificationRedactor(SECRET),
    )
    return SimpleNamespace(
        current=current,
        store=store,
        contract=contract,
        inbox=inbox,
        adapter=adapter,
        scheduler=scheduler,
        clock=clock,
    )


def _notification(queue):
    return queue.store.list_notifications(
        queue.contract.schedule_id, queue.contract.calendar.period(0).key
    )[0]


def test_channel_receipts_survive_restart_and_retry_only_failed_outlet(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TEST_OUTLET_URL", "https://hooks.invalid/secret")
    calls = []

    def send(channel, notice, **kwargs):
        calls.append(channel.id)
        if channel.id == "im" and calls.count("im") == 1:
            raise NotificationDeliveryError("notification_provider_rejected")
        return (
            "smtp_server_accepted"
            if channel.kind == "smtp"
            else "webhook_provider_accepted"
        )

    queue = _queue(tmp_path, _outlets(_smtp(), _webhook()), send)
    first = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert first.succeeded == first.notifications_failed == 1
    notice = _notification(queue)
    outcome = queue.store.get_outcome(
        queue.contract.schedule_id, queue.contract.calendar.period(0).key
    )
    assert notice.status == "pending" and len(queue.inbox.list()) == 1
    assert len(queue.adapter.store.records(notice.notification_id)["receipts"]) == 1
    # Reassemble the real adapter as after process restart, preserving its DB.
    queue.scheduler._notification_adapter = DurableFanoutAdapter(
        queue.inbox,
        _outlets(_smtp(), _webhook()),
        secret=SECRET,
        clock=queue.clock,
        send=send,
    )
    queue.current[0] += timedelta(seconds=5)
    second = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert second.attempted == 0 and second.notifications_sent == 1
    assert calls == ["email", "im", "im"]
    assert (
        queue.store.get_outcome(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
        == outcome
    )
    records = DeliveryStore(queue.store.db_path).records(notice.notification_id)
    assert len(records["receipts"]) == 2 and len(records["attempts"]) == 3
    assert records["human_read_confirmed"] is False
    events = queue.store.list_events(
        queue.contract.schedule_id, queue.contract.calendar.period(0).key
    )
    payload = json.dumps([event.payload for event in events])
    assert "notification_provider_rejected" in payload
    assert "hooks.invalid" not in payload and "review@example.invalid" not in payload
    with connect(queue.store.db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE operations_notification_channel_receipts SET acknowledgement='fake'"
            )


def test_changed_destination_never_retargets_pending_notification(tmp_path):
    calls = []

    def fail(channel, notice, **kwargs):
        calls.append(channel.recipient)
        raise NotificationDeliveryError("notification_transport_failed")

    queue = _queue(tmp_path, _outlets(_smtp()), fail)
    queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    queue.scheduler._notification_adapter = DurableFanoutAdapter(
        queue.inbox,
        _outlets(_smtp(recipient="different@example.invalid")),
        secret=SECRET,
        clock=queue.clock,
        send=fail,
    )
    queue.current[0] += timedelta(seconds=5)
    report = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert report.notifications_failed == 1 and calls == ["review@example.invalid"]
    assert any(
        event.payload.get("error_code") == "notification_route_changed"
        for event in queue.store.list_events(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
    )


def test_missing_endpoint_keeps_local_delivery_and_does_not_send(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_OUTLET_URL", raising=False)
    queue = _queue(
        tmp_path, _outlets(_webhook()), lambda *a, **kw: pytest.fail("must not send")
    )
    report = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert report.notifications_failed == 1 and len(queue.inbox.list()) == 1


def test_endpoint_used_for_dispatch_is_the_same_value_pinned_for_route(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TEST_OUTLET_URL", "https://first.invalid/secret")
    seen = []

    def send(channel, notice, *, endpoint):
        monkeypatch.setenv("TEST_OUTLET_URL", "https://changed.invalid/secret")
        seen.append(endpoint)
        return "webhook_provider_accepted"

    queue = _queue(tmp_path, _outlets(_webhook()), send)
    assert (
        queue.scheduler.tick(
            catch_up_budget=1, notification_budget=1
        ).notifications_sent
        == 1
    )
    assert seen == ["https://first.invalid/secret"]


def test_changed_payload_cannot_poison_local_receipt_before_rejection(tmp_path):
    queue = _queue(tmp_path, _outlets(), lambda *a, **kw: pytest.fail("must not send"))
    queue.scheduler.tick(catch_up_budget=1, notification_budget=0)
    claim = queue.store.claim_notification(owner_id="payload-check")
    assert claim is not None
    changed_claim = replace(
        claim,
        notification=replace(
            claim.notification,
            notification=replace(claim.notification.notification, level="green"),
        ),
    )
    with pytest.raises(NotificationDeliveryError, match="notification_payload_changed"):
        queue.adapter.send_claim(changed_claim)
    assert queue.inbox.list() == []


def test_crash_after_external_side_effect_preserves_unknown_acknowledgement(tmp_path):
    calls = []

    def send(channel, notice, **kwargs):
        calls.append(notice.notification_id)
        if len(calls) == 1:
            raise SystemExit("simulated process exit after sending")
        return "smtp_server_accepted"

    queue = _queue(tmp_path, _outlets(_smtp()), send)
    with pytest.raises(SystemExit):
        queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    notice = _notification(queue)
    queue.current[0] += timedelta(seconds=31)
    recovery = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert (
        recovery.notifications_recovered == 1 and recovery.notifications_attempted == 0
    )
    queue.current[0] += timedelta(seconds=5)
    report = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert report.notifications_sent == 1 and calls[0] == calls[1]
    records = queue.adapter.store.records(notice.notification_id)
    assert [row["status"] for row in records["attempts"]] == ["unknown", "accepted"]
    assert len(records["receipts"]) == 1


def test_long_delivery_renews_notification_lease(tmp_path, monkeypatch):
    seen = []

    def send(channel, notice, **kwargs):
        time.sleep(1.35)
        seen.append(queue.store.recover_expired_notification_leases())
        return "smtp_server_accepted"

    queue = _queue(tmp_path, _outlets(_smtp()), send, clock=lambda: datetime.now(UTC))
    original = queue.store.claim_notification
    monkeypatch.setattr(
        queue.store,
        "claim_notification",
        lambda **kwargs: original(**kwargs, lease_seconds=1),
    )
    assert (
        queue.scheduler.tick(
            catch_up_budget=1, notification_budget=1
        ).notifications_sent
        == 1
    )
    assert seen == [()]
    assert not any(
        thread.name == "notification-lease" and thread.is_alive()
        for thread in threading.enumerate()
    )


def test_expired_notification_lease_cannot_be_renewed(tmp_path):
    queue = _queue(tmp_path, _outlets(), lambda *a, **kw: None)
    queue.scheduler.tick(catch_up_budget=1, notification_budget=0)
    claim = queue.store.claim_notification(owner_id="first", lease_seconds=1)
    queue.current[0] += timedelta(seconds=2)
    with pytest.raises(StaleNotificationLeaseError):
        queue.store.renew_notification_lease(claim, lease_seconds=30)


@pytest.mark.parametrize("invalidity", ["expired", "replaced_token"])
def test_stale_claim_cannot_freeze_destinations(tmp_path, invalidity):
    queue = _queue(
        tmp_path, _outlets(_smtp()), lambda *a, **kw: pytest.fail("must not send")
    )
    queue.scheduler.tick(catch_up_budget=1, notification_budget=0)
    claim = queue.store.claim_notification(owner_id="first", lease_seconds=1)
    if invalidity == "expired":
        queue.current[0] += timedelta(seconds=2)
    else:
        claim = replace(claim, lease_token="different-worker-token")
    with pytest.raises(NotificationDeliveryError, match="notification_lease_lost"):
        queue.adapter.send_claim(claim)
    with connect(queue.store.db_path) as conn:
        assert conn.execute("SELECT count(*) FROM operations_notification_routes").fetchone()[0] == 0


def test_missing_webhook_does_not_block_healthy_smtp(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_OUTLET_URL", raising=False)
    calls = []

    def send(channel, notice, **kwargs):
        calls.append(channel.id)
        return "smtp_server_accepted"

    queue = _queue(tmp_path, _outlets(_webhook(), _smtp()), send)
    report = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert report.notifications_failed == 1 and calls == ["email"]
    notice = _notification(queue)
    records = queue.adapter.store.records(notice.notification_id)
    assert notice.status == "pending" and len(queue.inbox.list()) == 1
    assert [receipt["channel_id"] for receipt in records["receipts"]] == ["email"]
    failures = [
        event
        for event in queue.store.list_events(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
        if event.event_type == "notification_channel_preparation_failed"
    ]
    assert len(failures) == 1
    assert failures[0].payload["channel_id"] == "im"
    assert failures[0].payload["notification_id"] == notice.notification_id
    assert failures[0].payload["error_code"] == "notification_secret_unavailable"


def test_repaired_endpoint_cannot_rebind_previously_unresolved_channel(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("TEST_OUTLET_URL", raising=False)
    calls = []

    def send(channel, notice, **kwargs):
        calls.append(channel.id)
        return (
            "smtp_server_accepted"
            if channel.kind == "smtp"
            else "webhook_provider_accepted"
        )

    queue = _queue(tmp_path, _outlets(_webhook(), _smtp()), send)
    first = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert first.notifications_failed == 1 and calls == ["email"]
    original = _notification(queue)
    before = queue.adapter.store.records(original.notification_id)

    monkeypatch.setenv("TEST_OUTLET_URL", "https://repaired.invalid/secret")
    queue.scheduler._notification_adapter = DurableFanoutAdapter(
        queue.inbox,
        _outlets(_webhook(), _smtp()),
        secret=SECRET,
        clock=queue.clock,
        send=send,
    )
    queue.current[0] += timedelta(seconds=5)
    second = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert second.notifications_failed == 1 and second.notifications_sent == 0
    assert calls == ["email"]
    assert _notification(queue).notification_id == original.notification_id
    assert queue.adapter.store.records(original.notification_id) == before
    assert len(queue.inbox.list()) == 1
    assert any(
        event.event_type == "notification_channel_preparation_failed"
        and event.payload.get("channel_id") == "im"
        and event.payload.get("error_code") == "notification_route_changed"
        for event in queue.store.list_events(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
    )
    # The repaired destination belongs to a newly generated notification only.
    new_schedule = replace(queue.contract, schedule_id="new-schedule")
    queue.store.publish_schedule(new_schedule, expected_revision=0)
    fresh = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert fresh.notifications_sent == 1
    new_notice = queue.store.list_notifications(
        new_schedule.schedule_id, new_schedule.calendar.period(0).key
    )[0]
    assert new_notice.notification_id != original.notification_id
    assert calls == ["email", "im", "email"]
    assert len(queue.adapter.store.records(new_notice.notification_id)["receipts"]) == 2
    assert queue.adapter.store.records(original.notification_id) == before


def test_final_crash_attempt_becomes_unknown_even_when_retries_exhausted(tmp_path):
    def crash(*args, **kwargs):
        raise SystemExit("after send")

    queue = _queue(tmp_path, _outlets(_smtp()), crash)
    queue.scheduler._notification_retry_policy = RetryPolicy(
        max_attempts=1, initial_backoff_seconds=0, multiplier=1, max_backoff_seconds=0
    )
    with pytest.raises(SystemExit):
        queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    queue.current[0] += timedelta(seconds=31)
    queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    record = _notification(queue)
    assert record.status == "exhausted"
    attempts = queue.adapter.store.records(record.notification_id)["attempts"]
    assert len(attempts) == 1 and attempts[0]["status"] == "unknown"
    assert (
        attempts[0]["finished_at"]
        and attempts[0]["error_code"] == "delivery_acknowledgement_unknown"
    )
    assert attempts[0]["acknowledgement"] is None
    assert queue.adapter.store.records(record.notification_id)["receipts"] == []
    unknown_events = [
        event
        for event in queue.store.list_events(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
        if event.event_type == "notification_channel_unknown"
    ]
    assert len(unknown_events) == 1
    assert unknown_events[0].payload["attempt_id"] == attempts[0]["attempt_id"]
    assert queue.store.recover_expired_notification_leases() == ()
    assert queue.adapter.store.records(record.notification_id)["attempts"] == attempts


@pytest.mark.parametrize("recover_lease", [False, True])
def test_lease_loss_during_first_channel_prevents_starting_next_channel(
    tmp_path, recover_lease
):
    calls = []

    def send(channel, notice, **kwargs):
        calls.append(channel.id)
        queue.current[0] += timedelta(seconds=31)
        if recover_lease:
            queue.store.recover_expired_notification_leases()
        return "smtp_server_accepted"

    queue = _queue(tmp_path, _outlets(_smtp(), _smtp(id="second")), send)
    queue.scheduler._notification_retry_policy = RetryPolicy(
        max_attempts=1, initial_backoff_seconds=0, multiplier=1, max_backoff_seconds=0
    )
    report = queue.scheduler.tick(catch_up_budget=1, notification_budget=1)
    assert report.notifications_sent == 0 and calls == ["email"]
    records = queue.adapter.store.records(_notification(queue).notification_id)
    assert len(records["receipts"]) == 1
    assert len(records["attempts"]) == 1
    assert records["attempts"][0]["channel_id"] == "email"
    assert records["attempts"][0]["status"] == (
        "unknown" if recover_lease else "accepted"
    )
    if recover_lease:
        assert _notification(queue).status == "exhausted"
        attempt = records["attempts"][0]
        assert attempt["acknowledgement"] is None
        assert attempt["error_code"] == "delivery_acknowledgement_unknown"
        receipt = records["receipts"][0]
        assert receipt["attempt_id"] == attempt["attempt_id"]
        assert receipt["acknowledgement"] == "smtp_server_accepted"
        events = queue.store.list_events(
            queue.contract.schedule_id, queue.contract.calendar.period(0).key
        )
        late_events = [
            event
            for event in events
            if event.event_type == "notification_channel_late_accepted"
        ]
        assert len(late_events) == 1
        assert late_events[0].payload["attempt_id"] == attempt["attempt_id"]
        assert late_events[0].payload["acknowledgement"] == "smtp_server_accepted"
        assert late_events[0].payload["human_read_confirmed"] is False
        assert any(
            event.event_type == "notification_channel_unknown"
            and event.payload.get("attempt_id") == attempt["attempt_id"]
            for event in events
        )


@pytest.mark.parametrize("active_claim", [False, True])
def test_direct_send_without_claim_cannot_dispatch(tmp_path, active_claim):
    calls = []
    queue = _queue(
        tmp_path,
        _outlets(_smtp()),
        lambda channel, notice, **kwargs: calls.append(channel.id)
        or "smtp_server_accepted",
    )
    queue.scheduler.tick(catch_up_budget=1, notification_budget=0)
    if active_claim:
        assert queue.store.claim_notification(owner_id="real-owner") is not None
    notice = _notification(queue)
    with pytest.raises(NotificationDeliveryError, match="^notification_lease_lost$"):
        queue.adapter.send(notice.notification)
    assert calls == []
    assert queue.inbox.list() == []
    assert queue.adapter.store.records(notice.notification_id)["attempts"] == []
    assert queue.adapter.store.records(notice.notification_id)["receipts"] == []
