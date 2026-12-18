"""TOTP multi-factor authentication for staff (gap analysis 5.2: provider_admin, doctor, lab_staff, Super Admin).

Secrets are encrypted at rest with MFA_ENCRYPTION_KEY (Fernet). A code can be used
once: the matched time step is stored and older or equal steps are refused.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models._common import utcnow
from app.models.identity import UserMfaFactor
from app.security import totp


def _error(code: str, message: str, http: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


class MfaService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.db = session
        self.settings = settings or get_settings()

    def _fernet(self) -> Fernet:
        key = self.settings.mfa_encryption_key
        if key is None:
            raise _error("MFA_NOT_CONFIGURED", "MFA is not configured on this server.", status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            return Fernet(key.get_secret_value().strip().encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise _error("MFA_NOT_CONFIGURED", "MFA is not configured on this server.", status.HTTP_503_SERVICE_UNAVAILABLE) from exc

    def active_factor(self, user_id: UUID) -> UserMfaFactor | None:
        return self.db.scalar(
            select(UserMfaFactor).where(
                UserMfaFactor.user_id == user_id, UserMfaFactor.is_active == True, UserMfaFactor.factor_type == "totp"  # noqa: E712
            )
        )

    def has_confirmed_factor(self, user_id: UUID) -> bool:
        factor = self.active_factor(user_id)
        return factor is not None and factor.confirmed_at is not None

    def enroll(self, *, user_id: UUID, account_label: str) -> tuple[str, str]:
        """Start (or restart, while unconfirmed) a TOTP enrollment. Returns (secret, otpauth URI) once."""
        factor = self.active_factor(user_id)
        if factor is not None and factor.confirmed_at is not None:
            raise _error("MFA_ALREADY_ENROLLED", "A confirmed authenticator is already registered.", status.HTTP_409_CONFLICT)
        secret = totp.new_secret()
        encrypted = self._fernet().encrypt(secret.encode("ascii"))
        if factor is None:
            self.db.add(UserMfaFactor(id=uuid4(), user_id=user_id, factor_type="totp", secret_encrypted=encrypted, is_active=True))
        else:
            factor.secret_encrypted = encrypted
            factor.last_used_step = None
        self.db.flush()
        return secret, totp.provisioning_uri(secret, account=account_label)

    def _secret(self, factor: UserMfaFactor) -> str:
        try:
            return self._fernet().decrypt(factor.secret_encrypted).decode("ascii")
        except InvalidToken as exc:
            raise _error("MFA_NOT_CONFIGURED", "The stored factor cannot be read.", status.HTTP_503_SERVICE_UNAVAILABLE) from exc

    def confirm(self, *, user_id: UUID, code: str) -> None:
        factor = self.active_factor(user_id)
        if factor is None or factor.confirmed_at is not None:
            raise _error("MFA_NOT_PENDING", "There is no pending authenticator enrollment.", status.HTTP_409_CONFLICT)
        step = totp.verify(self._secret(factor), code, last_used_step=factor.last_used_step)
        if step is None:
            raise _error("MFA_CODE_INVALID", "The verification code is not valid.", status.HTTP_401_UNAUTHORIZED)
        factor.confirmed_at = utcnow()
        factor.last_used_step = step

    def verify(self, *, user_id: UUID, code: str) -> bool:
        factor = self.active_factor(user_id)
        if factor is None or factor.confirmed_at is None:
            return False
        step = totp.verify(self._secret(factor), code, last_used_step=factor.last_used_step)
        if step is None:
            return False
        factor.last_used_step = step
        return True
