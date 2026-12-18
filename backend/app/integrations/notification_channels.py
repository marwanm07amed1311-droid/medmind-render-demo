"""Outbound message channels (SMS, WhatsApp, e-mail, push) behind one small interface.

Delivery reuses the project's n8n webhook integration: each channel posts a
signed JSON body to its webhook (NOTIFICATION_CHANNEL_WEBHOOKS "sms=...,
whatsapp=...,email=...,push=..."). WhatsApp falls back to the existing
N8N_WHATSAPP_WEBHOOK_URL. The signature header is HMAC-SHA256 over
"<timestamp>.<body>" with NOTIFICATION_WEBHOOK_SECRET (or
N8N_WHATSAPP_WEBHOOK_SECRET), the same scheme the inbound webhook verifier uses.

Message text is provided by the caller and is always neutral (templates) or a
one-time code; the destination is passed through and never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger("uvicorn.error")


class ChannelUnavailable(Exception):
    """The channel is not configured on this deployment."""


class DeliveryFailed(Exception):
    def __init__(self, code: str, *, permanent: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.permanent = permanent


class ChannelGateway(Protocol):
    def available(self, channel: str) -> bool: ...

    def send(self, *, channel: str, destination: str, text: str, idempotency_key: str) -> str: ...


class WebhookChannelGateway:
    def __init__(self, settings: Settings | None = None, client: httpx.Client | None = None) -> None:
        self.settings = settings or get_settings()
        self.urls = Settings.pairs(self.settings.notification_channel_webhooks)
        legacy = os.getenv("N8N_WHATSAPP_WEBHOOK_URL")
        if legacy and "whatsapp" not in self.urls:
            self.urls["whatsapp"] = legacy
        secret = self.settings.notification_webhook_secret
        self.secret = secret.get_secret_value() if secret else os.getenv("N8N_WHATSAPP_WEBHOOK_SECRET", "")
        self.client = client

    def available(self, channel: str) -> bool:
        return bool(self.urls.get(channel)) and bool(self.secret)

    def send(self, *, channel: str, destination: str, text: str, idempotency_key: str) -> str:
        if not self.available(channel):
            raise ChannelUnavailable(channel)
        body = json.dumps(
            {"channel": channel, "to": destination, "text": text, "idempotency_key": idempotency_key},
            ensure_ascii=False,
        ).encode("utf-8")
        timestamp = str(int(time.time()))
        signature = hmac.new(self.secret.encode("utf-8"), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-MedMind-Timestamp": timestamp,
            "X-MedMind-Signature": f"sha256={signature}",
            "Idempotency-Key": idempotency_key,
        }
        client = self.client or httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0))
        try:
            response = client.post(self.urls[channel], content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise DeliveryFailed("CHANNEL_TRANSPORT_ERROR") from exc
        finally:
            if self.client is None:
                client.close()
        if response.status_code >= 500 or response.status_code == 429:
            raise DeliveryFailed(f"CHANNEL_HTTP_{response.status_code}")
        if response.status_code >= 400:
            raise DeliveryFailed(f"CHANNEL_HTTP_{response.status_code}", permanent=True)
        try:
            message_id = str(response.json().get("message_id") or "")
        except ValueError:
            message_id = ""
        return message_id[:120] or idempotency_key[:120]


@dataclass
class RecordingChannelGateway:
    """In-memory gateway for tests and local development: records messages, can fail on demand."""

    channels: frozenset[str] = frozenset({"sms", "whatsapp", "email", "push"})
    sent: list[dict] = field(default_factory=list)
    fail_next: int = 0
    fail_permanently: bool = False

    def available(self, channel: str) -> bool:
        return channel in self.channels

    def send(self, *, channel: str, destination: str, text: str, idempotency_key: str) -> str:
        if channel not in self.channels:
            raise ChannelUnavailable(channel)
        if self.fail_next > 0:
            self.fail_next -= 1
            raise DeliveryFailed("SIMULATED_FAILURE", permanent=self.fail_permanently)
        self.sent.append({"channel": channel, "to": destination, "text": text, "key": idempotency_key})
        return f"msg-{len(self.sent)}"


_gateway: ChannelGateway | None = None


def get_channel_gateway() -> ChannelGateway:
    """FastAPI dependency and worker accessor. Tests replace it with set_channel_gateway()."""
    global _gateway
    if _gateway is None:
        _gateway = WebhookChannelGateway()
    return _gateway


def set_channel_gateway(gateway: ChannelGateway | None) -> None:
    global _gateway
    _gateway = gateway
