"""Patient portal authentication dependency (bearer token of type "patient_access")."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import DatabaseSession
from app.models.identity import PatientAccount
from app.security.authorization import Actor
from app.security.tokens import TokenError, decode_patient_access_token
from app.services.session_service import SessionService

patient_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class PatientContext:
    patient_account_id: UUID
    patient_id: UUID
    session_id: UUID
    jti: UUID
    expires_at: datetime
    identity_state: str

    @property
    def actor(self) -> Actor:
        return Actor.patient(patient_account_id=self.patient_account_id, patient_id=self.patient_id)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "PATIENT_AUTH_REQUIRED", "message": "A valid patient access token is required."},
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_patient(
    session: DatabaseSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(patient_bearer_scheme)],
) -> PatientContext:
    if credentials is None:
        raise _unauthorized()
    try:
        claims = decode_patient_access_token(credentials.credentials)
    except TokenError as exc:
        raise _unauthorized() from exc
    if not SessionService(session).access_token_active(jti=claims.jti, session_id=claims.session_id):
        raise _unauthorized()
    account = session.get(PatientAccount, claims.patient_account_id)
    # An account whose phone code was never confirmed has no portal session (audit D-01).
    if (
        account is None
        or not account.is_active
        or account.patient_id != claims.patient_id
        or account.identity_state in ("suspended", "unverified")
    ):
        raise _unauthorized()
    return PatientContext(
        patient_account_id=account.id,
        patient_id=account.patient_id,
        session_id=claims.session_id,
        jti=claims.jti,
        expires_at=claims.expires_at,
        identity_state=account.identity_state,
    )


CurrentPatient = Annotated[PatientContext, Depends(get_current_patient)]
