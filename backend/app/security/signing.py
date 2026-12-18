"""Opaque-token hashing, short-lived signed download URLs and inbound webhook signatures."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from app.core.config import Settings, get_settings


def new_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str | bytes) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def hmac_hex(key: str, value: str) -> str:
    return hmac.new(key.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()


class SignedUrlError(Exception):
    pass


def _url_key(settings: Settings) -> bytes:
    key = settings.signed_url_key or settings.jwt_secret_key
    if key is None or len(key.get_secret_value().strip()) < 32:
        raise SignedUrlError("SIGNED_URL_KEY (32+ bytes) is not configured.")
    return key.get_secret_value().strip().encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_download_token(
    *, document_id: UUID, actor_key: str, purpose: str, settings: Settings | None = None, now: float | None = None,
    extra: dict | None = None,
) -> tuple[str, int]:
    """A token bound to one document, one actor and a short expiry. Returns (token, expires_epoch).

    extra: optional additional signed claims (e.g. the issuing session, audit D-27); the core
    claims d/a/p/e cannot be overridden.
    """
    settings = settings or get_settings()
    expires = int((now or time.time()) + settings.signed_url_seconds)
    claims = {**(extra or {}), "d": str(document_id), "a": actor_key, "p": purpose, "e": expires}
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_url_key(settings), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{signature}", expires


def verify_download_token(token: str, *, settings: Settings | None = None, now: float | None = None) -> dict:
    settings = settings or get_settings()
    try:
        body, signature = token.split(".", 1)
        expected = _b64(hmac.new(_url_key(settings), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, signature):
            raise SignedUrlError("bad signature")
        claims = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError) as exc:
        raise SignedUrlError("malformed") from exc
    if int(claims.get("e", 0)) < int(now or time.time()):
        raise SignedUrlError("expired")
    return claims


def verify_webhook_signature(
    *, secret: str, timestamp: str, body: bytes, signature: str, tolerance_seconds: int, now: float | None = None
) -> bool:
    """HMAC-SHA256 over "<timestamp>.<raw body>", hex, compared in constant time, within a time window."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(int(now or time.time()) - ts) > tolerance_seconds:
        return False
    expected = hmac.new(secret.encode("utf-8"), f"{ts}.".encode("ascii") + body, hashlib.sha256).hexdigest()
    candidate = signature.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, candidate)
