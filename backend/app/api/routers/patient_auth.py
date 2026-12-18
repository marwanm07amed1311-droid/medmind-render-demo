"""Patient portal authentication (P0.1, gap analysis 5.2 and 5.3).

POST /patient-auth/register                 always 202, never reveals whether a record matched
POST /patient-auth/verify                   phone code + registration password -> contact verified (identity per owner policy)
POST /patient-auth/login                    national ID + password -> access + refresh token
POST /patient-auth/refresh                  rotate the refresh token
POST /patient-auth/logout
POST /patient-auth/password-reset/request   always 202
POST /patient-auth/password-reset/confirm
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dependencies import DatabaseSession, get_patient_identity_protector
from app.core.config import get_settings
from app.integrations.notification_channels import ChannelGateway, get_channel_gateway
from app.schemas.identity_access import (
    AcceptedResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    PatientAccountStateOut,
    PatientLoginRequest,
    PatientRegisterRequest,
    PatientTokenResponse,
    PatientVerifyRequest,
)
from app.schemas.auth import RefreshRequest
from app.security.patient_auth import CurrentPatient
from app.security.tokens import create_patient_access_token
from app.services.patient_account_service import PatientAccountService
from app.services.session_service import SessionService

router = APIRouter(prefix="/patient-auth", tags=["patient portal auth"])

Gateway = Annotated[ChannelGateway, Depends(get_channel_gateway)]


def _service(session, gateway) -> PatientAccountService:
    return PatientAccountService(session, identity=get_patient_identity_protector(), gateway=gateway)


def _tokens(account, issued) -> PatientTokenResponse:
    settings = get_settings()
    token, expires_at = create_patient_access_token(
        patient_account_id=account.id, patient_id=account.patient_id, session_id=issued.session.id
    )
    now = datetime.now(timezone.utc)
    return PatientTokenResponse(
        access_token=token,
        expires_in=settings.jwt_access_token_minutes * 60,
        refresh_token=issued.refresh_token,
        refresh_expires_in=int((issued.refresh_expires_at - now).total_seconds()),
        identity_state=account.identity_state,
    )


@router.post("/register", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED)
def register(data: PatientRegisterRequest, session: DatabaseSession, gateway: Gateway) -> AcceptedResponse:
    message = _service(session, gateway).register(national_id=data.national_id, phone=data.phone, password=data.password)
    return AcceptedResponse(message=message)


@router.post("/verify", response_model=PatientAccountStateOut)
def verify(data: PatientVerifyRequest, session: DatabaseSession, gateway: Gateway) -> PatientAccountStateOut:
    account = _service(session, gateway).verify_registration(national_id=data.national_id, code=data.code, password=data.password)
    return PatientAccountStateOut(patient_account_id=account.id, identity_state=account.identity_state)


@router.post("/login", response_model=PatientTokenResponse)
def login(data: PatientLoginRequest, session: DatabaseSession, gateway: Gateway) -> PatientTokenResponse:
    account, issued = _service(session, gateway).login(national_id=data.national_id, password=data.password)
    return _tokens(account, issued)


@router.post("/refresh", response_model=PatientTokenResponse)
def refresh(data: RefreshRequest, session: DatabaseSession) -> PatientTokenResponse:
    from app.models.identity import PatientAccount

    service = SessionService(session)
    issued = service.rotate(data.refresh_token, subject_type="patient")
    account = session.get(PatientAccount, issued.session.patient_account_id)
    if account is None or not account.is_active or account.identity_state == "suspended":
        service.revoke_session(issued.session, reason="account_inactive")
        session.commit()
        from app.services.session_service import _invalid

        raise _invalid()
    session.commit()
    return _tokens(account, issued)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(patient: CurrentPatient, session: DatabaseSession) -> None:
    SessionService(session).logout(session_id=patient.session_id, jti=patient.jti, expires_at=patient.expires_at)
    session.commit()


@router.post("/password-reset/request", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED)
def password_reset_request(data: PasswordResetRequest, session: DatabaseSession, gateway: Gateway) -> AcceptedResponse:
    return AcceptedResponse(message=_service(session, gateway).request_password_reset(national_id=data.national_id))


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def password_reset_confirm(data: PasswordResetConfirm, session: DatabaseSession, gateway: Gateway) -> None:
    _service(session, gateway).confirm_password_reset(national_id=data.national_id, code=data.code, new_password=data.new_password)
