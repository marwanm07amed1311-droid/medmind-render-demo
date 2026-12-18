"""Contracts for P0.2 orders and referrals. Lab-facing views carry the minimum necessary data."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CatalogEntryCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=50, pattern=r"^[A-Z0-9_.-]+$")
    category: Literal["lab_test", "radiology_exam", "consultation", "procedure"]
    name_en: str = Field(..., min_length=1, max_length=200)
    name_ar: str = Field(..., min_length=1, max_length=200)
    loinc_code: str | None = Field(default=None, max_length=20)
    modality: str | None = Field(default=None, max_length=10)


class CatalogEntryOut(_Out):
    id: UUID
    code: str
    category: str
    name_en: str
    name_ar: str
    loinc_code: str | None
    modality: str | None
    is_active: bool


class AgreementCreate(BaseModel):
    relationship_id: UUID
    service_codes: list[str] = Field(..., min_length=1, max_length=500)
    valid_from: datetime | None = None
    valid_to: datetime | None = None


class AgreementOut(_Out):
    id: UUID
    relationship_id: UUID
    source_provider_id: UUID
    target_provider_id: UUID
    contract_status: str
    valid_from: datetime
    valid_to: datetime | None
    created_by_provider_id: UUID
    activated_at: datetime | None
    service_codes: list[str] = []


class AgreementStatusChange(BaseModel):
    contract_status: Literal["suspended", "terminated", "active"]


class ServiceRequestCreate(BaseModel):
    patient_id: UUID
    encounter_id: UUID
    service_code: str = Field(..., min_length=2, max_length=50)
    priority: Literal["routine", "urgent", "stat"] = "routine"
    clinical_question: str | None = Field(default=None, max_length=500)


class ServiceRequestOut(_Out):
    id: UUID
    provider_id: UUID
    patient_id: UUID
    encounter_id: UUID
    requesting_doctor_id: UUID
    service_catalog_id: UUID
    priority: str
    status: str
    created_at: datetime


class ReferralCreate(BaseModel):
    service_request_id: UUID
    destination_provider_id: UUID


class ReferralOut(_Out):
    id: UUID
    service_request_id: UUID
    source_provider_id: UUID
    destination_provider_id: UUID
    patient_id: UUID
    authorization_reference: str
    status: str
    created_at: datetime
    accepted_at: datetime | None
    lab_order_id: UUID | None = None
    radiology_order_id: UUID | None = None


class ReferralReject(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


class OrderPatientSummary(BaseModel):
    """Minimum necessary for the performing provider: no national ID, phone, address or chart."""

    patient_id: UUID
    display_name: str
    date_of_birth: date | None
    gender: str | None
    medical_record_number: str | None


class OrderItemOut(BaseModel):
    service_code: str
    name_en: str
    status: str


class LabOrderOut(BaseModel):
    id: UUID
    accession_no: str
    external_accession_no: str | None
    status: str
    priority: str
    referral_id: UUID
    authorization_reference: str
    source_provider_id: UUID
    clinical_question: str | None
    patient: OrderPatientSummary
    items: list[OrderItemOut]
    created_at: datetime


class ExternalAccessionSet(BaseModel):
    external_accession_no: str = Field(..., min_length=1, max_length=64)


class SpecimenCreate(BaseModel):
    specimen_type: str = Field(..., min_length=2, max_length=40)
    container_barcode: str | None = Field(default=None, max_length=64)
    collected_at: datetime | None = None


class SpecimenOut(_Out):
    id: UUID
    lab_order_id: UUID
    specimen_type: str
    container_barcode: str | None
    collected_at: datetime
    status: str


class LabResultItem(BaseModel):
    service_code: str | None = Field(default=None, max_length=50)
    panel: str | None = Field(default=None, max_length=100)
    name: str = Field(..., min_length=1, max_length=200)
    canonical_name: str | None = Field(default=None, max_length=200)
    value: Decimal | None = None
    unit: str | None = Field(default=None, max_length=50)
    reference_min: Decimal | None = None
    reference_max: Decimal | None = None
    reference_text: str | None = Field(default=None, max_length=200)
    flag: Literal["normal", "low", "high", "critical", "abnormal", "unknown"] = "unknown"


class LabResultsCreate(BaseModel):
    lab_order_id: UUID
    title: str = Field(default="Laboratory report", max_length=200)
    results: list[LabResultItem] = Field(..., min_length=1, max_length=500)
    # Optional provenance: the AI extraction the technician confirmed (never released itself).
    ai_lab_report_id: UUID | None = None


class RadiologyStudyCreate(BaseModel):
    study_instance_uid: str = Field(..., min_length=3, max_length=64, pattern=r"^[0-9.]+$")
    modality: str = Field(..., min_length=2, max_length=10)
    performed_at: datetime
    storage_reference: str | None = Field(default=None, max_length=300)


class RadiologyStudyOut(_Out):
    id: UUID
    radiology_order_id: UUID
    study_instance_uid: str
    modality: str
    performed_at: datetime
    status: str


class RadiologyReportCreate(BaseModel):
    radiology_order_id: UUID
    radiology_study_id: UUID
    title: str = Field(default="Imaging report", max_length=200)
    findings: str = Field(..., min_length=1, max_length=8000)
    impression: str = Field(..., min_length=1, max_length=4000)
    ai_radiology_report_id: UUID | None = None


class DraftReportOut(BaseModel):
    diagnostic_report_id: UUID
    revision_no: int
    status: str
