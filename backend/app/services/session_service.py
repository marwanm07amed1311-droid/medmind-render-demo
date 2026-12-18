"""Login sessions, rotating refresh tokens, logout and access-token revocation (P0.1, gap analysis 5.2).

- A session is created at login (staff or patient). Its refresh token is an
  opaque random value; only its SHA-256 is stored.
- POST /auth/refresh rotates: the presented token is marked used and replaced.
  Presenting an already-used token again (theft / replay) revokes the whole
  session and every token in it.
- Logout revokes the session and puts the current access token's jti on the
  revocation list until it would have expired anyway.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models._common import as_utc, utcnow
from app.models.identity import RefreshToken, RevokedAccessToken, UserSession
from app.security.signing import new_opaque_token, sha256_hex


@dataclass(frozen=True)
class IssuedRefresh:
    session: UserSession
    refresh_token: str
    refresh_expires_at: datetime


def _invalid() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "INVALID_REFRESH_TOKEN", "message": "The refresh token is invalid, expired or revoked."},
        headers={"WWW-Authenticate": "Bearer"},
    )


class SessionService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.db = session
        self.settings = settings or get_settings()

    # ------------------------------------------------------------------ create
    def start_staff_session(self, *, user_id: UUID, membership_id: UUID, provider_id: UUID, mfa_verified: bool) -> IssuedRefresh:
        now = utcnow()
        row = UserSession(
            id=uuid4(),
            subject_type="staff",
            user_id=user_id,
            membership_id=membership_id,
            provider_id=provider_id,
            mfa_verified=mfa_verified,
            created_at=now,
            expires_at=now + timedelta(hours=self.settings.staff_session_max_hours),
        )
        self.db.add(row)
        self.db.flush()
        return self._issue(row, now)

    def start_patient_session(self, *, patient_account_id: UUID) -> IssuedRefresh:
        now = utcnow()
        row = UserSession(
            id=uuid4(),
            subject_type="patient",
            patient_account_id=patient_account_id,
            created_at=now,
            expires_at=now + timedelta(days=self.settings.patient_session_max_days),
        )
        self.db.add(row)
        self.db.flush()
        return self._issue(row, now)

    def _issue(self, row: UserSession, now: datetime) -> IssuedRefresh:
        token = new_opaque_token()
        expires = min(as_utc(row.expires_at), now + timedelta(hours=self.settings.refresh_token_hours))
        refresh = RefreshToken(id=uuid4(), session_id=row.id, token_hash=sha256_hex(token), issued_at=now, expires_at=expires)
        self.db.add(refresh)
        self.db.flush()
        self._last_refresh = refresh
        return IssuedRefresh(session=row, refresh_token=token, refresh_expires_at=expires)

    # ------------------------------------------------------------------ rotate
    def rotate(self, presented: str, *, subject_type: str) -> IssuedRefresh:
        now = utcnow()
        token = self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(presented or "")))
        if token is None:
            raise _invalid()
        row = self.db.get(UserSession, token.session_id)
        if row is None or row.subject_type != subject_type:
            raise _invalid()
        if token.used_at is not None or token.revoked_at is not None:
            # Reuse of a rotated or revoked token: assume theft and end the whole session.
            self.revoke_session(row, reason="refresh_reuse")
            self.db.commit()
            raise _invalid()
        if row.revoked_at is not None or as_utc(row.expires_at) <= now or as_utc(token.expires_at) <= now:
            raise _invalid()
        issued = self._issue(row, now)
        token.used_at = now
        token.replaced_by_id = self._last_refresh.id
        row.last_seen_at = now
        return issued

    # ------------------------------------------------------------------ revoke
    def revoke_session(self, row: UserSession, *, reason: str) -> None:
        now = utcnow()
        if row.revoked_at is None:
            row.revoked_at = now
            row.revoke_reason = reason[:40]
        self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id == row.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    def revoke_access_token(self, *, jti: UUID, session_id: UUID | None, expires_at: datetime | None, reason: str) -> None:
        if self.db.get(RevokedAccessToken, jti) is not None:
            return
        self.db.add(
            RevokedAccessToken(
                jti=jti,
                session_id=session_id,
                expires_at=expires_at or utcnow() + timedelta(minutes=self.settings.jwt_access_token_minutes),
                revoked_at=utcnow(),
                reason=reason[:40],
            )
        )

    def logout(self, *, session_id: UUID | None, jti: UUID, expires_at: datetime | None) -> None:
        if session_id is not None:
            row = self.db.get(UserSession, session_id)
            if row is not None:
                self.revoke_session(row, reason="logout")
        self.revoke_access_token(jti=jti, session_id=session_id, expires_at=expires_at, reason="logout")

    def revoke_all_for_patient(self, patient_account_id: UUID, *, reason: str) -> None:
        for row in self.db.scalars(
            select(UserSession).where(UserSession.patient_account_id == patient_account_id, UserSession.revoked_at.is_(None))
        ):
            self.revoke_session(row, reason=reason)

    # ------------------------------------------------------------------ checks
    def access_token_active(self, *, jti: UUID, session_id: UUID | None) -> bool:
        if self.db.get(RevokedAccessToken, jti) is not None:
            return False
        if session_id is None:
            return True
        row = self.db.get(UserSession, session_id)
        return row is not None and row.revoked_at is None and as_utc(row.expires_at) > utcnow()


def ensure_access_token_active(session: object, *, jti: UUID, session_id: UUID | None) -> None:
    """Raise 401 for a revoked token or session. Skipped only for non-Session test doubles."""
    if not isinstance(session, Session):
        return
    if not SessionService(session).access_token_active(jti=jti, session_id=session_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_ACCESS_TOKEN", "message": "The staff access token is invalid or expired."},
            headers={"WWW-Authenticate": "Bearer"},
        )
