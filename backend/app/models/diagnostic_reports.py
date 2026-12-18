"""P0.3 diagnostic report review and release (gap analysis 4.6, 5.5).

``diagnostic_reports`` is the unified object a patient and an authorized
clinician see. Its clinical content lives in ``report_revisions``: one row per
version, immutable once released (database trigger
TR_report_revisions_protect_released plus an ORM guard). AI output
(lab_reports with source='ai_extraction', radiology_reports) is provenance
only: a revision can be released only with human-entered content, by a
qualified human reviewer.

Lifecycle of the report: draft -> under_review -> released -> amended.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk

REPORT_STATUSES = ("draft", "under_review", "released", "amended")
REVISION_STATUSES = ("draft", "under_review", "approved", "released", "superseded", "rejected")


class DiagnosticReport(Base):
    __tablename__ = "diagnostic_reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["patient_id", "provider_id"],
            ["patient_provider_profiles.patient_id", "patient_provider_profiles.provider_id"],
            name="FK_diagnostic_reports_profile",
        ),
        ForeignKeyConstraint(
            ["lab_order_id", "provider_id", "patient_id"],
            ["lab_orders.id", "lab_orders.performing_provider_id", "lab_orders.patient_id"],
            name="FK_diagnostic_reports_lab_order",
        ),
        ForeignKeyConstraint(
            ["radiology_order_id", "provider_id", "patient_id"],
            ["radiology_orders.id", "radiology_orders.performing_provider_id", "radiology_orders.patient_id"],
            name="FK_diagnostic_reports_radiology_order",
        ),
        ForeignKeyConstraint(
            ["radiology_study_id", "provider_id", "patient_id"],
            ["radiology_studies.id", "radiology_studies.performing_provider_id", "radiology_studies.patient_id"],
            name="FK_diagnostic_reports_radiology_study",
        ),
        ForeignKeyConstraint(
            ["encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_diagnostic_reports_encounter",
        ),
        ForeignKeyConstraint(["referral_id"], ["referrals.id"], name="FK_diagnostic_reports_referral"),
        ForeignKeyConstraint(["ai_lab_report_id"], ["lab_reports.id"], name="FK_diagnostic_reports_ai_lab_report"),
        ForeignKeyConstraint(
            ["ai_radiology_report_id"], ["radiology_reports.id"], name="FK_diagnostic_reports_ai_radiology_report"
        ),
        CheckConstraint("report_type IN ('lab','radiology')", name="CK_diagnostic_reports_type"),
        CheckConstraint(
            "status IN ('draft','under_review','released','amended')", name="CK_diagnostic_reports_status"
        ),
        CheckConstraint(
            "(report_type = 'lab' AND radiology_order_id IS NULL AND radiology_study_id IS NULL "
            "AND ai_radiology_report_id IS NULL) OR (report_type = 'radiology' AND lab_order_id IS NULL "
            "AND ai_lab_report_id IS NULL)",
            name="CK_diagnostic_reports_typed_links",
        ),
        CheckConstraint(
            "(status IN ('released','amended') AND released_at IS NOT NULL AND released_revision_no IS NOT NULL) "
            "OR (status IN ('draft','under_review') AND released_at IS NULL)",
            name="CK_diagnostic_reports_released",
        ),
        CheckConstraint("current_revision_no >= 1", name="CK_diagnostic_reports_revision"),
        UniqueConstraint("id", "provider_id", "patient_id", name="UQ_diagnostic_reports_id_provider_patient"),
        Index("IX_diagnostic_reports_patient_released", "patient_id", "released_at"),
        Index("IX_diagnostic_reports_provider_status", "provider_id", "status", "updated_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    report_type: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(Unicode(200))
    encounter_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    referral_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    lab_order_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    radiology_order_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    radiology_study_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    # Provenance only: AI output that assisted the human-entered content.
    ai_lab_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    ai_radiology_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"), default="draft")
    current_revision_no: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    released_revision_no: Mapped[int | None] = mapped_column(Integer)
    released_at: Mapped[datetime | None] = ts()
    released_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ReportRevision(Base):
    """One version of a report's content. Released and superseded revisions never change."""

    __tablename__ = "report_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["diagnostic_report_id", "provider_id", "patient_id"],
            ["diagnostic_reports.id", "diagnostic_reports.provider_id", "diagnostic_reports.patient_id"],
            name="FK_report_revisions_report",
        ),
        ForeignKeyConstraint(["lab_report_id"], ["lab_reports.id"], name="FK_report_revisions_lab_report"),
        CheckConstraint(
            "status IN ('draft','under_review','approved','released','superseded','rejected')",
            name="CK_report_revisions_status",
        ),
        CheckConstraint("revision_no >= 1", name="CK_report_revisions_number"),
        CheckConstraint(
            "revision_no = 1 OR (change_reason IS NOT NULL AND LEN(LTRIM(RTRIM(change_reason))) > 0)",
            name="CK_report_revisions_amend_reason",
        ),
        CheckConstraint(
            "(status IN ('released','superseded') AND released_at IS NOT NULL AND released_by_user_id IS NOT NULL) "
            "OR status NOT IN ('released','superseded')",
            name="CK_report_revisions_released",
        ),
        UniqueConstraint("diagnostic_report_id", "revision_no", name="UQ_report_revisions_number"),
        UniqueConstraint("id", "diagnostic_report_id", name="UQ_report_revisions_id_report"),
    )

    id: Mapped[UUID] = uuid_pk()
    diagnostic_report_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    revision_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"), default="draft")
    # The structured, human-entered clinical content (JSON) and its SHA-256.
    content_json: Mapped[str] = mapped_column(UnicodeText)
    content_sha256: Mapped[str] = mapped_column(String(64))
    lab_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    change_reason: Mapped[str | None] = mapped_column(Unicode(500))
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    submitted_at: Mapped[datetime | None] = ts()
    submitted_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    approved_at: Mapped[datetime | None] = ts()
    approved_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    released_at: Mapped[datetime | None] = ts()
    released_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()


class ReportReview(Base):
    """Every reviewer action on a revision (who, what, when)."""

    __tablename__ = "report_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["revision_id", "diagnostic_report_id"],
            ["report_revisions.id", "report_revisions.diagnostic_report_id"],
            name="FK_report_reviews_revision",
        ),
        ForeignKeyConstraint(
            ["reviewer_membership_id", "reviewer_user_id", "provider_id"],
            ["provider_memberships.id", "provider_memberships.user_id", "provider_memberships.provider_id"],
            name="FK_report_reviews_reviewer",
        ),
        CheckConstraint(
            "action IN ('submit','approve','reject','release','amend')", name="CK_report_reviews_action"
        ),
        CheckConstraint(
            "action <> 'reject' OR (comment IS NOT NULL AND LEN(LTRIM(RTRIM(comment))) > 0)",
            name="CK_report_reviews_reject_comment",
        ),
        Index("IX_report_reviews_report", "diagnostic_report_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    diagnostic_report_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    revision_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    reviewer_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    reviewer_membership_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    action: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Unicode(1000))
    created_at: Mapped[datetime] = created_at()


class ReportAccessGrant(Base):
    """Report-level access for another provider (for example the ordering hospital), with expiry."""

    __tablename__ = "report_access_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["diagnostic_report_id", "owner_provider_id", "patient_id"],
            ["diagnostic_reports.id", "diagnostic_reports.provider_id", "diagnostic_reports.patient_id"],
            name="FK_report_access_grants_report",
        ),
        ForeignKeyConstraint(["grantee_provider_id"], ["providers.id"], name="FK_report_access_grants_grantee"),
        ForeignKeyConstraint(["consent_id"], ["patient_consents.id"], name="FK_report_access_grants_consent"),
        CheckConstraint("owner_provider_id <> grantee_provider_id", name="CK_report_access_grants_distinct"),
        CheckConstraint("expires_at > granted_at", name="CK_report_access_grants_expiry"),
        CheckConstraint(
            "purpose IN ('referral_results','treatment','patient_request')", name="CK_report_access_grants_purpose"
        ),
        Index(
            "UX_report_access_grants_active",
            "diagnostic_report_id",
            "grantee_provider_id",
            unique=True,
            mssql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
        Index("IX_report_access_grants_grantee", "grantee_provider_id", "patient_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    diagnostic_report_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    owner_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    grantee_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    referral_id: Mapped[UUID | None] = uuid_fk("referrals.id", name="FK_report_access_grants_referral", nullable=True)
    consent_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    purpose: Mapped[str] = mapped_column(String(30))
    granted_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = ts(nullable=False)
    revoked_at: Mapped[datetime | None] = ts()
    revoked_reason: Mapped[str | None] = mapped_column(Unicode(300))


class MedicalDocument(Base):
    """Metadata of a stored clinical file. Bytes live in private storage; only metadata and the hash live here."""

    __tablename__ = "medical_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["patient_id", "provider_id"],
            ["patient_provider_profiles.patient_id", "patient_provider_profiles.provider_id"],
            name="FK_medical_documents_profile",
        ),
        ForeignKeyConstraint(
            ["diagnostic_report_id", "provider_id", "patient_id"],
            ["diagnostic_reports.id", "diagnostic_reports.provider_id", "diagnostic_reports.patient_id"],
            name="FK_medical_documents_report",
        ),
        ForeignKeyConstraint(
            ["diagnostic_attachment_id"], ["diagnostic_attachments.id"], name="FK_medical_documents_attachment"
        ),
        # Added by the P0.4 migration, once service_events exists.
        ForeignKeyConstraint(["service_event_id"], ["service_events.id"], name="FK_medical_documents_service_event"),
        CheckConstraint(
            "scan_status IN ('pending','clean','infected','error','not_scanned')",
            name="CK_medical_documents_scan_status",
        ),
        CheckConstraint(
            "status IN ('active','quarantined','superseded','archived')", name="CK_medical_documents_status"
        ),
        CheckConstraint(
            "release_status IN ('unreleased','released','withheld')", name="CK_medical_documents_release_status"
        ),
        CheckConstraint("size_bytes > 0", name="CK_medical_documents_size"),
        CheckConstraint(
            "release_status <> 'released' OR (status = 'active' AND scan_status IN ('clean','not_scanned'))",
            name="CK_medical_documents_releasable",
        ),
        UniqueConstraint("storage_key", name="UQ_medical_documents_storage_key"),
        Index("IX_medical_documents_patient", "provider_id", "patient_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    diagnostic_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    diagnostic_attachment_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    service_event_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    document_type: Mapped[str] = mapped_column(String(40))
    storage_backend: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str] = mapped_column(String(300))
    content_sha256: Mapped[str] = mapped_column(String(64))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    scan_status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"), default="pending")
    scanned_at: Mapped[datetime | None] = ts()
    status: Mapped[str] = mapped_column(String(20), server_default=text("'active'"), default="active")
    release_status: Mapped[str] = mapped_column(String(20), server_default=text("'unreleased'"), default="unreleased")
    uploaded_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PatientIdentityVerification(Base):
    """An auditable identity match before a result or document is linked to a patient.

    A mismatch leaves the subject quarantined until a human resolves it.
    """

    __tablename__ = "patient_identity_verifications"
    __table_args__ = (
        CheckConstraint("subject_type IN ('lab_order','medical_document')", name="CK_patient_identity_verifications_subject"),
        CheckConstraint(
            "outcome IN ('matched','mismatch','quarantined','resolved')", name="CK_patient_identity_verifications_outcome"
        ),
        CheckConstraint(
            "(subject_type = 'lab_order' AND lab_order_id IS NOT NULL AND medical_document_id IS NULL) OR "
            "(subject_type = 'medical_document' AND medical_document_id IS NOT NULL AND lab_order_id IS NULL)",
            name="CK_patient_identity_verifications_typed",
        ),
        Index("IX_patient_identity_verifications_provider", "provider_id", "outcome", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_patient_identity_verifications_provider")
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_identity_verifications_patient")
    subject_type: Mapped[str] = mapped_column(String(20))
    lab_order_id: Mapped[UUID | None] = uuid_fk(
        "lab_orders.id", name="FK_patient_identity_verifications_lab_order", nullable=True
    )
    medical_document_id: Mapped[UUID | None] = uuid_fk(
        "medical_documents.id", name="FK_patient_identity_verifications_document", nullable=True
    )
    # Which identifiers were compared (names only, never values), e.g. "national_id_hash,date_of_birth".
    matched_on: Mapped[str] = mapped_column(String(200))
    outcome: Mapped[str] = mapped_column(String(20))
    verified_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    resolution_note: Mapped[str | None] = mapped_column(Unicode(500))
    created_at: Mapped[datetime] = created_at()


class DiagnosticAIReview(Base):
    """A human decision on an AI output (radiology assessment or lab extraction)."""

    __tablename__ = "diagnostic_ai_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('accepted','corrected','rejected')", name="CK_diagnostic_ai_reviews_decision"),
        CheckConstraint(
            "(lab_report_id IS NOT NULL AND radiology_report_id IS NULL) OR "
            "(lab_report_id IS NULL AND radiology_report_id IS NOT NULL)",
            name="CK_diagnostic_ai_reviews_subject",
        ),
        Index("IX_diagnostic_ai_reviews_report", "diagnostic_report_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_diagnostic_ai_reviews_provider")
    diagnostic_report_id: Mapped[UUID] = uuid_fk("diagnostic_reports.id", name="FK_diagnostic_ai_reviews_report")
    lab_report_id: Mapped[UUID | None] = uuid_fk("lab_reports.id", name="FK_diagnostic_ai_reviews_lab_report", nullable=True)
    radiology_report_id: Mapped[UUID | None] = uuid_fk(
        "radiology_reports.id", name="FK_diagnostic_ai_reviews_radiology_report", nullable=True
    )
    decision: Mapped[str] = mapped_column(String(20))
    reviewer_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    note: Mapped[str | None] = mapped_column(Unicode(500))
    created_at: Mapped[datetime] = created_at()
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
