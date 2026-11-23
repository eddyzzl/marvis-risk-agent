"""Explicit SMTP and HTTPS outlets; only redacted notifications cross this seam."""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import parseaddr
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
from typing import Annotated, Literal
from urllib.parse import urlsplit
from urllib.request import (
    HTTPSHandler,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from marvis.operations.notifications import (
    NotificationDeliveryError,
    RedactedNotification,
)

_ENV = r"^[A-Z][A-Z0-9_]{0,127}$"


class Outlet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    timeout_seconds: StrictInt = Field(default=5, ge=1, le=10)


class SMTPOutlet(Outlet):
    kind: Literal["smtp"]
    host: str = Field(min_length=1, max_length=253)
    port: StrictInt = Field(ge=1, le=65535)
    security: Literal["tls", "starttls"]
    sender: str
    recipient: str
    username_env: str | None = Field(default=None, pattern=_ENV)
    password_env: str | None = Field(default=None, pattern=_ENV)

    @field_validator("sender", "recipient")
    @classmethod
    def mailbox(cls, value):
        if (
            any(c in value for c in "\r\n\0")
            or len(value) > 254
            or parseaddr(value)[1] != value
            or value.count("@") != 1
        ):
            raise ValueError("a single bare email address is required")
        return value

    @field_validator("host")
    @classmethod
    def hostname(cls, value):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:-]*", value):
            raise ValueError("invalid SMTP hostname")
        return value

    @model_validator(mode="after")
    def paired_credentials(self):
        if bool(self.username_env) != bool(self.password_env):
            raise ValueError("both credential environment references are required")
        return self


class WebhookOutlet(Outlet):
    kind: Literal["webhook"]
    provider: Literal["generic", "feishu"]
    url_env: str = Field(pattern=_ENV)
    bearer_token_env: str | None = Field(default=None, pattern=_ENV)


class NotificationOutlets(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["operations.outlets.v1"]
    channels: tuple[
        Annotated[SMTPOutlet | WebhookOutlet, Field(discriminator="kind")], ...
    ] = Field(max_length=8)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({channel.id for channel in self.channels}) != len(self.channels):
            raise ValueError("duplicate outlet id")
        return self


class NotificationConfigurationError(ValueError):
    pass


def load_notification_outlets(workspace: Path) -> NotificationOutlets:
    path = workspace / "settings" / "operations-notifications.json"
    if not path.exists():
        return NotificationOutlets(schema_version="operations.outlets.v1", channels=())
    try:
        if path.stat().st_size > 32_768:
            raise ValueError("oversize")
        return NotificationOutlets.model_validate_json(path.read_bytes())
    except (ValueError, OSError):
        raise NotificationConfigurationError(
            "operations_notification_configuration_invalid"
        ) from None


def _env(name):
    value = os.environ.get(name, "")
    if not value or len(value) > 8192 or any(c in value for c in "\r\n\0"):
        raise NotificationDeliveryError("notification_secret_unavailable")
    return value


def _url(channel):
    value = _env(channel.url_env)
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise NotificationDeliveryError("notification_endpoint_invalid")
    # Accessing .port also checks malformed/out-of-range ports.
    try:
        parsed.port
    except ValueError:
        raise NotificationDeliveryError("notification_endpoint_invalid") from None
    return value


def route_identity(channel, secret, *, endpoint=None):
    """Pin the destination, excluding rotatable authentication and timeouts."""
    if isinstance(channel, SMTPOutlet):
        destination = [
            channel.kind,
            channel.host,
            channel.port,
            channel.security,
            channel.sender,
            channel.recipient,
        ]
    else:
        destination = [
            channel.kind,
            channel.provider,
            endpoint if endpoint is not None else _url(channel),
        ]
    digest = hmac.new(
        secret, json.dumps(destination, separators=(",", ":")).encode(), hashlib.sha256
    ).hexdigest()
    return {"id": channel.id, "kind": channel.kind, "target_hash": digest}


def notification_text(notification: RedactedNotification) -> str:
    # The message contains no user-defined names, task IDs, source URLs or metrics.
    return (
        "MARVIS monitoring completed\n"
        f"Level: {notification.level}\n"
        f"Human review required: {str(notification.human_review_required).lower()}\n"
        f"Notification: {notification.notification_id}\n"
        "Open the MARVIS notification inbox to review the evidence.\n"
        "This message does not authorize an automatic action."
    )


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_outlet(
    channel, notification, *, endpoint=None, smtp_factory=None, opener=None
):
    """Return a transport acknowledgement, never a human-read claim."""
    try:
        if not isinstance(notification, RedactedNotification) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,128}", notification.notification_id
        ):
            raise NotificationDeliveryError("notification_payload_invalid")
        if isinstance(channel, SMTPOutlet):
            return _send_smtp(channel, notification, smtp_factory=smtp_factory)
        return _send_webhook(channel, notification, endpoint=endpoint, opener=opener)
    except NotificationDeliveryError:
        raise
    except Exception:
        # Transport exceptions may include credentials, addresses and response bodies.
        raise NotificationDeliveryError("notification_transport_failed") from None


def _send_smtp(channel, notification, *, smtp_factory):
    message = EmailMessage()
    message["From"] = channel.sender
    message["To"] = channel.recipient
    message["Subject"] = f"MARVIS monitoring: {notification.level}"
    identity = hashlib.sha256(
        f"{notification.notification_id}\0{channel.id}".encode()
    ).hexdigest()
    message["Message-ID"] = f"<{identity}@marvis.notifications.invalid>"
    message.set_content(notification_text(notification))
    context = ssl.create_default_context()
    factory = smtp_factory or (
        smtplib.SMTP_SSL if channel.security == "tls" else smtplib.SMTP
    )
    kwargs = {"timeout": channel.timeout_seconds}
    if channel.security == "tls":
        kwargs["context"] = context
    with factory(channel.host, channel.port, **kwargs) as client:
        if channel.security == "starttls":
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        if channel.username_env:
            client.login(_env(channel.username_env), _env(channel.password_env))
        refused = client.send_message(
            message, from_addr=channel.sender, to_addrs=[channel.recipient]
        )
        if refused:
            raise NotificationDeliveryError("notification_recipient_rejected")
    return "smtp_server_accepted"


def _send_webhook(channel, notification, *, endpoint, opener):
    url = _url(channel) if endpoint is None else endpoint
    payload = (
        notification.to_dict()
        if channel.provider == "generic"
        else {
            "msg_type": "text",
            "content": {"text": notification_text(notification)},
        }
    )
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": notification.notification_id,
    }
    if channel.bearer_token_env:
        headers["Authorization"] = "Bearer " + _env(channel.bearer_token_env)
    request = Request(url, data=data, headers=headers, method="POST")
    if opener is None:
        # Secrets must not follow redirects or environment-derived proxy routes.
        opener = build_opener(
            ProxyHandler({}),
            HTTPSHandler(context=ssl.create_default_context()),
            _NoRedirect(),
        )
    with opener.open(request, timeout=channel.timeout_seconds) as response:
        if not 200 <= response.status < 300:
            raise NotificationDeliveryError("notification_http_rejected")
        body = response.read(8193)
        if len(body) > 8192:
            raise NotificationDeliveryError("notification_response_invalid")
        if channel.provider == "feishu":
            try:
                result = json.loads(body)
            except (ValueError, UnicodeError):
                raise NotificationDeliveryError(
                    "notification_response_invalid"
                ) from None
            if (
                not isinstance(result, dict)
                or type(result.get("code")) is not int
                or result["code"] != 0
            ):
                raise NotificationDeliveryError("notification_provider_rejected")
    return (
        "webhook_provider_accepted"
        if channel.provider == "feishu"
        else "webhook_http_accepted"
    )
