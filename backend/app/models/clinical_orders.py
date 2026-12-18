"""P0.2 clinical orders and referrals (gap analysis 4.6 and 4.1).

Every row carries its patient and provider and uses composite foreign keys so
that encounter, service request, referral, lab order, specimen and report stay
on the same patient and the right provider (the pattern of ehr_encounters).

Direction: a referral goes from source_provider_id (the ordering hospital or
clinic) to destination_provider_id (the performing laboratory or imaging
centre). Orders are owned by the performing provider (performing_provider_id).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk

SERVICE_CATEGORIES = ("lab_test", "radiology_exam", "consultation", "procedure")


class ServiceCatalogEntry(Base):
    """The network-wide service taxonomy (Addendum 2). Provider services map to it."""

    __tablename__ = "service_catalog"
    __table_args__ = (
        UniqueConstraint("code", name="UQ_service_catalog_code"),
        CheckConstraint(
            "category IN ('lab_test','radiology_exam','consultation','procedure')", name="CK_service_catalog_category"
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(50))
    category: Mapped[str] = mapped_column(String(20))
    name_en: Mapped[str] = mapped_column(Unicode(200))
    name_ar: Mapped[str] = mapped_column(Unicode(200))
    loinc_code: Mapped[str | None] = mapped_column(String(20))
    modality: Mapped[str | None] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ProviderServiceAgreement(Base):
    """A contract on top of an active provider relationship: which services may be referred.

    Created by one side, activated by the other side's provider_admin (two-party consent).
    """

    __tablename__ = "provider_service_agreements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["relationship_id", "source_provider_id", "target_provider_id"],
            ["provider_relationships.id", "provider_relationships.provider_id", "provider_relationships.related_provider_id"],
            name="FK_provider_service_agreements_relationship",
        ),
        CheckConstraint(
            "contract_status IN ('pending','active','suspended','terminated')",
            name="CK_provider_service_agreements_status",
        ),
        CheckConstraint("source_provider_id <> target_provider_id", name="CK_provider_service_agreements_distinct"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="CK_provider_service_agreements_validity"),
        CheckConstraint(
            "(contract_status IN ('active','suspended','terminated') AND activated_at IS NOT NULL) OR contract_status = 'pending'",
            name="CK_provider_service_agreements_activated",
        ),
        Index("IX_provider_service_agreements_pair", "source_provider_id", "target_provider_id", "contract_status"),
    )

    id: Mapped[UUID] = uuid_pk()
    relationship_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    source_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    target_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    contract_status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"), default="pending")
    valid_from: Mapped[datetime] = ts(nullable=False)
    valid_to: Mapped[datetime | None] = ts()
    created_by_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    activated_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    activated_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ProviderServiceAgreementItem(Base):
    """One allowed service of an agreement (typed, not a JSON list)."""

    __tablename__ = "provider_service_agreement_items"
    __table_args__ = (
        UniqueConstraint("agreement_id", "service_catalog_id", name="UQ_provider_service_agreement_items_pair"),
    )

    id: Mapped[UUID] = uuid_pk()
    agreement_id: Mapped[UUID] = uuid_fk(
        "provider_service_agreements.id", name="FK_provider_service_agreement_items_agreement"
    )
    service_catalog_id: Mapped[UUID] = uuid_fk("service_catalog.id", name="FK_provider_service_agreement_items_service")
    created_at: Mapped[datetime] = created_at()


class ServiceRequest(Base):
    """A doctor's order for a service, tied to the patient, the encounter and the ordering provider."""

    __tablename__ = "service_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["patient_id", "provider_id"],
            ["patient_provider_profiles.patient_id", "patient_provider_profiles.provider_id"],
            name="FK_service_requests_profile",
        ),
        ForeignKeyConstraint(
            ["encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_service_requests_encounter",
        ),
        ForeignKeyConstraint(
            ["requesting_doctor_id", "provider_id"],
            ["doctors.id", "doctors.provider_id"],
            name="FK_service_requests_doctor",
        ),
        CheckConstraint(
            "status IN ('active','referred','completed','cancelled')", name="CK_service_requests_status"
        ),
        CheckConstraint("priority IN ('routine','urgent','stat')", name="CK_service_requests_priority"),
        UniqueConstraint("id", "provider_id", "patient_id", name="UQ_service_requests_id_provider_patient"),
        Index("IX_service_requests_patient", "provider_id", "patient_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    requesting_doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    service_catalog_id: Mapped[UUID] = uuid_fk("service_catalog.id", name="FK_service_requests_service")
    priority: Mapped[str] = mapped_column(String(10), server_default=text("'routine'"), default="routine")
    # Minimum necessary clinical context shared with the performing provider.
    clinical_question: Mapped[str | None] = mapped_column(Unicode(500))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'active'"), default="active")
    requested_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Referral(Base):
    __tablename__ = "referrals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_request_id", "source_provider_id", "patient_id"],
            ["service_requests.id", "service_requests.provider_id", "service_requests.patient_id"],
            name="FK_referrals_service_request",
        ),
        ForeignKeyConstraint(
            ["agreement_id"], ["provider_service_agreements.id"], name="FK_referrals_agreement"
        ),
        ForeignKeyConstraint(["consent_id"], ["patient_consents.id"], name="FK_referrals_consent"),
        ForeignKeyConstraint(["destination_provider_id"], ["providers.id"], name="FK_referrals_destination"),
        CheckConstraint("source_provider_id <> destination_provider_id", name="CK_referrals_distinct"),
        CheckConstraint(
            "status IN ('sent','accepted','rejected','cancelled','completed')", name="CK_referrals_status"
        ),
        CheckConstraint(
            "(status IN ('accepted','completed') AND accepted_at IS NOT NULL) OR status NOT IN ('accepted','completed')",
            name="CK_referrals_accepted",
        ),
        UniqueConstraint("authorization_reference", name="UQ_referrals_authorization_reference"),
        UniqueConstraint("id", "destination_provider_id", "patient_id", name="UQ_referrals_id_destination_patient"),
        UniqueConstraint("service_request_id", "destination_provider_id", name="UQ_referrals_request_destination"),
        Index("IX_referrals_destination_status", "destination_provider_id", "status"),
        Index("IX_referrals_source", "source_provider_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    service_request_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    source_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    destination_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    relationship_id: Mapped[UUID] = uuid_fk("provider_relationships.id", name="FK_referrals_relationship")
    agreement_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    consent_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    authorization_reference: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'sent'"), default="sent")
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    accepted_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    accepted_at: Mapped[datetime | None] = ts()
    rejection_reason: Mapped[str | None] = mapped_column(Unicode(300))
    completed_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


_ORDER_STATUSES = "('received','accepted','collected','in_progress','resulted','cancelled')"


class LabOrder(Base):
    __tablename__ = "lab_orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["referral_id", "performing_provider_id", "patient_id"],
            ["referrals.id", "referrals.destination_provider_id", "referrals.patient_id"],
            name="FK_lab_orders_referral",
        ),
        ForeignKeyConstraint(["performing_provider_id"], ["providers.id"], name="FK_lab_orders_provider"),
        ForeignKeyConstraint(["patient_id"], ["patients.id"], name="FK_lab_orders_patient"),
        CheckConstraint(f"status IN {_ORDER_STATUSES}", name="CK_lab_orders_status"),
        CheckConstraint("priority IN ('routine','urgent','stat')", name="CK_lab_orders_priority"),
        UniqueConstraint("performing_provider_id", "accession_no", name="UQ_lab_orders_provider_accession"),
        UniqueConstraint("id", "performing_provider_id", "patient_id", name="UQ_lab_orders_id_provider_patient"),
        UniqueConstraint("referral_id", name="UQ_lab_orders_referral"),
        Index(
            "UX_lab_orders_provider_external_accession",
            "performing_provider_id",
            "external_accession_no",
            unique=True,
            mssql_where=text("external_accession_no IS NOT NULL"),
            sqlite_where=text("external_accession_no IS NOT NULL"),
        ),
        Index("IX_lab_orders_provider_status", "performing_provider_id", "status", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    performing_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    referral_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    accession_no: Mapped[str] = mapped_column(String(40))
    external_accession_no: Mapped[str | None] = mapped_column(String(64))
    priority: Mapped[str] = mapped_column(String(10), server_default=text("'routine'"), default="routine")
    status: Mapped[str] = mapped_column(String(20), server_default=text("'received'"), default="received")
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class LabOrderItem(Base):
    __tablename__ = "lab_order_items"
    __table_args__ = (
        CheckConstraint("status IN ('pending','resulted','cancelled')", name="CK_lab_order_items_status"),
        UniqueConstraint("lab_order_id", "service_catalog_id", name="UQ_lab_order_items_order_service"),
    )

    id: Mapped[UUID] = uuid_pk()
    lab_order_id: Mapped[UUID] = uuid_fk("lab_orders.id", name="FK_lab_order_items_order")
    service_catalog_id: Mapped[UUID] = uuid_fk("service_catalog.id", name="FK_lab_order_items_service")
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"), default="pending")
    created_at: Mapped[datetime] = created_at()


class Specimen(Base):
    __tablename__ = "specimens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["lab_order_id", "performing_provider_id", "patient_id"],
            ["lab_orders.id", "lab_orders.performing_provider_id", "lab_orders.patient_id"],
            name="FK_specimens_lab_order",
        ),
        CheckConstraint(
            "status IN ('collected','received','rejected','consumed')", name="CK_specimens_status"
        ),
        CheckConstraint("status <> 'rejected' OR rejection_reason IS NOT NULL", name="CK_specimens_rejection"),
        Index(
            "UX_specimens_provider_barcode",
            "performing_provider_id",
            "container_barcode",
            unique=True,
            mssql_where=text("container_barcode IS NOT NULL"),
            sqlite_where=text("container_barcode IS NOT NULL"),
        ),
        Index("IX_specimens_order", "lab_order_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    lab_order_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    performing_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    specimen_type: Mapped[str] = mapped_column(String(40))
    container_barcode: Mapped[str | None] = mapped_column(String(64))
    collected_at: Mapped[datetime] = ts(nullable=False)
    collected_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'collected'"), default="collected")
    rejection_reason: Mapped[str | None] = mapped_column(Unicode(300))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class RadiologyOrder(Base):
    __tablename__ = "radiology_orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["referral_id", "performing_provider_id", "patient_id"],
            ["referrals.id", "referrals.destination_provider_id", "referrals.patient_id"],
            name="FK_radiology_orders_referral",
        ),
        ForeignKeyConstraint(["performing_provider_id"], ["providers.id"], name="FK_radiology_orders_provider"),
        ForeignKeyConstraint(["patient_id"], ["patients.id"], name="FK_radiology_orders_patient"),
        CheckConstraint(f"status IN {_ORDER_STATUSES}", name="CK_radiology_orders_status"),
        UniqueConstraint("performing_provider_id", "accession_uid", name="UQ_radiology_orders_provider_accession"),
        UniqueConstraint("id", "performing_provider_id", "patient_id", name="UQ_radiology_orders_id_provider_patient"),
        UniqueConstraint("referral_id", name="UQ_radiology_orders_referral"),
        Index("IX_radiology_orders_provider_status", "performing_provider_id", "status", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    performing_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    referral_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    service_catalog_id: Mapped[UUID] = uuid_fk("service_catalog.id", name="FK_radiology_orders_service")
    accession_uid: Mapped[str] = mapped_column(String(64))
    modality: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'received'"), default="received")
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class RadiologyStudy(Base):
    __tablename__ = "radiology_studies"
    __table_args__ = (
        ForeignKeyConstraint(
            ["radiology_order_id", "performing_provider_id", "patient_id"],
            ["radiology_orders.id", "radiology_orders.performing_provider_id", "radiology_orders.patient_id"],
            name="FK_radiology_studies_order",
        ),
        CheckConstraint("status IN ('acquired','available','cancelled')", name="CK_radiology_studies_status"),
        UniqueConstraint("performing_provider_id", "study_instance_uid", name="UQ_radiology_studies_uid"),
        UniqueConstraint("id", "performing_provider_id", "patient_id", name="UQ_radiology_studies_id_provider_patient"),
    )

    id: Mapped[UUID] = uuid_pk()
    radiology_order_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    performing_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    study_instance_uid: Mapped[str] = mapped_column(String(64))
    modality: Mapped[str] = mapped_column(String(10))
    performed_at: Mapped[datetime] = ts(nullable=False)
    # A pointer into the imaging archive (PACS); never image bytes.
    storage_reference: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'acquired'"), default="acquired")
    created_at: Mapped[datetime] = created_at()
