"""P0.2 hospital -> laboratory workflow (gap analysis 5.4).

1. A doctor creates a service request for a patient in their care, tied to an
   encounter of their own provider.
2. A referral to a partner checks, on every call (never trusting ids from the
   client): both providers active and verified, an active relationship in the
   source -> destination direction, an active service agreement covering the
   service, the patient's cross-provider sharing consent at the source, and the
   requesting doctor.
3. The destination receives an order with the minimum necessary patient data;
   accepting it creates the destination's own patient profile (identity link)
   but never any access to the source's chart.
4. Accession numbers are unique per performing provider (database UNIQUE).
5. Specimens are recorded; results are entered as DRAFT reports only.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models._common import as_utc, utcnow
from app.models.clinical_orders import (
    LabOrder,
    LabOrderItem,
    ProviderServiceAgreement,
    ProviderServiceAgreementItem,
    RadiologyOrder,
    RadiologyStudy,
    Referral,
    ServiceCatalogEntry,
    ServiceRequest,
    Specimen,
)
from app.models.diagnostic_reports import PatientIdentityVerification
from app.models.ehr_encounter import EHREncounter
from app.models.lab_report import LabReport
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.patient_provider_profile import PatientProviderProfile
from app.models.provider import Provider
from app.models.provider_admin import ProviderRelationship
from app.security.authorization import HISTORY, ORDER, Actor, AuthorizationEngine, ResourceRef
from app.security.staff_context import StaffContext
from app.services.access_control_service import ConsentService, relationship_active
from app.services.audit_writer import write_audit

REFERRAL_RELATIONSHIP_TYPES = ("referral", "lab_partner")
PERFORMING_ORG_TYPES = {"lab_test": ("diagnostic_lab", "hospital"), "radiology_exam": ("diagnostic_lab", "hospital")}


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def _not_found(code: str, message: str) -> HTTPException:
    return _error(status.HTTP_404_NOT_FOUND, code, message)


def _audit(db: Session, staff: StaffContext, **kwargs) -> None:
    write_audit(db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id, **kwargs)


def provider_fully_active(provider: Provider | None) -> bool:
    return (
        provider is not None
        and bool(provider.is_active)
        and provider.lifecycle_status == "active"
        and provider.verification_status == "verified"
    )


class ClinicalOrderService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.engine = AuthorizationEngine(session)

    # ------------------------------------------------------------------ catalog
    def catalog_entry(self, code: str) -> ServiceCatalogEntry:
        entry = self.db.scalar(select(ServiceCatalogEntry).where(ServiceCatalogEntry.code == code))
        if entry is None or not entry.is_active:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "SERVICE_NOT_IN_CATALOG", "Unknown or inactive service code.")
        return entry

    def create_catalog_entry(self, data, *, actor_user_id: UUID, provider_id: UUID) -> ServiceCatalogEntry:
        entry = ServiceCatalogEntry(id=uuid4(), **data.model_dump(), is_active=True)
        self.db.add(entry)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "SERVICE_CODE_EXISTS", "This service code already exists.") from exc
        write_audit(self.db, provider_id=provider_id, action="service_catalog.create", resource_type="service_catalog",
                    resource_id=entry.id, outcome="success", user_id=actor_user_id, actor_type="platform_admin")
        self.db.commit()
        return entry

    # ------------------------------------------------------------------ agreements
    def _agreement_codes(self, agreement_id: UUID) -> list[str]:
        return list(self.db.scalars(
            select(ServiceCatalogEntry.code)
            .join(ProviderServiceAgreementItem, ProviderServiceAgreementItem.service_catalog_id == ServiceCatalogEntry.id)
            .where(ProviderServiceAgreementItem.agreement_id == agreement_id)
            .order_by(ServiceCatalogEntry.code)
        ).all())

    def agreement_out(self, agreement: ProviderServiceAgreement) -> dict:
        data = {c: getattr(agreement, c) for c in (
            "id", "relationship_id", "source_provider_id", "target_provider_id", "contract_status", "valid_from",
            "valid_to", "created_by_provider_id", "activated_at",
        )}
        data["service_codes"] = self._agreement_codes(agreement.id)
        return data

    def create_agreement(self, *, staff: StaffContext, relationship_id: UUID, codes: list[str], valid_from: datetime | None, valid_to: datetime | None) -> ProviderServiceAgreement:
        rel = self.db.get(ProviderRelationship, relationship_id)
        if rel is None or staff.provider_id not in (rel.provider_id, rel.related_provider_id):
            raise _not_found("RELATIONSHIP_NOT_FOUND", "No such relationship for this provider.")
        if rel.status != "active" or rel.relationship_type not in REFERRAL_RELATIONSHIP_TYPES:
            raise _error(status.HTTP_409_CONFLICT, "RELATIONSHIP_NOT_ACTIVE", "The relationship is not an active referral or lab partnership.")
        start = valid_from or utcnow()
        if valid_to is not None and as_utc(valid_to) <= as_utc(start):
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_VALIDITY", "valid_to must be after valid_from.")
        entries = [self.catalog_entry(code) for code in sorted(set(codes))]
        agreement = ProviderServiceAgreement(
            id=uuid4(), relationship_id=rel.id, source_provider_id=rel.provider_id, target_provider_id=rel.related_provider_id,
            contract_status="pending", valid_from=start, valid_to=valid_to, created_by_provider_id=staff.provider_id,
            created_by_user_id=staff.user_id,
        )
        self.db.add(agreement)
        self.db.flush()
        for entry in entries:
            self.db.add(ProviderServiceAgreementItem(id=uuid4(), agreement_id=agreement.id, service_catalog_id=entry.id))
        _audit(self.db, staff, action="service_agreement.create", resource_type="provider_service_agreement", resource_id=agreement.id, outcome="success")
        self.db.commit()
        return agreement

    def change_agreement_status(self, *, staff: StaffContext, agreement_id: UUID, new_status: str) -> ProviderServiceAgreement:
        agreement = self.db.get(ProviderServiceAgreement, agreement_id)
        if agreement is None or staff.provider_id not in (agreement.source_provider_id, agreement.target_provider_id):
            raise _not_found("AGREEMENT_NOT_FOUND", "No such service agreement.")
        if new_status == "active":
            # Two-party consent: the side that proposed it cannot activate it.
            if agreement.created_by_provider_id == staff.provider_id:
                raise _error(status.HTTP_403_FORBIDDEN, "COUNTERPARTY_ACTIVATION_REQUIRED", "The other party must activate this agreement.")
            if agreement.contract_status not in ("pending", "suspended"):
                raise _error(status.HTTP_409_CONFLICT, "AGREEMENT_NOT_ACTIVATABLE", "This agreement cannot be activated.")
            agreement.activated_by_user_id = staff.user_id
            agreement.activated_at = agreement.activated_at or utcnow()
        elif agreement.contract_status == "terminated":
            raise _error(status.HTTP_409_CONFLICT, "AGREEMENT_TERMINATED", "A terminated agreement cannot change.")
        elif new_status in ("suspended", "terminated") and agreement.activated_at is None:
            agreement.activated_at = utcnow()
        agreement.contract_status = new_status
        _audit(self.db, staff, action=f"service_agreement.{new_status}", resource_type="provider_service_agreement", resource_id=agreement.id, outcome="success")
        self.db.commit()
        return agreement

    def list_agreements(self, provider_id: UUID) -> list[ProviderServiceAgreement]:
        return list(self.db.scalars(
            select(ProviderServiceAgreement).where(
                (ProviderServiceAgreement.source_provider_id == provider_id) | (ProviderServiceAgreement.target_provider_id == provider_id)
            ).order_by(ProviderServiceAgreement.created_at)
        ).all())

    def _active_agreement(self, relationship: ProviderRelationship, entry: ServiceCatalogEntry) -> ProviderServiceAgreement | None:
        now = utcnow()
        for agreement in self.db.scalars(
            select(ProviderServiceAgreement)
            .join(ProviderServiceAgreementItem, ProviderServiceAgreementItem.agreement_id == ProviderServiceAgreement.id)
            .where(
                ProviderServiceAgreement.relationship_id == relationship.id,
                ProviderServiceAgreement.contract_status == "active",
                ProviderServiceAgreementItem.service_catalog_id == entry.id,
            )
        ):
            if as_utc(agreement.valid_from) > now or (agreement.valid_to is not None and as_utc(agreement.valid_to) <= now):
                continue
            return agreement
        return None

    # ------------------------------------------------------------------ service requests
    def create_service_request(self, *, staff: StaffContext, data) -> ServiceRequest:
        if staff.role != "doctor" or staff.doctor_id is None:
            raise _error(status.HTTP_403_FORBIDDEN, "STAFF_PERMISSION_DENIED", "Only doctors can order services.")
        encounter = self.db.get(EHREncounter, data.encounter_id)
        if encounter is None or encounter.provider_id != staff.provider_id or encounter.patient_id != data.patient_id:
            raise _not_found("ENCOUNTER_NOT_FOUND", "No visit with this id exists for this patient.")
        # The engine applies tenant, membership, provider status and the care relationship.
        self.engine.require(
            Actor.from_staff(staff), data.patient_id,
            ResourceRef(category=HISTORY, owner_provider_id=staff.provider_id, resource_type="patient"), "treatment",
            action="service_request.create",
        )
        entry = self.catalog_entry(data.service_code)
        request = ServiceRequest(
            id=uuid4(), provider_id=staff.provider_id, patient_id=data.patient_id, encounter_id=encounter.id,
            requesting_doctor_id=staff.doctor_id, service_catalog_id=entry.id, priority=data.priority,
            clinical_question=data.clinical_question, status="active", requested_by_user_id=staff.user_id,
        )
        self.db.add(request)
        self.db.flush()
        _audit(self.db, staff, action="service_request.create", resource_type="service_request", resource_id=request.id,
               outcome="success", patient_id=data.patient_id, purpose="treatment")
        self.db.commit()
        return request

    # ------------------------------------------------------------------ referrals
    def create_referral(self, *, staff: StaffContext, service_request_id: UUID, destination_provider_id: UUID) -> Referral:
        request = self.db.get(ServiceRequest, service_request_id)
        if request is None or request.provider_id != staff.provider_id:
            raise _not_found("SERVICE_REQUEST_NOT_FOUND", "No such service request at this provider.")
        if request.requesting_doctor_id != staff.doctor_id:
            raise _error(status.HTTP_403_FORBIDDEN, "NOT_THE_REQUESTING_DOCTOR", "Only the requesting doctor can refer this request.")
        if request.status != "active":
            raise _error(status.HTTP_409_CONFLICT, "SERVICE_REQUEST_NOT_ACTIVE", "This service request was already referred or closed.")
        # Same patient, same encounter, same provider (re-checked, not trusted).
        encounter = self.db.get(EHREncounter, request.encounter_id)
        if encounter is None or encounter.patient_id != request.patient_id or encounter.provider_id != request.provider_id:
            raise _error(status.HTTP_409_CONFLICT, "ENCOUNTER_MISMATCH", "The request's visit does not match its patient.")
        self.engine.require(
            Actor.from_staff(staff), request.patient_id,
            ResourceRef(category=HISTORY, owner_provider_id=staff.provider_id, resource_type="service_request", resource_id=request.id),
            "treatment", action="referral.create",
        )
        source = self.db.get(Provider, staff.provider_id)
        destination = self.db.get(Provider, destination_provider_id)
        if not provider_fully_active(source):
            raise _error(status.HTTP_403_FORBIDDEN, "PROVIDER_NOT_ACTIVE", "This provider cannot place orders now.")
        entry = self.db.get(ServiceCatalogEntry, request.service_catalog_id)
        if (
            not provider_fully_active(destination)
            or destination.org_type not in PERFORMING_ORG_TYPES.get(entry.category, ())
            or destination.id == source.id
        ):
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "DESTINATION_NOT_ELIGIBLE", "The destination cannot receive this referral.")
        relationship = relationship_active(
            self.db, source_provider_id=source.id, target_provider_id=destination.id, types=REFERRAL_RELATIONSHIP_TYPES
        )
        if relationship is None:
            raise _error(status.HTTP_403_FORBIDDEN, "NO_ACTIVE_RELATIONSHIP", "There is no active partnership with this provider.")
        agreement = self._active_agreement(relationship, entry)
        if agreement is None:
            raise _error(status.HTTP_403_FORBIDDEN, "NO_SERVICE_AGREEMENT", "No active agreement covers this service.")
        consent = ConsentService(self.db).active(source.id, request.patient_id, "cross_provider_sharing")
        if consent is None:
            raise _error(status.HTTP_409_CONFLICT, "CONSENT_REQUIRED", "The patient has not consented to cross-provider sharing.")

        referral = Referral(
            id=uuid4(), service_request_id=request.id, source_provider_id=source.id, destination_provider_id=destination.id,
            patient_id=request.patient_id, relationship_id=relationship.id, agreement_id=agreement.id, consent_id=consent.id,
            authorization_reference=f"REF-{secrets.token_hex(8).upper()}", status="sent", created_by_user_id=staff.user_id,
        )
        self.db.add(referral)
        self.db.flush()
        if entry.category == "lab_test":
            order = LabOrder(
                id=uuid4(), performing_provider_id=destination.id, patient_id=request.patient_id, referral_id=referral.id,
                accession_no=self._accession(), priority=request.priority, status="received",
            )
            self.db.add(order)
            self.db.flush()
            self.db.add(LabOrderItem(id=uuid4(), lab_order_id=order.id, service_catalog_id=entry.id, status="pending"))
        else:
            self.db.add(
                RadiologyOrder(
                    id=uuid4(), performing_provider_id=destination.id, patient_id=request.patient_id, referral_id=referral.id,
                    service_catalog_id=entry.id, accession_uid=self._accession(), modality=entry.modality, status="received",
                )
            )
        request.status = "referred"
        try:
            _audit(self.db, staff, action="referral.create", resource_type="referral", resource_id=referral.id, outcome="success",
                   patient_id=request.patient_id, purpose="treatment", reason_code=destination.tenant_key[:60])
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "REFERRAL_CONFLICT", "This request was already referred to this provider.") from exc
        return referral

    @staticmethod
    def _accession() -> str:
        # Uniqueness is enforced by UQ_lab_orders_provider_accession; 64 random bits make a clash negligible.
        return f"ACC-{utcnow():%y%m%d}-{secrets.token_hex(6).upper()}"

    def referral_for(self, staff: StaffContext, referral_id: UUID) -> Referral:
        referral = self.db.get(Referral, referral_id)
        if referral is None or staff.provider_id not in (referral.source_provider_id, referral.destination_provider_id):
            raise _not_found("REFERRAL_NOT_FOUND", "No such referral.")
        return referral

    def referral_out(self, referral: Referral) -> dict:
        lab = self.db.scalar(select(LabOrder.id).where(LabOrder.referral_id == referral.id))
        rad = self.db.scalar(select(RadiologyOrder.id).where(RadiologyOrder.referral_id == referral.id))
        data = {c: getattr(referral, c) for c in (
            "id", "service_request_id", "source_provider_id", "destination_provider_id", "patient_id",
            "authorization_reference", "status", "created_at", "accepted_at",
        )}
        return {**data, "lab_order_id": lab, "radiology_order_id": rad}

    def list_referrals(self, staff: StaffContext, direction: str, status_filter: str | None) -> list[Referral]:
        column = Referral.destination_provider_id if direction == "incoming" else Referral.source_provider_id
        statement = select(Referral).where(column == staff.provider_id)
        if status_filter:
            statement = statement.where(Referral.status == status_filter)
        return list(self.db.scalars(statement.order_by(Referral.created_at.desc()).limit(200)).all())

    def accept_referral(self, *, staff: StaffContext, referral_id: UUID) -> Referral:
        referral = self.referral_for(staff, referral_id)
        if referral.destination_provider_id != staff.provider_id:
            raise _not_found("REFERRAL_NOT_FOUND", "No such referral.")
        if referral.status != "sent":
            raise _error(status.HTTP_409_CONFLICT, "REFERRAL_NOT_PENDING", "This referral is not waiting for acceptance.")
        if not provider_fully_active(self.db.get(Provider, staff.provider_id)):
            raise _error(status.HTTP_403_FORBIDDEN, "PROVIDER_NOT_ACTIVE", "This provider cannot accept orders now.")
        now = utcnow()
        # Identity link: the performing provider's own profile for this patient. It gives no access
        # to the source provider's chart (the engine still requires a grant for that).
        profile = self.db.scalar(
            select(PatientProviderProfile).where(
                PatientProviderProfile.patient_id == referral.patient_id, PatientProviderProfile.provider_id == staff.provider_id
            )
        )
        if profile is None:
            self.db.add(PatientProviderProfile(
                id=uuid4(), patient_id=referral.patient_id, provider_id=staff.provider_id, preferred_channel="web",
                consent_status="pending", is_active=True,
            ))
        elif not profile.is_active:
            raise _error(status.HTTP_409_CONFLICT, "PATIENT_PROFILE_INACTIVE", "The patient's registration here is inactive.")
        referral.status = "accepted"
        referral.accepted_at = now
        referral.accepted_by_user_id = staff.user_id
        order = self.db.scalar(select(LabOrder).where(LabOrder.referral_id == referral.id))
        rad = self.db.scalar(select(RadiologyOrder).where(RadiologyOrder.referral_id == referral.id))
        for row in (order, rad):
            if row is not None:
                row.status = "accepted"
        if order is not None:
            self.db.flush()
            self.db.add(PatientIdentityVerification(
                id=uuid4(), provider_id=staff.provider_id, patient_id=referral.patient_id, subject_type="lab_order",
                lab_order_id=order.id, matched_on="referral_authorization_reference", outcome="matched",
                verified_by_user_id=staff.user_id,
            ))
        _audit(self.db, staff, action="referral.accept", resource_type="referral", resource_id=referral.id, outcome="success",
               patient_id=referral.patient_id, purpose="lab_processing")
        self.db.commit()
        return referral

    def reject_referral(self, *, staff: StaffContext, referral_id: UUID, reason: str) -> Referral:
        referral = self.referral_for(staff, referral_id)
        if referral.destination_provider_id != staff.provider_id or referral.status != "sent":
            raise _error(status.HTTP_409_CONFLICT, "REFERRAL_NOT_PENDING", "This referral is not waiting for acceptance.")
        referral.status = "rejected"
        referral.rejection_reason = reason
        for model in (LabOrder, RadiologyOrder):
            row = self.db.scalar(select(model).where(model.referral_id == referral.id))
            if row is not None:
                row.status = "cancelled"
        request = self.db.get(ServiceRequest, referral.service_request_id)
        request.status = "active"  # the ordering doctor may refer elsewhere
        _audit(self.db, staff, action="referral.reject", resource_type="referral", resource_id=referral.id, outcome="success",
               patient_id=referral.patient_id)
        self.db.commit()
        return referral

    # ------------------------------------------------------------------ lab orders (performing side)
    def _order_resource(self, order, *, radiology: bool = False) -> ResourceRef:
        return ResourceRef(
            category=ORDER, owner_provider_id=order.performing_provider_id, resource_type="radiology_order" if radiology else "lab_order",
            resource_id=order.id, lab_order_id=None if radiology else order.id, radiology_order_id=order.id if radiology else None,
        )

    def lab_order_for(self, staff: StaffContext, order_id: UUID, *, action: str = "lab_order.read") -> LabOrder:
        order = self.db.get(LabOrder, order_id)
        if order is None or order.performing_provider_id != staff.provider_id:
            raise _not_found("LAB_ORDER_NOT_FOUND", "No such lab order.")
        self.engine.require(Actor.from_staff(staff), order.patient_id, self._order_resource(order), "lab_processing", action=action)
        return order

    def list_lab_orders(self, staff: StaffContext, status_filter: str | None) -> list[LabOrder]:
        statement = select(LabOrder).where(LabOrder.performing_provider_id == staff.provider_id)
        if status_filter:
            statement = statement.where(LabOrder.status == status_filter)
        return list(self.db.scalars(statement.order_by(LabOrder.created_at.desc()).limit(200)).all())

    def lab_order_view(self, order: LabOrder) -> dict:
        """The minimum necessary for processing: no national ID, phone, address or any chart data."""
        referral = self.db.get(Referral, order.referral_id)
        request = self.db.get(ServiceRequest, referral.service_request_id)
        patient = self.db.get(Patient, order.patient_id)
        profile = self.db.scalar(
            select(PatientProviderProfile).where(
                PatientProviderProfile.patient_id == order.patient_id, PatientProviderProfile.provider_id == order.performing_provider_id
            )
        )
        items = self.db.execute(
            select(ServiceCatalogEntry.code, ServiceCatalogEntry.name_en, LabOrderItem.status)
            .join(LabOrderItem, LabOrderItem.service_catalog_id == ServiceCatalogEntry.id)
            .where(LabOrderItem.lab_order_id == order.id)
        ).all()
        return {
            "id": order.id, "accession_no": order.accession_no, "external_accession_no": order.external_accession_no,
            "status": order.status, "priority": order.priority, "referral_id": referral.id,
            "authorization_reference": referral.authorization_reference, "source_provider_id": referral.source_provider_id,
            "clinical_question": request.clinical_question, "created_at": order.created_at,
            "patient": {
                "patient_id": patient.id, "display_name": patient.full_name_en or patient.full_name_ar,
                "date_of_birth": patient.date_of_birth, "gender": patient.gender,
                "medical_record_number": profile.medical_record_number if profile else None,
            },
            "items": [{"service_code": c, "name_en": n, "status": s} for c, n, s in items],
        }

    def set_external_accession(self, *, staff: StaffContext, order_id: UUID, value: str) -> LabOrder:
        order = self.lab_order_for(staff, order_id, action="lab_order.update")
        try:
            order.external_accession_no = value
            self.db.flush()
            _audit(self.db, staff, action="lab_order.external_accession", resource_type="lab_order", resource_id=order.id, outcome="success", patient_id=order.patient_id)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "ACCESSION_EXISTS", "This accession number is already used at this provider.") from exc
        return order

    def collect_specimen(self, *, staff: StaffContext, order_id: UUID, data) -> Specimen:
        order = self.lab_order_for(staff, order_id, action="specimen.collect")
        if order.status not in ("accepted", "collected"):
            raise _error(status.HTTP_409_CONFLICT, "ORDER_NOT_COLLECTABLE", "Specimens can be recorded only for accepted orders.")
        specimen = Specimen(
            id=uuid4(), lab_order_id=order.id, performing_provider_id=order.performing_provider_id, patient_id=order.patient_id,
            specimen_type=data.specimen_type, container_barcode=data.container_barcode,
            collected_at=data.collected_at or utcnow(), collected_by_user_id=staff.user_id, status="collected",
        )
        try:
            self.db.add(specimen)
            order.status = "collected"
            self.db.flush()
            _audit(self.db, staff, action="specimen.collect", resource_type="specimen", resource_id=specimen.id, outcome="success", patient_id=order.patient_id)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "BARCODE_EXISTS", "This container barcode is already used.") from exc
        return specimen

    def enter_lab_results(self, *, staff: StaffContext, data) -> tuple:
        from app.services.diagnostic_report_service import DiagnosticReportService

        order = self.lab_order_for(staff, data.lab_order_id, action="lab_result.enter")
        if order.status not in ("collected", "in_progress"):
            raise _error(status.HTTP_409_CONFLICT, "ORDER_NOT_READY", "Results need a collected specimen first.")
        if data.ai_lab_report_id is not None:
            ai = self.db.get(LabReport, data.ai_lab_report_id)
            if ai is None or ai.provider_id != staff.provider_id or ai.source != "ai_extraction" or ai.patient_id not in (None, order.patient_id):
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "AI_REPORT_INVALID", "The AI extraction does not belong to this order.")
        report = LabReport(
            id=uuid4(), patient_id=order.patient_id, provider_id=order.performing_provider_id, encounter_id=None,
            diagnostic_attachment_id=None, document_type="lab_result", status="processed", source="manual_entry",
            lab_order_id=order.id, entered_by_user_id=staff.user_id,
        )
        self.db.add(report)
        self.db.flush()
        for index, item in enumerate(data.results):
            self.db.add(LabResult(
                id=uuid4(), lab_report_id=report.id, result_index=index, panel=item.panel, raw_name=item.name,
                canonical_name=item.canonical_name, value=item.value, unit=item.unit, reference_min=item.reference_min,
                reference_max=item.reference_max, reference_text=item.reference_text, flag=item.flag, mapping_status="manual",
            ))
        order.status = "in_progress"
        referral = self.db.get(Referral, order.referral_id)
        content = {
            "kind": "lab",
            "accession_no": order.accession_no,
            "results": [
                {k: (str(v) if v is not None and k in ("value", "reference_min", "reference_max") else v)
                 for k, v in item.model_dump().items()}
                for item in data.results
            ],
        }
        diagnostic = DiagnosticReportService(self.db).create_draft(
            staff=staff, patient_id=order.patient_id, report_type="lab", title=data.title, content=content,
            lab_order_id=order.id, referral_id=referral.id, lab_report_id=report.id, ai_lab_report_id=data.ai_lab_report_id,
        )
        return diagnostic

    # ------------------------------------------------------------------ radiology
    def radiology_order_for(self, staff: StaffContext, order_id: UUID, *, action: str) -> RadiologyOrder:
        order = self.db.get(RadiologyOrder, order_id)
        if order is None or order.performing_provider_id != staff.provider_id:
            raise _not_found("RADIOLOGY_ORDER_NOT_FOUND", "No such imaging order.")
        self.engine.require(Actor.from_staff(staff), order.patient_id, self._order_resource(order, radiology=True), "lab_processing", action=action)
        return order

    def register_study(self, *, staff: StaffContext, order_id: UUID, data) -> RadiologyStudy:
        order = self.radiology_order_for(staff, order_id, action="radiology_study.create")
        if order.status not in ("accepted", "collected", "in_progress"):
            raise _error(status.HTTP_409_CONFLICT, "ORDER_NOT_READY", "The imaging order is not accepted.")
        study = RadiologyStudy(
            id=uuid4(), radiology_order_id=order.id, performing_provider_id=order.performing_provider_id,
            patient_id=order.patient_id, study_instance_uid=data.study_instance_uid, modality=data.modality,
            performed_at=data.performed_at, storage_reference=data.storage_reference, status="available",
        )
        try:
            self.db.add(study)
            order.status = "in_progress"
            self.db.flush()
            _audit(self.db, staff, action="radiology_study.create", resource_type="radiology_study", resource_id=study.id, outcome="success", patient_id=order.patient_id)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "STUDY_EXISTS", "This study UID is already registered.") from exc
        return study

    def enter_radiology_report(self, *, staff: StaffContext, data):
        from app.services.diagnostic_report_service import DiagnosticReportService

        order = self.radiology_order_for(staff, data.radiology_order_id, action="radiology_report.enter")
        study = self.db.get(RadiologyStudy, data.radiology_study_id)
        if study is None or study.radiology_order_id != order.id:
            raise _not_found("STUDY_NOT_FOUND", "No such study for this order.")
        content = {"kind": "radiology", "accession_uid": order.accession_uid, "modality": study.modality,
                   "findings": data.findings, "impression": data.impression}
        return DiagnosticReportService(self.db).create_draft(
            staff=staff, patient_id=order.patient_id, report_type="radiology", title=data.title, content=content,
            radiology_order_id=order.id, radiology_study_id=study.id, referral_id=order.referral_id,
            ai_radiology_report_id=data.ai_radiology_report_id,
        )
