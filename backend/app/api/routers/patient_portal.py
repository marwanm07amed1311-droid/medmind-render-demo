"""P0.4 patient portal, notification inbox and signed inbound webhooks (gap analysis 5.3, 5.7).

GET   /patients/me, /patients/me/timeline, /patients/me/reports, /patients/me/reports/{id}
GET   /patients/me/reports/{id}/documents/{document_id}/download-url
GET   /patients/me/services/{event_id}, /patients/me/notes/{note_id}
GET/POST /patients/me/emergency-contacts   DELETE /patients/me/emergency-contacts/{id}   (identity_verified)
GET   /patients/me/notifications            POST /notifications/{id}/read
GET/PATCH /patients/me/notification-preferences
GET/POST  /patients/me/contacts             POST /patients/me/contacts/{id}/verify
GET/PUT   /patients/me/consents
GET/POST  /patients/me/access-grants        DELETE /patients/me/access-grants/{id}
POST  /webhooks/{source}                    HMAC-signed, replay-protected
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import DatabaseSession, get_patient_identity_protector
from app.core.config import Settings, get_settings
from app.integrations.notification_channels import ChannelGateway, get_channel_gateway
from app.models._common import utcnow
from app.models.identity import PatientAccount
from app.models.messaging import NotificationDeliveryLog, NotificationJob, WebhookReceipt
from app.schemas.identity_access import (
    AccessGrantOut,
    ConsentOut,
    ContactCreate,
    ContactOut,
    ContactVerify,
    PatientAccessGrantCreate,
    PatientConsentSet,
)
from app.security.patient_auth import CurrentPatient
from app.security.signing import verify_webhook_signature
from app.services.access_control_service import AccessGrantService, ConsentService
from app.services.medical_document_service import MedicalDocumentService
from app.services.patient_account_service import PatientAccountService
from app.services.patient_portal_service import PatientPortalService

router = APIRouter(prefix="/patients/me", tags=["patient portal"])
notifications_router = APIRouter(prefix="/notifications", tags=["patient portal"])
webhooks_router = APIRouter(prefix="/webhooks", tags=["webhooks"])

Gateway = Annotated[ChannelGateway, Depends(get_channel_gateway)]


class PatientMeOut(BaseModel):
    patient_id: UUID
    display_name: str | None  # None until identity_verified (audit D-01)
    display_name_en: str | None
    date_of_birth: date | None
    masked_national_id: str
    identity_state: str
    providers: list[dict]
    contacts: list[dict]


class TimelineOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[dict]


class NotificationOut(BaseModel):
    id: UUID
    title: str | None
    body: str
    created_at: datetime
    read_at: datetime | None


class PreferenceChange(BaseModel):
    channel: Literal["push", "sms", "whatsapp", "email", "in_app"]
    opt_in: bool
    locale: Literal["ar", "en"] = "ar"


class PreferencesPatch(BaseModel):
    preferences: list[PreferenceChange] = Field(..., min_length=1, max_length=5)


class PreferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    channel: str
    opt_in: bool
    locale: str


class DownloadUrlOut(BaseModel):
    url: str
    expires_at: int


def _account(session, patient) -> PatientAccount:
    return session.get(PatientAccount, patient.patient_account_id)


@router.get("", response_model=PatientMeOut)
def me(patient: CurrentPatient, session: DatabaseSession) -> PatientMeOut:
    return PatientMeOut(**PatientPortalService(session).me(patient))


@router.get("/timeline", response_model=TimelineOut)
def timeline(patient: CurrentPatient, session: DatabaseSession, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0, le=10_000)] = 0) -> TimelineOut:
    return TimelineOut(**PatientPortalService(session).timeline(patient, limit=limit, offset=offset))


@router.get("/reports")
def reports(patient: CurrentPatient, session: DatabaseSession) -> list[dict]:
    return PatientPortalService(session).reports(patient)


@router.get("/reports/{report_id}")
def report(report_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> dict:
    return PatientPortalService(session).report(patient, report_id)


@router.get("/reports/{report_id}/documents/{document_id}/download-url", response_model=DownloadUrlOut)
def report_document_url(report_id: UUID, document_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> DownloadUrlOut:
    document = PatientPortalService(session).document_for_download(patient, report_id, document_id)
    token, expires = MedicalDocumentService(session).download_token(
        document=document, actor_key=f"patient:{patient.patient_account_id}", for_patient=True,
        session_id=patient.session_id, jti=patient.jti,
    )
    return DownloadUrlOut(url=f"/api/v1/files/{token}", expires_at=expires)


@router.get("/services/{event_id}")
def service_event(event_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> dict:
    return PatientPortalService(session).service_event(patient, event_id)


class EmergencyContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(..., min_length=1, max_length=150)
    relationship: str | None = Field(default=None, max_length=60)
    phone: str = Field(..., min_length=5, max_length=30)


class EmergencyContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    full_name: str
    relationship: str | None
    phone_masked: str
    created_at: datetime


@router.get("/emergency-contacts", response_model=list[EmergencyContactOut])
def list_emergency_contacts(patient: CurrentPatient, session: DatabaseSession) -> list[EmergencyContactOut]:
    from app.services.emergency_contact_service import EmergencyContactService

    return [EmergencyContactOut.model_validate(c) for c in EmergencyContactService(session).list(patient)]


@router.post("/emergency-contacts", response_model=EmergencyContactOut, status_code=status.HTTP_201_CREATED)
def add_emergency_contact(data: EmergencyContactIn, patient: CurrentPatient, session: DatabaseSession) -> EmergencyContactOut:
    from app.services.emergency_contact_service import EmergencyContactService

    return EmergencyContactOut.model_validate(EmergencyContactService(session).add(patient, **data.model_dump()))


@router.delete("/emergency-contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_emergency_contact(contact_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> None:
    from app.services.emergency_contact_service import EmergencyContactService

    EmergencyContactService(session).remove(patient, contact_id)


@router.get("/notes/{note_id}")
def released_note(note_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> dict:
    return PatientPortalService(session).note(patient, note_id)


@router.get("/notifications", response_model=list[NotificationOut])
def notifications(patient: CurrentPatient, session: DatabaseSession, limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[NotificationOut]:
    return [NotificationOut(**n) for n in PatientPortalService(session).notifications(patient, limit=limit)]


@notifications_router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(notification_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> None:
    PatientPortalService(session).mark_read(patient, notification_id)


@router.get("/notification-preferences", response_model=list[PreferenceOut])
def get_preferences(patient: CurrentPatient, session: DatabaseSession) -> list[PreferenceOut]:
    return [PreferenceOut.model_validate(p) for p in PatientPortalService(session).preferences(patient.patient_id)]


@router.patch("/notification-preferences", response_model=list[PreferenceOut])
def patch_preferences(data: PreferencesPatch, patient: CurrentPatient, session: DatabaseSession) -> list[PreferenceOut]:
    return [PreferenceOut.model_validate(p) for p in PatientPortalService(session).set_preferences(patient, data.preferences)]


@router.get("/contacts", response_model=list[ContactOut])
def contacts(patient: CurrentPatient, session: DatabaseSession) -> list[ContactOut]:
    from app.models.identity import PatientContact

    rows = session.scalars(select(PatientContact).where(PatientContact.patient_id == patient.patient_id, PatientContact.is_active == True))  # noqa: E712
    return [ContactOut.model_validate(r) for r in rows]


@router.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def add_contact(data: ContactCreate, patient: CurrentPatient, session: DatabaseSession, gateway: Gateway) -> ContactOut:
    service = PatientAccountService(session, identity=get_patient_identity_protector(), gateway=gateway)
    return ContactOut.model_validate(service.add_email(account=_account(session, patient), email=data.email))


@router.post("/contacts/{contact_id}/verify", response_model=ContactOut)
def verify_contact(contact_id: UUID, data: ContactVerify, patient: CurrentPatient, session: DatabaseSession, gateway: Gateway) -> ContactOut:
    service = PatientAccountService(session, identity=get_patient_identity_protector(), gateway=gateway)
    return ContactOut.model_validate(service.verify_contact(account=_account(session, patient), contact_id=contact_id, code=data.code))


def _require_verified(patient) -> None:
    if patient.identity_state != "identity_verified":
        raise HTTPException(status_code=403, detail={"code": "IDENTITY_NOT_VERIFIED", "message": "Verify your identity before managing sharing."})


@router.get("/consents", response_model=list[ConsentOut])
def my_consents(patient: CurrentPatient, session: DatabaseSession) -> list[ConsentOut]:
    return [ConsentOut.model_validate(c) for c in ConsentService(session).list_for_patient(patient.patient_id)]


@router.put("/consents", response_model=ConsentOut)
def set_my_consent(data: PatientConsentSet, patient: CurrentPatient, session: DatabaseSession) -> ConsentOut:
    _require_verified(patient)
    consent = ConsentService(session).set(
        provider_id=data.provider_id, patient_id=patient.patient_id, consent_type=data.consent_type, status_value=data.status,
        source="patient_app", purpose=None, scope="network" if data.consent_type == "cross_provider_sharing" else "provider",
        valid_from=None, valid_to=data.valid_to, recorded_by_user_id=None,
        audit={"actor_type": "patient", "patient_account_id": patient.patient_account_id},
    )
    return ConsentOut.model_validate(consent)


@router.get("/access-grants", response_model=list[AccessGrantOut])
def my_grants(patient: CurrentPatient, session: DatabaseSession) -> list[AccessGrantOut]:
    return [AccessGrantOut.model_validate(g) for g in AccessGrantService(session).list_for_patient(patient_id=patient.patient_id)]


@router.post("/access-grants", response_model=AccessGrantOut, status_code=status.HTTP_201_CREATED)
def create_my_grant(data: PatientAccessGrantCreate, patient: CurrentPatient, session: DatabaseSession) -> AccessGrantOut:
    _require_verified(patient)
    grant = AccessGrantService(session).create(
        patient_id=patient.patient_id, owner_provider_id=data.owner_provider_id, grantee_provider_id=data.grantee_provider_id,
        scope=data.scope, purpose="patient_request" if data.purpose == "treatment" else data.purpose, expires_at=data.expires_at,
        grantee_user_id=data.grantee_user_id, granted_by="patient", granted_by_patient_account_id=patient.patient_account_id,
        actor_audit={"actor_type": "patient", "patient_account_id": patient.patient_account_id},
    )
    return AccessGrantOut.model_validate(grant)


@router.delete("/access-grants/{grant_id}", response_model=AccessGrantOut)
def revoke_my_grant(grant_id: UUID, patient: CurrentPatient, session: DatabaseSession) -> AccessGrantOut:
    grant = AccessGrantService(session).revoke(
        grant_id=grant_id, allowed=lambda g: g.patient_id == patient.patient_id, revoked_by="patient", reason="patient_revoked",
        actor_audit={"actor_type": "patient", "patient_account_id": patient.patient_account_id},
    )
    return AccessGrantOut.model_validate(grant)


# ---------------------------------------------------------------- inbound webhooks


def _secret_for(source: str, settings: Settings) -> str | None:
    if settings.inbound_webhook_secrets is None:
        return None
    return Settings.pairs(settings.inbound_webhook_secrets.get_secret_value()).get(source)


@webhooks_router.post("/{source}")
async def receive_webhook(
    source: Annotated[str, Path(pattern=r"^[a-z0-9_-]{2,40}$")],
    request: Request,
    session: DatabaseSession,
    timestamp: Annotated[str, Header(alias="X-MedMind-Timestamp")],
    signature: Annotated[str, Header(alias="X-MedMind-Signature", max_length=200)],
    event_id: Annotated[str, Header(alias="X-MedMind-Event-Id", min_length=1, max_length=120)],
) -> dict:
    settings = get_settings()
    body = await request.body()
    secret = _secret_for(source, settings)
    verified = bool(secret) and verify_webhook_signature(
        secret=secret, timestamp=timestamp, body=body, signature=signature, tolerance_seconds=settings.webhook_tolerance_seconds,
    )
    if not verified:
        # Rejections are not stored: an unauthenticated caller must not be able to fill the table.
        raise HTTPException(status_code=401, detail={"code": "WEBHOOK_SIGNATURE_INVALID", "message": "Signature verification failed."})
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail={"code": "WEBHOOK_BODY_INVALID", "message": "The body is not JSON."}) from exc
    receipt = WebhookReceipt(
        id=uuid4(), source=source, external_event_id=event_id, event_type=str(payload.get("event_type", "unknown"))[:60],
        signature_verified=True, payload_sha256=hashlib.sha256(body).hexdigest(), status="accepted",
    )
    session.add(receipt)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return {"status": "duplicate"}  # replay protection: (source, external_event_id) is unique
    if receipt.event_type == "delivery.status":
        job = session.scalar(select(NotificationJob).where(NotificationJob.provider_message_id == str(payload.get("message_id", ""))[:120]))
        outcome = {"delivered": "delivered", "failed": "undeliverable"}.get(str(payload.get("status")))
        if job is not None and outcome is not None:
            session.add(NotificationDeliveryLog(id=uuid4(), job_id=job.id, attempt_no=job.attempts, outcome=outcome))
    receipt.status = "processed"
    receipt.processed_at = utcnow()
    session.commit()
    return {"status": "processed"}
