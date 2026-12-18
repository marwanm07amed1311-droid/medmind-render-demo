"""P0.2 orders and referrals (gap analysis 5.4).

GET/POST /service-catalog                       network service taxonomy (POST: platform admin)
GET/POST /service-agreements, POST /service-agreements/{id}/status
POST /service-requests                          doctor, patient in care, own encounter
POST /referrals, GET /referrals, GET /referrals/{id}
POST /referrals/{id}/accept, /reject            performing provider
GET  /lab-orders, GET /lab-orders/{id}          minimum necessary data
PUT  /lab-orders/{id}/external-accession
POST /lab-orders/{id}/collect                   specimen
POST /lab-results                               structured results -> DRAFT report
POST /radiology-orders/{id}/studies, POST /radiology-results
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, status

from app.api.dependencies import CurrentProvider, CurrentStaff, DatabaseSession
from app.schemas.clinical_orders import (
    AgreementCreate,
    AgreementOut,
    AgreementStatusChange,
    CatalogEntryCreate,
    CatalogEntryOut,
    DraftReportOut,
    ExternalAccessionSet,
    LabOrderOut,
    LabResultsCreate,
    RadiologyReportCreate,
    RadiologyStudyCreate,
    RadiologyStudyOut,
    ReferralCreate,
    ReferralOut,
    ReferralReject,
    ServiceRequestCreate,
    ServiceRequestOut,
    SpecimenCreate,
    SpecimenOut,
)
from app.security.permission_deps import StaffWith
from app.security.platform_admin import PlatformAdmin
from app.services.clinical_order_service import ClinicalOrderService

router = APIRouter(tags=["clinical orders and referrals"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_lab_order_process = StaffWith("lab_order.process")
Can_lab_result_enter = StaffWith("lab_result.enter")
Can_referral_create = StaffWith("referral.create")
Can_referral_receive = StaffWith("referral.receive")
Can_service_agreement_manage = StaffWith("service_agreement.manage")
Can_service_request_create = StaffWith("service_request.create")
Can_specimen_collect = StaffWith("specimen.collect")


@router.get("/service-catalog", response_model=list[CatalogEntryOut])
def list_catalog(provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> list[CatalogEntryOut]:
    from sqlalchemy import select

    from app.models.clinical_orders import ServiceCatalogEntry

    rows = session.scalars(select(ServiceCatalogEntry).where(ServiceCatalogEntry.is_active == True).order_by(ServiceCatalogEntry.code))  # noqa: E712
    return [CatalogEntryOut.model_validate(r) for r in rows]


@router.post("/service-catalog", response_model=CatalogEntryOut, status_code=status.HTTP_201_CREATED)
def create_catalog_entry(data: CatalogEntryCreate, admin: PlatformAdmin, session: DatabaseSession) -> CatalogEntryOut:
    entry = ClinicalOrderService(session).create_catalog_entry(data, actor_user_id=admin.user_id, provider_id=admin.home_provider_id)
    return CatalogEntryOut.model_validate(entry)


@router.post("/service-agreements", response_model=AgreementOut, status_code=status.HTTP_201_CREATED)
def create_agreement(data: AgreementCreate, provider: CurrentProvider, staff: Can_service_agreement_manage, session: DatabaseSession) -> AgreementOut:
    service = ClinicalOrderService(session)
    agreement = service.create_agreement(staff=staff, relationship_id=data.relationship_id, codes=data.service_codes, valid_from=data.valid_from, valid_to=data.valid_to)
    return AgreementOut(**service.agreement_out(agreement))


@router.get("/service-agreements", response_model=list[AgreementOut])
def list_agreements(provider: CurrentProvider, staff: Can_service_agreement_manage, session: DatabaseSession) -> list[AgreementOut]:
    service = ClinicalOrderService(session)
    return [AgreementOut(**service.agreement_out(a)) for a in service.list_agreements(staff.provider_id)]


@router.post("/service-agreements/{agreement_id}/status", response_model=AgreementOut)
def change_agreement(agreement_id: UUID, data: AgreementStatusChange, provider: CurrentProvider, staff: Can_service_agreement_manage, session: DatabaseSession) -> AgreementOut:
    service = ClinicalOrderService(session)
    return AgreementOut(**service.agreement_out(service.change_agreement_status(staff=staff, agreement_id=agreement_id, new_status=data.contract_status)))


@router.post("/service-requests", response_model=ServiceRequestOut, status_code=status.HTTP_201_CREATED)
def create_service_request(data: ServiceRequestCreate, provider: CurrentProvider, staff: Can_service_request_create, session: DatabaseSession) -> ServiceRequestOut:
    return ServiceRequestOut.model_validate(ClinicalOrderService(session).create_service_request(staff=staff, data=data))


@router.post("/referrals", response_model=ReferralOut, status_code=status.HTTP_201_CREATED)
def create_referral(data: ReferralCreate, provider: CurrentProvider, staff: Can_referral_create, session: DatabaseSession) -> ReferralOut:
    service = ClinicalOrderService(session)
    referral = service.create_referral(staff=staff, service_request_id=data.service_request_id, destination_provider_id=data.destination_provider_id)
    return ReferralOut(**service.referral_out(referral))


@router.get("/referrals", response_model=list[ReferralOut])
def list_referrals(
    provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession,
    direction: Literal["incoming", "outgoing"] = "incoming", status_filter: str | None = None,
) -> list[ReferralOut]:
    from app.security.permission_deps import permission_denied
    from app.security.permissions import has_permission

    needed = "referral.receive" if direction == "incoming" else "referral.create"
    if not has_permission(session, staff.user_id, staff.provider_id, staff.role, needed):
        raise permission_denied()
    service = ClinicalOrderService(session)
    return [ReferralOut(**service.referral_out(r)) for r in service.list_referrals(staff, direction, status_filter)]


@router.get("/referrals/{referral_id}", response_model=ReferralOut)
def get_referral(referral_id: UUID, provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> ReferralOut:
    from app.security.permission_deps import permission_denied
    from app.security.permissions import permissions_for

    perms = permissions_for(session, staff.user_id, staff.provider_id, staff.role)
    if not perms & {"referral.create", "referral.receive"}:
        raise permission_denied()
    service = ClinicalOrderService(session)
    return ReferralOut(**service.referral_out(service.referral_for(staff, referral_id)))


@router.post("/referrals/{referral_id}/accept", response_model=ReferralOut)
def accept_referral(referral_id: UUID, provider: CurrentProvider, staff: Can_referral_receive, session: DatabaseSession) -> ReferralOut:
    service = ClinicalOrderService(session)
    return ReferralOut(**service.referral_out(service.accept_referral(staff=staff, referral_id=referral_id)))


@router.post("/referrals/{referral_id}/reject", response_model=ReferralOut)
def reject_referral(referral_id: UUID, data: ReferralReject, provider: CurrentProvider, staff: Can_referral_receive, session: DatabaseSession) -> ReferralOut:
    service = ClinicalOrderService(session)
    return ReferralOut(**service.referral_out(service.reject_referral(staff=staff, referral_id=referral_id, reason=data.reason)))


@router.get("/lab-orders", response_model=list[LabOrderOut])
def list_lab_orders(provider: CurrentProvider, staff: Can_lab_order_process, session: DatabaseSession, status_filter: str | None = None) -> list[LabOrderOut]:
    service = ClinicalOrderService(session)
    result = []
    for order in service.list_lab_orders(staff, status_filter):
        if order.status in ("received", "cancelled"):
            continue  # patient details appear only once the referral is accepted
        result.append(LabOrderOut(**service.lab_order_view(service.lab_order_for(staff, order.id))))
    return result


@router.get("/lab-orders/{order_id}", response_model=LabOrderOut)
def get_lab_order(order_id: UUID, provider: CurrentProvider, staff: Can_lab_order_process, session: DatabaseSession) -> LabOrderOut:
    service = ClinicalOrderService(session)
    return LabOrderOut(**service.lab_order_view(service.lab_order_for(staff, order_id)))


@router.put("/lab-orders/{order_id}/external-accession", response_model=LabOrderOut)
def set_external_accession(order_id: UUID, data: ExternalAccessionSet, provider: CurrentProvider, staff: Can_lab_order_process, session: DatabaseSession) -> LabOrderOut:
    service = ClinicalOrderService(session)
    return LabOrderOut(**service.lab_order_view(service.set_external_accession(staff=staff, order_id=order_id, value=data.external_accession_no)))


@router.post("/lab-orders/{order_id}/collect", response_model=SpecimenOut, status_code=status.HTTP_201_CREATED)
def collect_specimen(order_id: UUID, data: SpecimenCreate, provider: CurrentProvider, staff: Can_specimen_collect, session: DatabaseSession) -> SpecimenOut:
    return SpecimenOut.model_validate(ClinicalOrderService(session).collect_specimen(staff=staff, order_id=order_id, data=data))


@router.post("/lab-results", response_model=DraftReportOut, status_code=status.HTTP_201_CREATED)
def enter_lab_results(data: LabResultsCreate, provider: CurrentProvider, staff: Can_lab_result_enter, session: DatabaseSession) -> DraftReportOut:
    return DraftReportOut(**ClinicalOrderService(session).enter_lab_results(staff=staff, data=data))


@router.post("/radiology-orders/{order_id}/studies", response_model=RadiologyStudyOut, status_code=status.HTTP_201_CREATED)
def register_study(order_id: UUID, data: RadiologyStudyCreate, provider: CurrentProvider, staff: Can_lab_order_process, session: DatabaseSession) -> RadiologyStudyOut:
    return RadiologyStudyOut.model_validate(ClinicalOrderService(session).register_study(staff=staff, order_id=order_id, data=data))


@router.post("/radiology-results", response_model=DraftReportOut, status_code=status.HTTP_201_CREATED)
def enter_radiology_report(data: RadiologyReportCreate, provider: CurrentProvider, staff: Can_lab_result_enter, session: DatabaseSession) -> DraftReportOut:
    return DraftReportOut(**ClinicalOrderService(session).enter_radiology_report(staff=staff, data=data))
