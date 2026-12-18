"""Field-level protection for contact values and identifiers (gap analysis 6, "Sensitive data").

- encrypt/decrypt with Fernet (key rotation: CONTACT_ENCRYPTION_KEY may list several
  comma-separated keys; the first encrypts, all decrypt);
- a keyed blind index (HMAC-SHA256 with a domain prefix) for exact lookup;
- masking for display.

National IDs keep the existing PatientIdentityProtector hash so both lookups agree.
"""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

from cryptography.fernet import Fernet, MultiFernet

from app.core.config import Settings, get_settings
from app.core.patient_identity import normalize_phone_digits


class FieldProtectionConfigError(RuntimeError):
    pass


def normalize_email(value: str) -> str:
    return value.strip().lower()


def normalize_contact(contact_type: str, value: str) -> str:
    if contact_type == "email":
        normalized = normalize_email(value)
        if "@" not in normalized or len(normalized) > 254:
            raise ValueError("invalid email")
        return normalized
    phone = normalize_phone_digits(value)
    if phone is None:
        raise ValueError("invalid phone")
    return phone


def mask_contact(contact_type: str, normalized: str) -> str:
    if contact_type == "email":
        local, _, domain = normalized.partition("@")
        return (local[:1] + "***@" + domain) if domain else "***"
    return "*" * max(len(normalized) - 3, 0) + normalized[-3:]


class FieldProtector:
    def __init__(self, *, hash_key: str, encryption_keys: list[str]) -> None:
        if len(hash_key.encode("utf-8")) < 32:
            raise FieldProtectionConfigError("The blind-index key must contain at least 32 bytes.")
        if not encryption_keys:
            raise FieldProtectionConfigError("An encryption key is required.")
        try:
            self._fernet = MultiFernet([Fernet(k.strip().encode("ascii")) for k in encryption_keys])
        except (ValueError, UnicodeEncodeError) as exc:
            raise FieldProtectionConfigError("The field encryption key is not a valid Fernet key.") from exc
        self._hash_key = hash_key.encode("utf-8")

    def blind_index(self, domain: str, normalized: str) -> str:
        return hmac.new(self._hash_key, f"{domain}:{normalized}".encode("utf-8"), hashlib.sha256).hexdigest()

    def encrypt(self, normalized: str) -> bytes:
        return self._fernet.encrypt(normalized.encode("utf-8"))

    def decrypt(self, token: bytes) -> str:
        return self._fernet.decrypt(token).decode("utf-8")

    def rotate(self, token: bytes) -> bytes:
        return self._fernet.rotate(token)


@lru_cache(maxsize=4)
def _build(hash_key: str, encryption_keys: tuple[str, ...]) -> FieldProtector:
    return FieldProtector(hash_key=hash_key, encryption_keys=list(encryption_keys))


def get_field_protector(settings: Settings | None = None) -> FieldProtector:
    settings = settings or get_settings()
    hash_key = settings.contact_hash_key or settings.national_id_hash_key
    enc = settings.contact_encryption_key or settings.national_id_encryption_key
    if hash_key is None or enc is None:
        raise FieldProtectionConfigError("CONTACT_HASH_KEY / CONTACT_ENCRYPTION_KEY are not configured.")
    keys = tuple(k for k in enc.get_secret_value().split(",") if k.strip())
    return _build(hash_key.get_secret_value().strip(), keys)
