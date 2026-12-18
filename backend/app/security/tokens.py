"""Access-token creation and verification for staff and patients.

Signing (P0.1, gap analysis 5.2):
- HS256 with JWT_SECRET_KEY (the existing deployment mode) or
- RS256 / ES256 with JWT_SIGNING_KEY_PEM and JWT_SIGNING_KEY_ID. The key id is
  written into the token header ("kid"); verification accepts the current key
  and the previous public keys listed in JWT_PREVIOUS_PUBLIC_KEYS, so keys can
  be rotated without logging everybody out.

Token types never overlap: "access" (staff), "patient_access" (patient portal)
and "mfa_pending" (between password and second factor). Each decoder accepts
only its own type, so a patient token can never reach a staff route.
"""

from dataclasses import dataclass, field
from datetime import (
    datetime,
    timedelta,
    timezone,
)
from functools import lru_cache
from pathlib import Path
from uuid import (
    UUID,
    uuid4,
)

import jwt
from jwt import (
    ExpiredSignatureError,
    InvalidTokenError,
)

from app.core.config import (
    Settings,
    get_settings,
)

ASYMMETRIC_ALGORITHMS = frozenset({"RS256", "ES256"})


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: UUID
    membership_id: UUID
    provider_id: UUID
    jti: UUID
    # P0.1: the login session (refresh/logout) and whether a second factor was used.
    session_id: UUID | None = None
    mfa: bool = False
    expires_at: datetime | None = field(default=None, compare=False)


@dataclass(frozen=True)
class PatientTokenClaims:
    patient_account_id: UUID
    patient_id: UUID
    session_id: UUID
    jti: UUID
    expires_at: datetime


@dataclass(frozen=True)
class MfaPendingClaims:
    user_id: UUID
    membership_id: UUID
    provider_id: UUID
    jti: UUID


class TokenError(Exception):
    pass


def _get_jwt_secret(
    settings: Settings,
) -> str:

    if settings.jwt_secret_key is None:
        raise RuntimeError(
            "JWT_SECRET_KEY is required."
        )

    secret = (
        settings.jwt_secret_key
        .get_secret_value()
        .strip()
    )

    if not secret:
        raise RuntimeError(
            "JWT_SECRET_KEY is required."
        )

    return secret


@lru_cache(maxsize=16)
def _load_private_key(pem: str):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    return load_pem_private_key(pem.encode("ascii"), password=None)


@lru_cache(maxsize=16)
def _load_public_key_file(path: str):
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    return load_pem_public_key(Path(path).read_bytes())


def _signing_material(settings: Settings) -> tuple[object, str, dict]:
    """(key, algorithm, extra headers) used to sign new tokens."""
    algorithm = settings.jwt_algorithm.strip().upper()

    if algorithm in ASYMMETRIC_ALGORITHMS:
        if settings.jwt_signing_key_pem is None or not (settings.jwt_signing_key_id or "").strip():
            raise RuntimeError(
                "JWT_SIGNING_KEY_PEM and JWT_SIGNING_KEY_ID are required for asymmetric JWT signing."
            )
        key = _load_private_key(settings.jwt_signing_key_pem.get_secret_value().strip())
        return key, algorithm, {"kid": settings.jwt_signing_key_id.strip()}

    if algorithm != "HS256":
        raise RuntimeError("JWT_ALGORITHM must be HS256, RS256 or ES256.")

    return _get_jwt_secret(settings), "HS256", {}


def _verification_key(settings: Settings, token: str) -> tuple[object, str]:
    algorithm = settings.jwt_algorithm.strip().upper()

    if algorithm not in ASYMMETRIC_ALGORITHMS:
        return _get_jwt_secret(settings), "HS256"

    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise TokenError("Invalid access token.") from exc

    kid = header.get("kid")
    if header.get("alg") != algorithm or not isinstance(kid, str):
        raise TokenError("Invalid access token.")

    current_kid = (settings.jwt_signing_key_id or "").strip()
    if kid == current_kid and settings.jwt_signing_key_pem is not None:
        return _load_private_key(settings.jwt_signing_key_pem.get_secret_value().strip()).public_key(), algorithm

    previous = Settings.pairs(settings.jwt_previous_public_keys)
    if kid in previous:
        return _load_public_key_file(previous[kid]), algorithm

    raise TokenError("Invalid access token.")


def _encode(payload: dict, settings: Settings) -> str:
    key, algorithm, headers = _signing_material(settings)
    payload = {**payload, "iss": settings.jwt_issuer}
    return jwt.encode(payload, key, algorithm=algorithm, headers=headers or None)


def _decode(token: str, settings: Settings, required: list[str]) -> dict:
    key, algorithm = _verification_key(settings, token)
    options = {"require": required}
    payload = jwt.decode(token, key, algorithms=[algorithm], options=options)
    # Tokens issued before P0.1 carry no "iss"; any issuer that IS present must match.
    if "iss" in payload and payload["iss"] != settings.jwt_issuer:
        raise TokenError("Invalid access token.")
    return payload


def create_access_token(
    *,
    user_id: UUID,
    membership_id: UUID,
    provider_id: UUID,
    settings: Settings | None = None,
    session_id: UUID | None = None,
    mfa: bool = False,
) -> str:

    settings = (
        settings
        or get_settings()
    )

    if settings.jwt_access_token_minutes <= 0:
        raise RuntimeError(
            "JWT_ACCESS_TOKEN_MINUTES "
            "must be greater than zero."
        )

    now = datetime.now(
        timezone.utc
    )

    expires_at = (
        now
        + timedelta(
            minutes=(
                settings
                .jwt_access_token_minutes
            )
        )
    )

    payload = {
        "sub": str(user_id),
        "membership_id":
            str(membership_id),
        "provider_id":
            str(provider_id),
        "token_type": "access",
        "jti": str(uuid4()),
        "iat": now,
        "exp": expires_at,
    }

    if session_id is not None:
        payload["sid"] = str(session_id)
    if mfa:
        payload["amr"] = ["pwd", "otp"]

    return _encode(payload, settings)


def decode_access_token(
    token: str,
    *,
    settings: Settings | None = None,
) -> AccessTokenClaims:

    settings = (
        settings
        or get_settings()
    )

    try:

        payload = _decode(
            token,
            settings,
            [
                "sub",
                "membership_id",
                "provider_id",
                "token_type",
                "jti",
                "iat",
                "exp",
            ],
        )

        if (
            payload.get("token_type")
            != "access"
        ):
            raise TokenError(
                "Invalid token type."
            )

        return AccessTokenClaims(
            user_id=UUID(
                payload["sub"]
            ),
            membership_id=UUID(
                payload[
                    "membership_id"
                ]
            ),
            provider_id=UUID(
                payload[
                    "provider_id"
                ]
            ),
            jti=UUID(
                payload["jti"]
            ),
            session_id=UUID(payload["sid"]) if payload.get("sid") else None,
            mfa="otp" in (payload.get("amr") or []),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )

    except TokenError:
        raise

    except ExpiredSignatureError as exc:

        raise TokenError(
            "Access token expired."
        ) from exc

    except (
        InvalidTokenError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        raise TokenError(
            "Invalid access token."
        ) from exc


def create_patient_access_token(
    *,
    patient_account_id: UUID,
    patient_id: UUID,
    session_id: UUID,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    settings = settings or get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.jwt_access_token_minutes)
    payload = {
        "sub": str(patient_account_id),
        "patient_id": str(patient_id),
        "sid": str(session_id),
        "token_type": "patient_access",
        "jti": str(uuid4()),
        "iat": now,
        "exp": expires_at,
    }
    return _encode(payload, settings), expires_at


def decode_patient_access_token(token: str, *, settings: Settings | None = None) -> PatientTokenClaims:
    settings = settings or get_settings()
    try:
        payload = _decode(token, settings, ["sub", "patient_id", "sid", "token_type", "jti", "iat", "exp"])
        if payload.get("token_type") != "patient_access":
            raise TokenError("Invalid token type.")
        return PatientTokenClaims(
            patient_account_id=UUID(payload["sub"]),
            patient_id=UUID(payload["patient_id"]),
            session_id=UUID(payload["sid"]),
            jti=UUID(payload["jti"]),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )
    except TokenError:
        raise
    except ExpiredSignatureError as exc:
        raise TokenError("Access token expired.") from exc
    except (InvalidTokenError, ValueError, KeyError, TypeError) as exc:
        raise TokenError("Invalid access token.") from exc


def create_mfa_pending_token(
    *, user_id: UUID, membership_id: UUID, provider_id: UUID, settings: Settings | None = None
) -> str:
    settings = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "membership_id": str(membership_id),
        "provider_id": str(provider_id),
        "token_type": "mfa_pending",
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    return _encode(payload, settings)


def decode_mfa_pending_token(token: str, *, settings: Settings | None = None) -> MfaPendingClaims:
    settings = settings or get_settings()
    try:
        payload = _decode(token, settings, ["sub", "membership_id", "provider_id", "token_type", "jti", "exp"])
        if payload.get("token_type") != "mfa_pending":
            raise TokenError("Invalid token type.")
        return MfaPendingClaims(
            user_id=UUID(payload["sub"]),
            membership_id=UUID(payload["membership_id"]),
            provider_id=UUID(payload["provider_id"]),
            jti=UUID(payload["jti"]),
        )
    except TokenError:
        raise
    except (InvalidTokenError, ValueError, KeyError, TypeError) as exc:
        raise TokenError("Invalid MFA token.") from exc
