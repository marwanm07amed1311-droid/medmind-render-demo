"""Staff authentication.

POST /auth/login           password login (unchanged contract; new optional fields)
POST /auth/mfa/verify      second step when the account has a confirmed authenticator
POST /auth/refresh         rotate the refresh token (reuse revokes the session)
POST /auth/logout          revoke the session and the current access token
POST /auth/mfa/totp/enroll start a TOTP enrollment (shown once)
POST /auth/mfa/totp/confirm confirm it with a first code
GET  /auth/me
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.dependencies import (
    CurrentProvider,
    CurrentStaff,
    DatabaseSession,
    StaffAccessServiceDependency,
    staff_bearer_scheme,
)
from app.core.config import (
    get_settings,
)
from app.models.auth import ProviderMembership, UserAccount
from app.schemas.auth import (
    MfaCodeRequest,
    MfaEnrollResponse,
    MfaVerifyRequest,
    RefreshRequest,
    StaffCurrentResponse,
    StaffLoginRequest,
    StaffLoginResponse,
    TokenRefreshResponse,
)
from app.security.login_throttle import (
    LoginThrottle,
    get_login_throttle,
)
from app.security.platform_admin import platform_admin_emails
from app.security.tokens import (
    TokenError,
    create_access_token,
    create_mfa_pending_token,
    decode_access_token,
    decode_mfa_pending_token,
)
from app.services.audit_writer import write_audit
from app.services.mfa_service import MfaService
from app.services.session_service import SessionService


router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)


def _unauthorized(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": code, "message": message},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _real_session(service) -> Session | None:
    session = getattr(getattr(service, "repository", None), "session", None)
    return session if isinstance(session, Session) else None


def _mfa_required_for(session: Session, user_id, role: str) -> bool:
    settings = get_settings()
    if role in settings.mfa_required_role_set:
        return True
    user = session.get(UserAccount, user_id)
    return user is not None and user.email.strip().lower() in platform_admin_emails()


def _issue_login(session: Session | None, *, user, membership, provider_id, mfa_verified: bool) -> StaffLoginResponse:
    settings = get_settings()
    if session is None:
        # Only test doubles of the staff access service reach this: no session store.
        token = create_access_token(user_id=user.id, membership_id=membership.id, provider_id=provider_id, settings=settings)
        return StaffLoginResponse(
            access_token=token, token_type="bearer", expires_in=settings.jwt_access_token_minutes * 60,
            user_id=user.id, membership_id=membership.id, provider_id=provider_id, role=membership.role,
        )

    issued = SessionService(session, settings).start_staff_session(
        user_id=user.id, membership_id=membership.id, provider_id=provider_id, mfa_verified=mfa_verified
    )
    enrollment_required = (
        not mfa_verified
        and _mfa_required_for(session, user.id, membership.role)
        and not MfaService(session, settings).has_confirmed_factor(user.id)
    )
    write_audit(
        session, provider_id=provider_id, action="auth.login", resource_type="session",
        resource_id=issued.session.id, outcome="success", user_id=user.id, membership_id=membership.id,
        reason_code="mfa" if mfa_verified else "password",
    )
    session.commit()
    token = create_access_token(
        user_id=user.id, membership_id=membership.id, provider_id=provider_id, settings=settings,
        session_id=issued.session.id, mfa=mfa_verified,
    )
    now = datetime.now(timezone.utc)
    return StaffLoginResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.jwt_access_token_minutes * 60,
        user_id=user.id,
        membership_id=membership.id,
        provider_id=provider_id,
        role=membership.role,
        refresh_token=issued.refresh_token,
        refresh_expires_in=int((issued.refresh_expires_at - now).total_seconds()),
        session_id=issued.session.id,
        mfa_verified=mfa_verified,
        mfa_enrollment_required=enrollment_required,
    )


@router.post(
    "/login",
    response_model=StaffLoginResponse,
    status_code=status.HTTP_200_OK,
)
def login_staff(
    data: StaffLoginRequest,
    provider: CurrentProvider,
    service: StaffAccessServiceDependency,
    throttle: Annotated[
        LoginThrottle,
        Depends(get_login_throttle),
    ],
) -> StaffLoginResponse:

    retry_after = throttle.retry_after(
        data.email
    )

    if retry_after is not None:

        raise HTTPException(
            status_code=(
                status.HTTP_429_TOO_MANY_REQUESTS
            ),
            detail={
                "code":
                    "LOGIN_TEMPORARILY_LOCKED",

                "message": (
                    "Too many failed login attempts. "
                    "Try again later."
                ),
            },
            headers={
                "Retry-After":
                    str(retry_after),
            },
        )

    try:

        user, membership = (
            service.authenticate_staff(
                provider_id=provider.id,
                email=data.email,
                password=data.password,
            )
        )

    except HTTPException as exc:

        # Only wrong email/password counts; a correct password without
        # access to this provider (403) is not a guessing failure.
        if (
            isinstance(exc.detail, dict)
            and exc.detail.get("code")
            == "INVALID_CREDENTIALS"
        ):
            throttle.register_failure(
                data.email
            )

        raise

    throttle.reset(
        data.email
    )

    session = _real_session(service)

    if session is not None and MfaService(session).has_confirmed_factor(user.id):
        # Second step required: no access token yet.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "MFA_REQUIRED",
                "message": "Enter the code from your authenticator app.",
                "mfa_token": create_mfa_pending_token(
                    user_id=user.id, membership_id=membership.id, provider_id=provider.id
                ),
                "methods": ["totp"],
            },
        )

    return _issue_login(session, user=user, membership=membership, provider_id=provider.id, mfa_verified=False)


@router.post("/mfa/verify", response_model=StaffLoginResponse)
def verify_mfa(
    data: MfaVerifyRequest,
    provider: CurrentProvider,
    session: DatabaseSession,
    throttle: Annotated[LoginThrottle, Depends(get_login_throttle)],
) -> StaffLoginResponse:
    try:
        claims = decode_mfa_pending_token(data.mfa_token)
    except TokenError as exc:
        raise _unauthorized("INVALID_MFA_TOKEN", "The MFA step has expired. Sign in again.") from exc
    if claims.provider_id != provider.id:
        raise _unauthorized("INVALID_MFA_TOKEN", "The MFA step has expired. Sign in again.")

    throttle_key = f"mfa:{claims.user_id}"
    retry_after = throttle.retry_after(throttle_key)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "LOGIN_TEMPORARILY_LOCKED", "message": "Too many failed attempts. Try again later."},
            headers={"Retry-After": str(retry_after)},
        )

    user = session.get(UserAccount, claims.user_id)
    membership = session.get(ProviderMembership, claims.membership_id)
    if (
        user is None or not user.is_active or membership is None or not membership.is_active
        or membership.user_id != user.id or membership.provider_id != provider.id
    ):
        raise _unauthorized("INVALID_MFA_TOKEN", "The MFA step has expired. Sign in again.")

    if not MfaService(session).verify(user_id=user.id, code=data.code):
        throttle.register_failure(throttle_key)
        session.rollback()
        raise _unauthorized("MFA_CODE_INVALID", "The verification code is not valid.")

    throttle.reset(throttle_key)
    return _issue_login(session, user=user, membership=membership, provider_id=provider.id, mfa_verified=True)


@router.post("/refresh", response_model=TokenRefreshResponse)
def refresh_staff_tokens(data: RefreshRequest, session: DatabaseSession) -> TokenRefreshResponse:
    settings = get_settings()
    service = SessionService(session, settings)
    issued = service.rotate(data.refresh_token, subject_type="staff")
    row = issued.session
    membership = session.get(ProviderMembership, row.membership_id)
    user = session.get(UserAccount, row.user_id)
    if membership is None or not membership.is_active or user is None or not user.is_active:
        service.revoke_session(row, reason="account_inactive")
        session.commit()
        raise _unauthorized("INVALID_REFRESH_TOKEN", "The refresh token is invalid, expired or revoked.")
    session.commit()
    token = create_access_token(
        user_id=row.user_id, membership_id=row.membership_id, provider_id=row.provider_id,
        settings=settings, session_id=row.id, mfa=bool(row.mfa_verified),
    )
    now = datetime.now(timezone.utc)
    return TokenRefreshResponse(
        access_token=token,
        expires_in=settings.jwt_access_token_minutes * 60,
        refresh_token=issued.refresh_token,
        refresh_expires_in=int((issued.refresh_expires_at - now).total_seconds()),
    )


def _bearer_claims(credentials: HTTPAuthorizationCredentials | None):
    if credentials is None:
        raise _unauthorized("STAFF_AUTH_REQUIRED", "A valid staff access token is required.")
    try:
        return decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise _unauthorized("INVALID_ACCESS_TOKEN", "The staff access token is invalid or expired.") from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_staff(
    session: DatabaseSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(staff_bearer_scheme)],
) -> None:
    claims = _bearer_claims(credentials)
    SessionService(session).logout(session_id=claims.session_id, jti=claims.jti, expires_at=claims.expires_at)
    write_audit(
        session, provider_id=claims.provider_id, action="auth.logout", resource_type="session",
        resource_id=claims.session_id, outcome="success", user_id=claims.user_id, membership_id=claims.membership_id,
    )
    session.commit()


def _mfa_enrollment_staff(
    request: Request,
    session: DatabaseSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(staff_bearer_scheme)],
):
    """A valid, unrevoked staff token with an active account; MFA itself is NOT required here."""
    from app.services.session_service import ensure_access_token_active

    claims = _bearer_claims(credentials)
    ensure_access_token_active(session, jti=claims.jti, session_id=claims.session_id)
    user = session.get(UserAccount, claims.user_id)
    membership = session.get(ProviderMembership, claims.membership_id)
    if user is None or not user.is_active or membership is None or not membership.is_active:
        raise _unauthorized("STAFF_AUTH_REQUIRED", "A valid staff access token is required.")
    return claims, user


@router.post("/mfa/totp/enroll", response_model=MfaEnrollResponse)
def enroll_totp(
    session: DatabaseSession,
    subject: Annotated[tuple, Depends(_mfa_enrollment_staff)],
) -> MfaEnrollResponse:
    claims, user = subject
    secret, uri = MfaService(session).enroll(user_id=user.id, account_label=user.email)
    write_audit(
        session, provider_id=claims.provider_id, action="auth.mfa.enroll", resource_type="mfa_factor",
        outcome="success", user_id=claims.user_id, membership_id=claims.membership_id,
    )
    session.commit()
    return MfaEnrollResponse(secret=secret, otpauth_uri=uri)


@router.post("/mfa/totp/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_totp(
    data: MfaCodeRequest,
    session: DatabaseSession,
    subject: Annotated[tuple, Depends(_mfa_enrollment_staff)],
) -> None:
    claims, user = subject
    MfaService(session).confirm(user_id=user.id, code=data.code)
    write_audit(
        session, provider_id=claims.provider_id, action="auth.mfa.confirm", resource_type="mfa_factor",
        outcome="success", user_id=claims.user_id, membership_id=claims.membership_id,
    )
    session.commit()


@router.get(
    "/me",
    response_model=StaffCurrentResponse,
)
def get_current_staff_profile(
    staff: CurrentStaff,
) -> StaffCurrentResponse:

    return StaffCurrentResponse(
        user_id=staff.user_id,
        membership_id=staff.membership_id,
        provider_id=staff.provider_id,
        role=staff.role,
        doctor_id=staff.doctor_id,
    )
