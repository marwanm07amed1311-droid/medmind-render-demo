"""Patient portal identity (P0.1, gap analysis 5.2 "Patient registration, login, verification, password reset").

Rules:
- An account can only be opened for a patient the network already knows (an
  existing patients row). Self-registration of unknown people is an open owner
  decision and is not implemented.
- The login identifier is the national ID (stored only as the existing keyed
  hash); passwords use the project's bcrypt hashing.
- Codes are sent to the phone number ON THE PATIENT RECORD, never to a number
  the caller supplies, and are stored only as keyed hashes.
- Registration and password-reset requests always answer the same way, so they
  cannot be used to discover who is a patient.
- identity_verified is reached by an in-person check recorded by staff, or by
  the phone code when the owner enables PATIENT_IDENTITY_OTP_COUNTS_AS_VERIFIED.
- An account that has not verified the phone code cannot sign in (audit D-01).
- Registering again for an account that is still unverified replaces its password
  and sends a new code, so nobody can squat a patient's account; the code is
  only accepted together with the password chosen with it (audit D-02).
- A failed code delivery after a match answers like a non-match (audit D-03).
"""

from __future__ import annotations

import hmac
import logging
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.patient_identity import PatientIdentityProtector, normalize_phone_digits
from app.integrations.notification_channels import ChannelGateway, ChannelUnavailable, DeliveryFailed
from app.models._common import as_utc, utcnow
from app.models.identity import IdentityVerificationToken, PatientAccount, PatientContact
from app.models.patient import Patient
from app.security.field_protection import get_field_protector, mask_contact, normalize_contact
from app.security.passwords import burn_password_check, hash_password, verify_password
from app.services.audit_writer import write_audit
from app.services.session_service import SessionService

logger = logging.getLogger("medmind.patient_auth")

GENERIC_ACCEPTED = "If the details match a MedMind patient record, a code was sent to the phone number on that record."


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def _invalid_login() -> HTTPException:
    return _error(status.HTTP_401_UNAUTHORIZED, "INVALID_CREDENTIALS", "The national ID or password is incorrect.")


class PatientAccountService:
    def __init__(
        self,
        session: Session,
        *,
        identity: PatientIdentityProtector,
        gateway: ChannelGateway,
        settings: Settings | None = None,
    ) -> None:
        self.db = session
        self.identity = identity
        self.gateway = gateway
        self.settings = settings or get_settings()

    # ------------------------------------------------------------------ helpers
    def _code_hash(self, code: str) -> str:
        return get_field_protector(self.settings).blind_index("otp", code)

    def _phone_channel(self) -> str:
        for channel in ("sms", "whatsapp"):
            if self.gateway.available(channel):
                return channel
        raise _error(status.HTTP_503_SERVICE_UNAVAILABLE, "VERIFICATION_DELIVERY_UNAVAILABLE", "Verification messages cannot be sent right now.")

    def _send_code(
        self, *, account: PatientAccount, purpose: str, channel: str, destination: str, contact_id: UUID | None = None,
        quiet: bool = False,
    ) -> bool:
        """Create and send a code. quiet=True: a delivery failure rolls back and returns False instead of
        answering 503, so the response cannot reveal that the national ID and phone matched (D-03)."""
        code = f"{secrets.randbelow(10**6):06d}"
        token = IdentityVerificationToken(
            id=uuid4(),
            purpose=purpose,
            patient_account_id=account.id,
            contact_id=contact_id,
            code_hash=self._code_hash(code),
            attempts=0,
            max_attempts=5,
            expires_at=utcnow() + timedelta(minutes=self.settings.verification_code_minutes),
        )
        self.db.add(token)
        self.db.flush()
        text = f"MedMind code: {code}. It expires in {self.settings.verification_code_minutes} minutes. Do not share it."
        try:
            self.gateway.send(channel=channel, destination=destination, text=text, idempotency_key=str(token.id))
        except (ChannelUnavailable, DeliveryFailed) as exc:
            self.db.rollback()
            if quiet:
                logger.warning("verification_code_delivery_failed purpose=%s channel=%s", purpose, channel)
                return False
            raise _error(status.HTTP_503_SERVICE_UNAVAILABLE, "VERIFICATION_DELIVERY_UNAVAILABLE", "Verification messages cannot be sent right now.") from exc
        return True

    def _expire_open_codes(self, account: PatientAccount, purpose: str) -> None:
        now = utcnow()
        for token in self.db.scalars(
            select(IdentityVerificationToken).where(
                IdentityVerificationToken.patient_account_id == account.id,
                IdentityVerificationToken.purpose == purpose,
                IdentityVerificationToken.consumed_at.is_(None),
            )
        ):
            if as_utc(token.expires_at) > now:
                token.expires_at = now

    def _recently_sent(self, account: PatientAccount, purpose: str) -> bool:
        cooldown = self.settings.verification_resend_cooldown_seconds
        if cooldown <= 0:
            return False
        latest = self.db.scalar(
            select(IdentityVerificationToken.created_at)
            .where(IdentityVerificationToken.patient_account_id == account.id, IdentityVerificationToken.purpose == purpose)
            .order_by(IdentityVerificationToken.created_at.desc())
        )
        return latest is not None and (utcnow() - as_utc(latest)).total_seconds() < cooldown

    def _consume_code(self, *, account: PatientAccount, purpose: str, code: str) -> IdentityVerificationToken:
        token = self.db.scalar(
            select(IdentityVerificationToken)
            .where(
                IdentityVerificationToken.patient_account_id == account.id,
                IdentityVerificationToken.purpose == purpose,
                IdentityVerificationToken.consumed_at.is_(None),
            )
            .order_by(IdentityVerificationToken.created_at.desc())
        )
        invalid = _error(status.HTTP_400_BAD_REQUEST, "CODE_INVALID", "The code is invalid or has expired.")
        if token is None or as_utc(token.expires_at) <= utcnow() or token.attempts >= token.max_attempts:
            raise invalid
        if not hmac.compare_digest(token.code_hash, self._code_hash((code or "").strip())):
            token.attempts += 1
            self.db.commit()
            raise invalid
        token.consumed_at = utcnow()
        return token

    def _patient_by_national_id(self, national_id: str) -> Patient | None:
        try:
            nid_hash = self.identity.hash_national_id(national_id)
        except ValueError:
            return None
        return self.db.scalar(select(Patient).where(Patient.national_id_hash == nid_hash, Patient.is_active == True))  # noqa: E712

    def _account_for(self, national_id: str) -> PatientAccount | None:
        try:
            nid_hash = self.identity.hash_national_id(national_id)
        except ValueError:
            return None
        return self.db.scalar(select(PatientAccount).where(PatientAccount.login_identifier_hash == nid_hash))

    def _upsert_phone_contact(self, patient: Patient, *, verified: bool) -> PatientContact | None:
        try:
            normalized = normalize_contact("phone", patient.phone)
        except ValueError:
            return None
        protector = get_field_protector(self.settings)
        value_hash = protector.blind_index("phone", normalized)
        contact = self.db.scalar(
            select(PatientContact).where(
                PatientContact.patient_id == patient.id,
                PatientContact.contact_type == "phone",
                PatientContact.value_hash == value_hash,
            )
        )
        if contact is None:
            contact = PatientContact(
                id=uuid4(), patient_id=patient.id, contact_type="phone", value_hash=value_hash,
                value_encrypted=protector.encrypt(normalized), value_masked=mask_contact("phone", normalized),
                is_verified=False, is_preferred=True, is_active=True,
            )
            self.db.add(contact)
        if verified and not contact.is_verified:
            contact.is_verified = True
            contact.verified_at = utcnow()
        self.db.flush()
        return contact

    # ------------------------------------------------------------------ registration
    def register(self, *, national_id: str, phone: str, password: str) -> str:
        channel = self._phone_channel()  # checked first: the answer must not depend on a match
        patient = self._patient_by_national_id(national_id)
        supplied = normalize_phone_digits(phone)
        if patient is None or supplied is None or normalize_phone_digits(patient.phone) != supplied:
            burn_password_check(password)
            return GENERIC_ACCEPTED
        existing = self.db.scalar(select(PatientAccount).where(PatientAccount.patient_id == patient.id))
        if existing is not None:
            if existing.is_active and existing.identity_state == "unverified":
                return self._restart_registration(existing, patient, password=password, channel=channel)
            burn_password_check(password)
            return GENERIC_ACCEPTED  # verified accounts recover through the password reset
        account = PatientAccount(
            id=uuid4(),
            patient_id=patient.id,
            login_identifier_hash=patient.national_id_hash,
            password_hash=hash_password(password),
            identity_state="unverified",
            is_active=True,
        )
        self.db.add(account)
        self.db.flush()
        if not self._send_code(account=account, purpose="contact_verification", channel=channel, destination=patient.phone, quiet=True):
            return GENERIC_ACCEPTED
        write_audit(
            self.db, provider_id=self._audit_provider(patient.id), action="patient_account.register",
            resource_type="patient_account", resource_id=account.id, outcome="success",
            actor_type="patient", patient_account_id=account.id, patient_id=patient.id,
        )
        self.db.commit()
        return GENERIC_ACCEPTED

    def _restart_registration(self, account: PatientAccount, patient: Patient, *, password: str, channel: str) -> str:
        """Same national ID + phone on record as before, account still unverified: the newest
        registration wins. Its password replaces the old one and only its code can verify (D-02)."""
        if self._recently_sent(account, "contact_verification"):
            burn_password_check(password)
            return GENERIC_ACCEPTED
        account.password_hash = hash_password(password)
        account.failed_login_count = 0
        account.locked_until = None
        self._expire_open_codes(account, "contact_verification")
        if not self._send_code(account=account, purpose="contact_verification", channel=channel, destination=patient.phone, quiet=True):
            return GENERIC_ACCEPTED
        write_audit(
            self.db, provider_id=self._audit_provider(patient.id), action="patient_account.register_restarted",
            resource_type="patient_account", resource_id=account.id, outcome="success",
            actor_type="patient", patient_account_id=account.id, patient_id=patient.id,
        )
        self.db.commit()
        return GENERIC_ACCEPTED

    def verify_registration(self, *, national_id: str, code: str, password: str) -> PatientAccount:
        account = self._account_for(national_id)
        invalid = _error(status.HTTP_400_BAD_REQUEST, "CODE_INVALID", "The code is invalid or has expired.")
        if account is None or not account.is_active:
            burn_password_check(password)
            raise invalid
        if account.identity_state == "unverified" and not verify_password(password, account.password_hash):
            # The code only verifies the registration whose password it was sent with (D-02).
            token = self.db.scalar(
                select(IdentityVerificationToken)
                .where(
                    IdentityVerificationToken.patient_account_id == account.id,
                    IdentityVerificationToken.purpose == "contact_verification",
                    IdentityVerificationToken.consumed_at.is_(None),
                )
                .order_by(IdentityVerificationToken.created_at.desc())
            )
            if token is not None:
                token.attempts += 1
                self.db.commit()
            raise invalid
        self._consume_code(account=account, purpose="contact_verification", code=code)
        patient = self.db.get(Patient, account.patient_id)
        self._upsert_phone_contact(patient, verified=True)
        if account.identity_state == "unverified":
            account.identity_state = "contact_verified"
        if self.settings.patient_identity_otp_counts_as_verified and account.identity_state != "suspended":
            account.identity_state = "identity_verified"
            account.identity_verified_at = utcnow()
            account.identity_verification_method = "national_id_and_phone_on_record_otp"
        write_audit(
            self.db, provider_id=self._audit_provider(patient.id), action="patient_account.contact_verified",
            resource_type="patient_account", resource_id=account.id, outcome="success",
            actor_type="patient", patient_account_id=account.id, patient_id=patient.id,
        )
        self.db.commit()
        return account

    def verify_identity_in_person(self, *, patient_id: UUID, staff_user_id: UUID, staff_membership_id: UUID, provider_id: UUID) -> PatientAccount:
        account = self.db.scalar(select(PatientAccount).where(PatientAccount.patient_id == patient_id))
        if account is None or not account.is_active:
            raise _error(status.HTTP_404_NOT_FOUND, "PORTAL_ACCOUNT_NOT_FOUND", "This patient has no portal account.")
        if account.identity_state == "unverified":
            raise _error(status.HTTP_409_CONFLICT, "CONTACT_NOT_VERIFIED", "The patient must verify the phone code first.")
        account.identity_state = "identity_verified"
        account.identity_verified_at = utcnow()
        account.identity_verification_method = "in_person_document_check"
        write_audit(
            self.db, provider_id=provider_id, action="patient_account.identity_verified", resource_type="patient_account",
            resource_id=account.id, outcome="success", user_id=staff_user_id, membership_id=staff_membership_id,
            patient_id=patient_id, reason_code="in_person_document_check",
        )
        self.db.commit()
        return account

    # ------------------------------------------------------------------ login
    def login(self, *, national_id: str, password: str):
        account = self._account_for(national_id)
        now = utcnow()
        if account is None or not account.is_active:
            burn_password_check(password)
            raise _invalid_login()
        if account.locked_until is not None and as_utc(account.locked_until) > now:
            raise _error(status.HTTP_429_TOO_MANY_REQUESTS, "LOGIN_TEMPORARILY_LOCKED", "Too many failed login attempts. Try again later.")
        if not verify_password(password, account.password_hash):
            account.failed_login_count += 1
            if account.failed_login_count >= self.settings.patient_login_max_failures:
                account.locked_until = now + timedelta(minutes=self.settings.patient_login_lock_minutes)
                account.failed_login_count = 0
            self.db.commit()
            raise _invalid_login()
        if account.identity_state == "suspended":
            raise _invalid_login()
        if account.identity_state == "unverified":
            # Only reached with the right password: the phone code was never confirmed (D-01).
            raise _error(status.HTTP_403_FORBIDDEN, "CONTACT_NOT_VERIFIED", "Confirm the code sent to your phone before signing in.")
        account.failed_login_count = 0
        account.locked_until = None
        account.last_login_at = now
        issued = SessionService(self.db, self.settings).start_patient_session(patient_account_id=account.id)
        write_audit(
            self.db, provider_id=self._audit_provider(account.patient_id), action="patient_account.login",
            resource_type="session", resource_id=issued.session.id, outcome="success",
            actor_type="patient", patient_account_id=account.id, patient_id=account.patient_id,
        )
        self.db.commit()
        return account, issued

    # ------------------------------------------------------------------ password reset
    def request_password_reset(self, *, national_id: str) -> str:
        channel = self._phone_channel()
        account = self._account_for(national_id)
        if account is None or not account.is_active or account.identity_state == "unverified":
            return GENERIC_ACCEPTED
        if self._recently_sent(account, "password_reset"):
            return GENERIC_ACCEPTED
        patient = self.db.get(Patient, account.patient_id)
        self._expire_open_codes(account, "password_reset")
        if self._send_code(account=account, purpose="password_reset", channel=channel, destination=patient.phone, quiet=True):
            self.db.commit()
        return GENERIC_ACCEPTED

    def confirm_password_reset(self, *, national_id: str, code: str, new_password: str) -> None:
        account = self._account_for(national_id)
        if account is None or not account.is_active:
            raise _error(status.HTTP_400_BAD_REQUEST, "CODE_INVALID", "The code is invalid or has expired.")
        self._consume_code(account=account, purpose="password_reset", code=code)
        account.password_hash = hash_password(new_password)
        account.failed_login_count = 0
        account.locked_until = None
        SessionService(self.db, self.settings).revoke_all_for_patient(account.id, reason="password_reset")
        write_audit(
            self.db, provider_id=self._audit_provider(account.patient_id), action="patient_account.password_reset",
            resource_type="patient_account", resource_id=account.id, outcome="success",
            actor_type="patient", patient_account_id=account.id, patient_id=account.patient_id,
        )
        self.db.commit()

    # ------------------------------------------------------------------ contacts
    def add_email(self, *, account: PatientAccount, email: str) -> PatientContact:
        if not self.gateway.available("email"):
            raise _error(status.HTTP_503_SERVICE_UNAVAILABLE, "VERIFICATION_DELIVERY_UNAVAILABLE", "Verification messages cannot be sent right now.")
        try:
            normalized = normalize_contact("email", email)
        except ValueError as exc:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_EMAIL", "The e-mail address is not valid.") from exc
        protector = get_field_protector(self.settings)
        value_hash = protector.blind_index("email", normalized)
        contact = self.db.scalar(
            select(PatientContact).where(
                PatientContact.patient_id == account.patient_id,
                PatientContact.contact_type == "email",
                PatientContact.value_hash == value_hash,
            )
        )
        if contact is None:
            contact = PatientContact(
                id=uuid4(), patient_id=account.patient_id, contact_type="email", value_hash=value_hash,
                value_encrypted=protector.encrypt(normalized), value_masked=mask_contact("email", normalized),
                is_verified=False, is_preferred=False, is_active=True,
            )
            self.db.add(contact)
            self.db.flush()
        if not contact.is_verified:
            self._send_code(account=account, purpose="contact_verification", channel="email", destination=normalized, contact_id=contact.id)
        self.db.commit()
        return contact

    def verify_contact(self, *, account: PatientAccount, contact_id: UUID, code: str) -> PatientContact:
        contact = self.db.get(PatientContact, contact_id)
        if contact is None or contact.patient_id != account.patient_id:
            raise _error(status.HTTP_404_NOT_FOUND, "CONTACT_NOT_FOUND", "No such contact.")
        token = self._consume_code(account=account, purpose="contact_verification", code=code)
        if token.contact_id != contact.id:
            raise _error(status.HTTP_400_BAD_REQUEST, "CODE_INVALID", "The code is invalid or has expired.")
        contact.is_verified = True
        contact.verified_at = utcnow()
        self.db.commit()
        return contact

    def _audit_provider(self, patient_id: UUID) -> UUID:
        """Audit rows need a provider: the patient's first registered provider (portal actions are network-level)."""
        from app.models.patient_provider_profile import PatientProviderProfile

        provider_id = self.db.scalar(
            select(PatientProviderProfile.provider_id)
            .where(PatientProviderProfile.patient_id == patient_id)
            .order_by(PatientProviderProfile.created_at)
        )
        if provider_id is None:
            raise _error(status.HTTP_409_CONFLICT, "PATIENT_NOT_REGISTERED", "The patient is not registered with any provider.")
        return provider_id
