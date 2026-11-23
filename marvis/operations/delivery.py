"""Durable fanout receipts layered on the scheduler's fenced retry queue."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import uuid

from marvis.db_schema import connect
from marvis.operations.notifications import NotificationDeliveryError
from marvis.operations.outbound import WebhookOutlet, _url, route_identity, send_outlet
from marvis.operations.repository import _write_event


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


class DeliveryStore:
    def __init__(self, db_path, *, clock=None):
        self.db_path = db_path
        self.clock = clock or (lambda: datetime.now(UTC))

    def validate_payload(self, notification):
        digest = _hash(_json(notification.to_dict()))
        with connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_hash FROM operations_notification_outbox WHERE notification_id=?",
                (notification.notification_id,),
            ).fetchone()
        if row is None or row["payload_hash"] != digest:
            raise NotificationDeliveryError("notification_payload_changed")

    def pin_routes(self, notification, routes, *, claim):
        payload_hash = _hash(_json(notification.to_dict()))
        routes_json = _json(sorted(routes, key=lambda route: route["id"]))
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._require_claim(conn, notification.notification_id, claim, self.clock())
            outbox = conn.execute(
                "SELECT payload_hash FROM operations_notification_outbox WHERE notification_id=?",
                (notification.notification_id,),
            ).fetchone()
            if outbox is None or outbox["payload_hash"] != payload_hash:
                raise NotificationDeliveryError("notification_payload_changed")
            row = conn.execute(
                "SELECT * FROM operations_notification_routes WHERE notification_id=?",
                (notification.notification_id,),
            ).fetchone()
            if row is not None:
                if (
                    row["payload_hash"] != payload_hash
                    or [(r["id"], r["kind"]) for r in json.loads(row["routes_json"])]
                    != [(r["id"], r["kind"]) for r in json.loads(routes_json)]
                ):
                    raise NotificationDeliveryError("notification_route_changed")
            else:
                conn.execute(
                    "INSERT INTO operations_notification_routes VALUES (?,?,?,?,?)",
                    (
                        notification.notification_id,
                        payload_hash,
                        routes_json,
                        _hash(routes_json),
                        self.clock().isoformat(),
                    ),
                )
        return payload_hash

    def start_attempt(self, notification_id, route, payload_hash, *, claim):
        now = self.clock()
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._require_claim(conn, notification_id, claim, now)
            pinned = conn.execute(
                "SELECT payload_hash,routes_json FROM operations_notification_routes WHERE notification_id=?",
                (notification_id,),
            ).fetchone()
            if (
                pinned is None
                or pinned["payload_hash"] != payload_hash
                or route not in json.loads(pinned["routes_json"])
            ):
                raise NotificationDeliveryError("notification_route_changed")
            prior = conn.execute(
                "SELECT target_hash FROM operations_notification_channel_attempts WHERE notification_id=? AND channel_id=? ORDER BY started_at LIMIT 1",
                (notification_id, route["id"]),
            ).fetchone()
            if prior is not None and prior["target_hash"] != route["target_hash"]:
                raise NotificationDeliveryError("notification_route_changed")
            receipt = conn.execute(
                "SELECT * FROM operations_notification_channel_receipts WHERE notification_id=? AND channel_id=?",
                (notification_id, route["id"]),
            ).fetchone()
            if receipt is not None:
                if (
                    receipt["target_hash"] != route["target_hash"]
                    or receipt["payload_hash"] != payload_hash
                ):
                    raise NotificationDeliveryError("notification_route_changed")
                return None
            # A previous process stopped before recording its acknowledgement.
            # Its external side effect may have landed: retain this uncertainty.
            previous = conn.execute(
                "SELECT attempt_id FROM operations_notification_channel_attempts WHERE notification_id=? AND channel_id=? AND status='sending'",
                (notification_id, route["id"]),
            ).fetchall()
            for old in previous:
                conn.execute(
                    "UPDATE operations_notification_channel_attempts SET status='unknown',finished_at=?,error_code='delivery_acknowledgement_unknown' WHERE attempt_id=?",
                    (now.isoformat(), old["attempt_id"]),
                )
                self._event(
                    conn,
                    notification_id,
                    route["id"],
                    "unknown",
                    now,
                    {
                        "attempt_id": old["attempt_id"],
                        "error_code": "delivery_acknowledgement_unknown",
                    },
                )
            attempt_id = uuid.uuid4().hex
            conn.execute(
                """INSERT INTO operations_notification_channel_attempts
                (attempt_id,notification_id,channel_id,transport,target_hash,payload_hash,started_at,status)
                VALUES (?,?,?,?,?,?,?,'sending')""",
                (
                    attempt_id,
                    notification_id,
                    route["id"],
                    route["kind"],
                    route["target_hash"],
                    payload_hash,
                    now.isoformat(),
                ),
            )
            self._event(
                conn,
                notification_id,
                route["id"],
                "started",
                now,
                {"attempt_id": attempt_id},
            )
        return attempt_id

    @staticmethod
    def _require_claim(conn, notification_id, claim, now):
        authority = conn.execute(
            "SELECT status,lease_token,lease_expires_at FROM operations_notification_outbox WHERE notification_id=?",
            (notification_id,),
        ).fetchone()
        if (
            claim.notification.notification_id != notification_id
            or authority is None
            or authority["status"] != "sending"
            or authority["lease_token"] != claim.lease_token
            or not authority["lease_expires_at"]
            or datetime.fromisoformat(authority["lease_expires_at"]) <= now
        ):
            raise NotificationDeliveryError("notification_lease_lost")

    def finish_attempt(self, attempt_id, *, acknowledgement=None, error_code=None):
        now = self.clock()
        if acknowledgement not in {
            None,
            "smtp_server_accepted",
            "webhook_provider_accepted",
            "webhook_http_accepted",
        }:
            raise ValueError("unsupported transport acknowledgement")
        if (acknowledgement is None) == (error_code is None):
            raise ValueError("exactly one outcome is required")
        if error_code is not None and error_code not in NotificationDeliveryError.CODES:
            raise ValueError("unsupported transport failure code")
        with connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            attempt = conn.execute(
                "SELECT * FROM operations_notification_channel_attempts WHERE attempt_id=?",
                (attempt_id,),
            ).fetchone()
            if attempt is None or attempt["status"] not in {"sending", "unknown"}:
                raise NotificationDeliveryError("notification_transport_failed")
            state = "accepted" if acknowledgement else "failed"
            late = attempt["status"] == "unknown"
            if not late:
                conn.execute(
                    "UPDATE operations_notification_channel_attempts SET status=?,finished_at=?,error_code=?,acknowledgement=? WHERE attempt_id=?",
                    (state, now.isoformat(), error_code, acknowledgement, attempt_id),
                )
            if acknowledgement:
                conn.execute(
                    """INSERT INTO operations_notification_channel_receipts VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(notification_id,channel_id) DO NOTHING""",
                    (
                        attempt["notification_id"],
                        attempt["channel_id"],
                        attempt["transport"],
                        attempt["target_hash"],
                        attempt["payload_hash"],
                        now.isoformat(),
                        acknowledgement,
                        attempt_id,
                    ),
                )
            self._event(
                conn,
                attempt["notification_id"],
                attempt["channel_id"],
                "late_" + state if late else state,
                now,
                {
                    "attempt_id": attempt_id,
                    "acknowledgement": acknowledgement,
                    "error_code": error_code,
                    "human_read_confirmed": False,
                },
            )

    def preparation_failed(self, notification_id, channel_id, code):
        with connect(self.db_path) as conn:
            self._event(
                conn,
                notification_id,
                channel_id,
                "preparation_failed",
                self.clock(),
                {"error_code": code},
            )

    def records(self, notification_id):
        with connect(self.db_path) as conn:
            attempts = conn.execute(
                "SELECT * FROM operations_notification_channel_attempts WHERE notification_id=? ORDER BY started_at,attempt_id",
                (notification_id,),
            ).fetchall()
            receipts = conn.execute(
                "SELECT * FROM operations_notification_channel_receipts WHERE notification_id=? ORDER BY channel_id",
                (notification_id,),
            ).fetchall()
        return {
            "attempts": [dict(row) for row in attempts],
            "receipts": [dict(row) for row in receipts],
            "human_read_confirmed": False,
        }

    @staticmethod
    def _event(conn, notification_id, channel_id, state, now, detail):
        row = conn.execute(
            "SELECT schedule_id,period_key,run_id FROM operations_notification_outbox WHERE notification_id=?",
            (notification_id,),
        ).fetchone()
        _write_event(
            conn,
            schedule_id=row["schedule_id"],
            period_key=row["period_key"],
            run_id=row["run_id"],
            event_type="notification_channel_" + state,
            payload={
                "notification_id": notification_id,
                "channel_id": channel_id,
                **detail,
            },
            created_at=now,
        )


class DurableFanoutAdapter:
    """Keep local delivery, pin explicit outlets and skip accepted channels."""

    def __init__(self, inbox, outlets, *, secret, clock=None, send=None):
        self.inbox = inbox
        self.outlets = outlets
        self.secret = secret
        self.store = DeliveryStore(inbox.db_path, clock=clock)
        self._send = send or send_outlet

    def send(self, notification):
        self.store.validate_payload(notification)
        raise NotificationDeliveryError("notification_lease_lost")

    def send_claim(self, claim):
        notification = claim.notification.notification
        # External transport failure must not make the local inbox unavailable.
        self.store.validate_payload(notification)
        self.inbox.send(notification)
        prepared = []
        for channel in self.outlets.channels:
            try:
                endpoint = _url(channel) if isinstance(channel, WebhookOutlet) else None
                route = route_identity(channel, self.secret, endpoint=endpoint)
                error = None
            except Exception as exc:
                endpoint = None
                error = (
                    exc.code
                    if isinstance(exc, NotificationDeliveryError)
                    else "notification_transport_failed"
                )
                # An unresolved destination is never rebound by a later config
                # change. New notifications can use the repaired configuration.
                route = {"id": channel.id, "kind": channel.kind, "unresolved": True}
            prepared.append((channel, endpoint, route, error))
        routes = [route for _, _, route, _ in prepared]
        payload_hash = self.store.pin_routes(notification, routes, claim=claim)
        errors = []
        for channel, endpoint, route, error in prepared:
            attempt_id = None
            try:
                if error:
                    raise NotificationDeliveryError(error)
                attempt_id = self.store.start_attempt(
                    notification.notification_id, route, payload_hash, claim=claim
                )
                if attempt_id is None:
                    continue
                acknowledgement = self._send(channel, notification, endpoint=endpoint)
            except Exception as exc:
                code = (
                    exc.code
                    if isinstance(exc, NotificationDeliveryError)
                    else "notification_transport_failed"
                )
                if attempt_id is None:
                    self.store.preparation_failed(
                        notification.notification_id, channel.id, code
                    )
                else:
                    self.store.finish_attempt(attempt_id, error_code=code)
                errors.append(code)
            else:
                self.store.finish_attempt(attempt_id, acknowledgement=acknowledgement)
        if errors:
            raise NotificationDeliveryError(errors[0])
