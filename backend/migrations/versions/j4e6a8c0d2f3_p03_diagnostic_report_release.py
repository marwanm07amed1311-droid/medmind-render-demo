"""P0.3 diagnostic report review and release

Revision ID: j4e6a8c0d2f3
Revises: i3d5f7b9c1e2
Create Date: 2026-11-21 11:00:00.000000

Gap analysis 4.6 and 5.5: unified diagnostic_reports with immutable
report_revisions (trigger TR_report_revisions_protect_released),
report_reviews, report_access_grants, medical_documents (private-storage
metadata, scanning and quarantine state), patient_identity_verifications and
diagnostic_ai_reviews. lab_reports is extended (not replaced): source
distinguishes AI output from human-entered results, the attachment becomes
optional (one report per attachment is still enforced by a filtered unique
index) and a composite foreign key links it to its lab order. The existing
AI pipeline statuses (pending/processing/processed) are unchanged; the
review lifecycle lives on diagnostic_reports.
Index diagnostic_reports(patient_id, released_at) (gap analysis 4.9).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "j4e6a8c0d2f3"
down_revision: Union[str, Sequence[str], None] = "i3d5f7b9c1e2"
branch_labels = None
depends_on = None


def _offline() -> bool:
    return op.get_context().as_sql


def _existing_tables() -> set[str]:
    if _offline():
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_exists(table: str, column: str) -> bool:
    if _offline():
        return False
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def _object_exists(name: str) -> bool:
    """A constraint, index or trigger name (SQL Server catalog)."""
    if _offline():
        return False
    bind = op.get_bind()
    found = bind.execute(
        sa.text(
            "SELECT 1 FROM sys.objects WHERE name = :n UNION ALL "
            "SELECT 1 FROM sys.indexes WHERE name = :n"
        ),
        {"n": name},
    ).first()
    return found is not None


def _add_column(table: str, column: sa.Column) -> None:
    if not _column_exists(table, column.name):
        op.add_column(table, column)


def _drop_column(table: str, name: str) -> None:
    if _offline() or _column_exists(table, name):
        op.drop_column(table, name, mssql_drop_default=True)


def _replace_check(table: str, name: str, condition: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _create_check(table: str, name: str, condition: str) -> None:
    if _offline() or not _object_exists(name):
        op.create_check_constraint(name, table, condition)


def _drop_constraint(table: str, name: str, type_: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_=type_)


def _drop_index(table: str, name: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_index(name, table_name=table)


def _drop_tables(names: list[str]) -> None:
    existing = _existing_tables()
    for name in names:
        if _offline() or name in existing:
            op.drop_table(name)


def _refuse_if(sql: str, message: str) -> None:
    """Explicit irreversible-step guard for downgrades: stop rather than destroy data."""
    if _offline():
        op.execute(f"IF EXISTS ({sql}) THROW 50001, N'{message}', 1;")
        return
    if op.get_bind().execute(sa.text(sql)).first() is not None:
        raise RuntimeError(message)


NEW_TABLES_DROP_ORDER = [
    "report_reviews",
    "patient_identity_verifications",
    "report_revisions",
    "report_access_grants",
    "medical_documents",
    "diagnostic_ai_reviews",
    "diagnostic_reports"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "diagnostic_reports" not in existing:
        op.create_table('diagnostic_reports',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('report_type', sa.String(length=10), nullable=False),
        sa.Column('title', sa.Unicode(length=200), nullable=False),
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('referral_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('lab_order_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('radiology_order_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('radiology_study_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('ai_lab_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('ai_radiology_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'draft'"), nullable=False),
        sa.Column('current_revision_no', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('released_revision_no', sa.Integer(), nullable=True),
        sa.Column('released_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('released_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(report_type = 'lab' AND radiology_order_id IS NULL AND radiology_study_id IS NULL AND ai_radiology_report_id IS NULL) OR (report_type = 'radiology' AND lab_order_id IS NULL AND ai_lab_report_id IS NULL)", name='CK_diagnostic_reports_typed_links'),
        sa.CheckConstraint("(status IN ('released','amended') AND released_at IS NOT NULL AND released_revision_no IS NOT NULL) OR (status IN ('draft','under_review') AND released_at IS NULL)", name='CK_diagnostic_reports_released'),
        sa.CheckConstraint("report_type IN ('lab','radiology')", name='CK_diagnostic_reports_type'),
        sa.CheckConstraint("status IN ('draft','under_review','released','amended')", name='CK_diagnostic_reports_status'),
        sa.CheckConstraint('current_revision_no >= 1', name='CK_diagnostic_reports_revision'),
        sa.ForeignKeyConstraint(['ai_lab_report_id'], ['lab_reports.id'], name='FK_diagnostic_reports_ai_lab_report'),
        sa.ForeignKeyConstraint(['ai_radiology_report_id'], ['radiology_reports.id'], name='FK_diagnostic_reports_ai_radiology_report'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_diagnostic_reports_encounter'),
        sa.ForeignKeyConstraint(['lab_order_id', 'provider_id', 'patient_id'], ['lab_orders.id', 'lab_orders.performing_provider_id', 'lab_orders.patient_id'], name='FK_diagnostic_reports_lab_order'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_diagnostic_reports_profile'),
        sa.ForeignKeyConstraint(['radiology_order_id', 'provider_id', 'patient_id'], ['radiology_orders.id', 'radiology_orders.performing_provider_id', 'radiology_orders.patient_id'], name='FK_diagnostic_reports_radiology_order'),
        sa.ForeignKeyConstraint(['radiology_study_id', 'provider_id', 'patient_id'], ['radiology_studies.id', 'radiology_studies.performing_provider_id', 'radiology_studies.patient_id'], name='FK_diagnostic_reports_radiology_study'),
        sa.ForeignKeyConstraint(['referral_id'], ['referrals.id'], name='FK_diagnostic_reports_referral'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'provider_id', 'patient_id', name='UQ_diagnostic_reports_id_provider_patient')
        )
        op.create_index('IX_diagnostic_reports_patient_released', 'diagnostic_reports', ['patient_id', 'released_at'], unique=False)
        op.create_index('IX_diagnostic_reports_provider_status', 'diagnostic_reports', ['provider_id', 'status', 'updated_at'], unique=False)

    if "diagnostic_ai_reviews" not in existing:
        op.create_table('diagnostic_ai_reviews',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('lab_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('radiology_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('decision', sa.String(length=20), nullable=False),
        sa.Column('reviewer_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('note', sa.Unicode(length=500), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('is_current', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("decision IN ('accepted','corrected','rejected')", name='CK_diagnostic_ai_reviews_decision'),
        sa.CheckConstraint('(lab_report_id IS NOT NULL AND radiology_report_id IS NULL) OR (lab_report_id IS NULL AND radiology_report_id IS NOT NULL)', name='CK_diagnostic_ai_reviews_subject'),
        sa.ForeignKeyConstraint(['diagnostic_report_id'], ['diagnostic_reports.id'], name='FK_diagnostic_ai_reviews_report'),
        sa.ForeignKeyConstraint(['lab_report_id'], ['lab_reports.id'], name='FK_diagnostic_ai_reviews_lab_report'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_diagnostic_ai_reviews_provider'),
        sa.ForeignKeyConstraint(['radiology_report_id'], ['radiology_reports.id'], name='FK_diagnostic_ai_reviews_radiology_report'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_diagnostic_ai_reviews_report', 'diagnostic_ai_reviews', ['diagnostic_report_id'], unique=False)

    if "medical_documents" not in existing:
        op.create_table('medical_documents',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('diagnostic_attachment_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('service_event_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('document_type', sa.String(length=40), nullable=False),
        sa.Column('storage_backend', sa.String(length=20), nullable=False),
        sa.Column('storage_key', sa.String(length=300), nullable=False),
        sa.Column('content_sha256', sa.String(length=64), nullable=False),
        sa.Column('mime_type', sa.String(length=100), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('scan_status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('scanned_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column('release_status', sa.String(length=20), server_default=sa.text("'unreleased'"), nullable=False),
        sa.Column('uploaded_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("release_status <> 'released' OR (status = 'active' AND scan_status IN ('clean','not_scanned'))", name='CK_medical_documents_releasable'),
        sa.CheckConstraint("release_status IN ('unreleased','released','withheld')", name='CK_medical_documents_release_status'),
        sa.CheckConstraint("scan_status IN ('pending','clean','infected','error','not_scanned')", name='CK_medical_documents_scan_status'),
        sa.CheckConstraint("status IN ('active','quarantined','superseded','archived')", name='CK_medical_documents_status'),
        sa.CheckConstraint('size_bytes > 0', name='CK_medical_documents_size'),
        sa.ForeignKeyConstraint(['diagnostic_attachment_id'], ['diagnostic_attachments.id'], name='FK_medical_documents_attachment'),
        sa.ForeignKeyConstraint(['diagnostic_report_id', 'provider_id', 'patient_id'], ['diagnostic_reports.id', 'diagnostic_reports.provider_id', 'diagnostic_reports.patient_id'], name='FK_medical_documents_report'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_medical_documents_profile'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('storage_key', name='UQ_medical_documents_storage_key')
        )
        op.create_index('IX_medical_documents_patient', 'medical_documents', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "report_access_grants" not in existing:
        op.create_table('report_access_grants',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('owner_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('grantee_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('referral_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('consent_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('purpose', sa.String(length=30), nullable=False),
        sa.Column('granted_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('revoked_reason', sa.Unicode(length=300), nullable=True),
        sa.CheckConstraint("purpose IN ('referral_results','treatment','patient_request')", name='CK_report_access_grants_purpose'),
        sa.CheckConstraint('expires_at > granted_at', name='CK_report_access_grants_expiry'),
        sa.CheckConstraint('owner_provider_id <> grantee_provider_id', name='CK_report_access_grants_distinct'),
        sa.ForeignKeyConstraint(['consent_id'], ['patient_consents.id'], name='FK_report_access_grants_consent'),
        sa.ForeignKeyConstraint(['diagnostic_report_id', 'owner_provider_id', 'patient_id'], ['diagnostic_reports.id', 'diagnostic_reports.provider_id', 'diagnostic_reports.patient_id'], name='FK_report_access_grants_report'),
        sa.ForeignKeyConstraint(['grantee_provider_id'], ['providers.id'], name='FK_report_access_grants_grantee'),
        sa.ForeignKeyConstraint(['referral_id'], ['referrals.id'], name='FK_report_access_grants_referral'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_report_access_grants_grantee', 'report_access_grants', ['grantee_provider_id', 'patient_id'], unique=False)
        op.create_index('UX_report_access_grants_active', 'report_access_grants', ['diagnostic_report_id', 'grantee_provider_id'], unique=True, mssql_where=sa.text('revoked_at IS NULL'), sqlite_where=sa.text('revoked_at IS NULL'))

    if "report_revisions" not in existing:
        op.create_table('report_revisions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('revision_no', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'draft'"), nullable=False),
        sa.Column('content_json', mssql.NVARCHAR(), nullable=False),
        sa.Column('content_sha256', sa.String(length=64), nullable=False),
        sa.Column('lab_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('change_reason', sa.Unicode(length=500), nullable=True),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('submitted_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('submitted_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('approved_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('approved_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('released_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('released_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status IN ('released','superseded') AND released_at IS NOT NULL AND released_by_user_id IS NOT NULL) OR status NOT IN ('released','superseded')", name='CK_report_revisions_released'),
        sa.CheckConstraint("status IN ('draft','under_review','approved','released','superseded','rejected')", name='CK_report_revisions_status'),
        sa.CheckConstraint('revision_no = 1 OR (change_reason IS NOT NULL AND LEN(LTRIM(RTRIM(change_reason))) > 0)', name='CK_report_revisions_amend_reason'),
        sa.CheckConstraint('revision_no >= 1', name='CK_report_revisions_number'),
        sa.ForeignKeyConstraint(['diagnostic_report_id', 'provider_id', 'patient_id'], ['diagnostic_reports.id', 'diagnostic_reports.provider_id', 'diagnostic_reports.patient_id'], name='FK_report_revisions_report'),
        sa.ForeignKeyConstraint(['lab_report_id'], ['lab_reports.id'], name='FK_report_revisions_lab_report'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('diagnostic_report_id', 'revision_no', name='UQ_report_revisions_number'),
        sa.UniqueConstraint('id', 'diagnostic_report_id', name='UQ_report_revisions_id_report')
        )

    if "patient_identity_verifications" not in existing:
        op.create_table('patient_identity_verifications',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('subject_type', sa.String(length=20), nullable=False),
        sa.Column('lab_order_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('medical_document_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('matched_on', sa.String(length=200), nullable=False),
        sa.Column('outcome', sa.String(length=20), nullable=False),
        sa.Column('verified_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('resolution_note', sa.Unicode(length=500), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(subject_type = 'lab_order' AND lab_order_id IS NOT NULL AND medical_document_id IS NULL) OR (subject_type = 'medical_document' AND medical_document_id IS NOT NULL AND lab_order_id IS NULL)", name='CK_patient_identity_verifications_typed'),
        sa.CheckConstraint("outcome IN ('matched','mismatch','quarantined','resolved')", name='CK_patient_identity_verifications_outcome'),
        sa.CheckConstraint("subject_type IN ('lab_order','medical_document')", name='CK_patient_identity_verifications_subject'),
        sa.ForeignKeyConstraint(['lab_order_id'], ['lab_orders.id'], name='FK_patient_identity_verifications_lab_order'),
        sa.ForeignKeyConstraint(['medical_document_id'], ['medical_documents.id'], name='FK_patient_identity_verifications_document'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_identity_verifications_patient'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_patient_identity_verifications_provider'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_patient_identity_verifications_provider', 'patient_identity_verifications', ['provider_id', 'outcome', 'created_at'], unique=False)

    if "report_reviews" not in existing:
        op.create_table('report_reviews',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('revision_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('reviewer_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('reviewer_membership_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('action', sa.String(length=20), nullable=False),
        sa.Column('comment', sa.Unicode(length=1000), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("action <> 'reject' OR (comment IS NOT NULL AND LEN(LTRIM(RTRIM(comment))) > 0)", name='CK_report_reviews_reject_comment'),
        sa.CheckConstraint("action IN ('submit','approve','reject','release','amend')", name='CK_report_reviews_action'),
        sa.ForeignKeyConstraint(['reviewer_membership_id', 'reviewer_user_id', 'provider_id'], ['provider_memberships.id', 'provider_memberships.user_id', 'provider_memberships.provider_id'], name='FK_report_reviews_reviewer'),
        sa.ForeignKeyConstraint(['revision_id', 'diagnostic_report_id'], ['report_revisions.id', 'report_revisions.diagnostic_report_id'], name='FK_report_reviews_revision'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_report_reviews_report', 'report_reviews', ['diagnostic_report_id', 'created_at'], unique=False)


    # ---- lab_reports: AI output vs human entry, optional attachment, link to the lab order.
    # SQL Server refuses ALTER COLUMN while a constraint depends on the column (error 5074), so the
    # unique constraint AND the foreign key are dropped first; the FK is re-created unchanged below.
    _drop_constraint("lab_reports", "UQ_lab_reports_diagnostic_attachment", "unique")
    _drop_constraint("lab_reports", "FK_lab_reports_diagnostic_attachment", "foreignkey")
    op.alter_column("lab_reports", "diagnostic_attachment_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=True)
    if _offline() or not _object_exists("FK_lab_reports_diagnostic_attachment"):
        op.create_foreign_key(
            "FK_lab_reports_diagnostic_attachment", "lab_reports", "diagnostic_attachments", ["diagnostic_attachment_id"], ["id"]
        )
    if _offline() or not _object_exists("UX_lab_reports_diagnostic_attachment"):
        op.create_index(
            "UX_lab_reports_diagnostic_attachment", "lab_reports", ["diagnostic_attachment_id"], unique=True,
            mssql_where=sa.text("diagnostic_attachment_id IS NOT NULL"),
        )
    _add_column("lab_reports", sa.Column("source", sa.String(length=20), server_default=sa.text("'ai_extraction'"), nullable=False))
    _add_column("lab_reports", sa.Column("lab_order_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("lab_reports", sa.Column("entered_by_user_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _create_check("lab_reports", "CK_lab_reports_source", "source IN ('ai_extraction','manual_entry')")
    _create_check(
        "lab_reports", "CK_lab_reports_ai_attachment", "source <> 'ai_extraction' OR diagnostic_attachment_id IS NOT NULL"
    )
    if _offline() or not _object_exists("FK_lab_reports_lab_order"):
        op.create_foreign_key(
            "FK_lab_reports_lab_order", "lab_reports", "lab_orders",
            ["lab_order_id", "provider_id", "patient_id"], ["id", "performing_provider_id", "patient_id"],
        )

    # ---- released and superseded revisions are immutable (database-level guarantee).
    op.execute(
        """
        CREATE OR ALTER TRIGGER dbo.TR_report_revisions_protect_released
        ON dbo.report_revisions
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            IF EXISTS (
                SELECT 1
                FROM deleted d
                LEFT JOIN inserted i ON i.id = d.id
                WHERE d.status IN ('released', 'superseded')
                  AND (   i.id IS NULL
                       OR i.content_json <> d.content_json
                       OR i.content_sha256 <> d.content_sha256
                       OR ISNULL(CONVERT(NVARCHAR(36), i.lab_report_id), N'') <> ISNULL(CONVERT(NVARCHAR(36), d.lab_report_id), N'')
                       OR i.revision_no <> d.revision_no
                       OR i.diagnostic_report_id <> d.diagnostic_report_id
                       OR i.released_at <> d.released_at
                       OR i.released_by_user_id <> d.released_by_user_id
                       OR NOT (i.status = d.status OR (d.status = 'released' AND i.status = 'superseded')))
            )
            BEGIN
                RAISERROR(N'Released report revisions cannot be changed or deleted. Amend the report instead.', 16, 1);
                ROLLBACK TRANSACTION;
            END
        END
        """
    )


def downgrade() -> None:

    op.execute("DROP TRIGGER IF EXISTS dbo.TR_report_revisions_protect_released")
    _refuse_if(
        "SELECT 1 FROM lab_reports WHERE diagnostic_attachment_id IS NULL",
        "Downgrade refused: manually entered lab reports exist (no attachment); the old schema cannot hold them.",
    )
    _drop_constraint("lab_reports", "FK_lab_reports_lab_order", "foreignkey")
    _drop_constraint("lab_reports", "CK_lab_reports_source", "check")
    _drop_constraint("lab_reports", "CK_lab_reports_ai_attachment", "check")
    for name in ("source", "lab_order_id", "entered_by_user_id"):
        _drop_column("lab_reports", name)
    _drop_index("lab_reports", "UX_lab_reports_diagnostic_attachment")
    _drop_constraint("lab_reports", "FK_lab_reports_diagnostic_attachment", "foreignkey")
    op.alter_column("lab_reports", "diagnostic_attachment_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=False)
    op.create_foreign_key(
        "FK_lab_reports_diagnostic_attachment", "lab_reports", "diagnostic_attachments", ["diagnostic_attachment_id"], ["id"]
    )
    op.create_unique_constraint("UQ_lab_reports_diagnostic_attachment", "lab_reports", ["diagnostic_attachment_id"])
    _drop_tables(NEW_TABLES_DROP_ORDER)
