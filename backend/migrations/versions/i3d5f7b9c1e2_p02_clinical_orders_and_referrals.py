"""P0.2 clinical orders: catalog, agreements, service requests, referrals, lab and radiology orders

Revision ID: i3d5f7b9c1e2
Revises: h2c4e6a8b0d1
Create Date: 2026-11-21 10:00:00.000000

Gap analysis 4.1 (provider_service_agreements), 4.6 and Addendum 2 (service_catalog).

Composite foreign keys keep encounter, service request, referral, order and
specimen on the same patient and the right provider. Accession numbers are
unique per performing provider (UQ_lab_orders_provider_accession,
UX_lab_orders_provider_external_accession filtered on NOT NULL) and referrals
are indexed by (destination_provider_id, status) (gap analysis 4.9).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "i3d5f7b9c1e2"
down_revision: Union[str, Sequence[str], None] = "h2c4e6a8b0d1"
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
    "specimens",
    "radiology_studies",
    "lab_order_items",
    "radiology_orders",
    "lab_orders",
    "referrals",
    "service_requests",
    "provider_service_agreement_items",
    "provider_service_agreements",
    "service_catalog"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "service_catalog" not in existing:
        op.create_table('service_catalog',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('name_en', sa.Unicode(length=200), nullable=False),
        sa.Column('name_ar', sa.Unicode(length=200), nullable=False),
        sa.Column('loinc_code', sa.String(length=20), nullable=True),
        sa.Column('modality', sa.String(length=10), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("category IN ('lab_test','radiology_exam','consultation','procedure')", name='CK_service_catalog_category'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='UQ_service_catalog_code')
        )

    if "provider_service_agreements" not in existing:
        op.create_table('provider_service_agreements',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('relationship_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('source_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('target_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('contract_status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('valid_from', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('valid_to', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_by_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('activated_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('activated_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(contract_status IN ('active','suspended','terminated') AND activated_at IS NOT NULL) OR contract_status = 'pending'", name='CK_provider_service_agreements_activated'),
        sa.CheckConstraint("contract_status IN ('pending','active','suspended','terminated')", name='CK_provider_service_agreements_status'),
        sa.CheckConstraint('source_provider_id <> target_provider_id', name='CK_provider_service_agreements_distinct'),
        sa.CheckConstraint('valid_to IS NULL OR valid_to > valid_from', name='CK_provider_service_agreements_validity'),
        sa.ForeignKeyConstraint(['relationship_id', 'source_provider_id', 'target_provider_id'], ['provider_relationships.id', 'provider_relationships.provider_id', 'provider_relationships.related_provider_id'], name='FK_provider_service_agreements_relationship'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_provider_service_agreements_pair', 'provider_service_agreements', ['source_provider_id', 'target_provider_id', 'contract_status'], unique=False)

    if "provider_service_agreement_items" not in existing:
        op.create_table('provider_service_agreement_items',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('agreement_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_catalog_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['agreement_id'], ['provider_service_agreements.id'], name='FK_provider_service_agreement_items_agreement'),
        sa.ForeignKeyConstraint(['service_catalog_id'], ['service_catalog.id'], name='FK_provider_service_agreement_items_service'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('agreement_id', 'service_catalog_id', name='UQ_provider_service_agreement_items_pair')
        )

    if "service_requests" not in existing:
        op.create_table('service_requests',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('requesting_doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_catalog_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('priority', sa.String(length=10), server_default=sa.text("'routine'"), nullable=False),
        sa.Column('clinical_question', sa.Unicode(length=500), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column('requested_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("priority IN ('routine','urgent','stat')", name='CK_service_requests_priority'),
        sa.CheckConstraint("status IN ('active','referred','completed','cancelled')", name='CK_service_requests_status'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_service_requests_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_service_requests_profile'),
        sa.ForeignKeyConstraint(['requesting_doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_service_requests_doctor'),
        sa.ForeignKeyConstraint(['service_catalog_id'], ['service_catalog.id'], name='FK_service_requests_service'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'provider_id', 'patient_id', name='UQ_service_requests_id_provider_patient')
        )
        op.create_index('IX_service_requests_patient', 'service_requests', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "referrals" not in existing:
        op.create_table('referrals',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('service_request_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('source_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('destination_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('relationship_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('agreement_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('consent_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('authorization_reference', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'sent'"), nullable=False),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('accepted_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('accepted_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('rejection_reason', sa.Unicode(length=300), nullable=True),
        sa.Column('completed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status IN ('accepted','completed') AND accepted_at IS NOT NULL) OR status NOT IN ('accepted','completed')", name='CK_referrals_accepted'),
        sa.CheckConstraint("status IN ('sent','accepted','rejected','cancelled','completed')", name='CK_referrals_status'),
        sa.CheckConstraint('source_provider_id <> destination_provider_id', name='CK_referrals_distinct'),
        sa.ForeignKeyConstraint(['agreement_id'], ['provider_service_agreements.id'], name='FK_referrals_agreement'),
        sa.ForeignKeyConstraint(['consent_id'], ['patient_consents.id'], name='FK_referrals_consent'),
        sa.ForeignKeyConstraint(['destination_provider_id'], ['providers.id'], name='FK_referrals_destination'),
        sa.ForeignKeyConstraint(['relationship_id'], ['provider_relationships.id'], name='FK_referrals_relationship'),
        sa.ForeignKeyConstraint(['service_request_id', 'source_provider_id', 'patient_id'], ['service_requests.id', 'service_requests.provider_id', 'service_requests.patient_id'], name='FK_referrals_service_request'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('authorization_reference', name='UQ_referrals_authorization_reference'),
        sa.UniqueConstraint('id', 'destination_provider_id', 'patient_id', name='UQ_referrals_id_destination_patient'),
        sa.UniqueConstraint('service_request_id', 'destination_provider_id', name='UQ_referrals_request_destination')
        )
        op.create_index('IX_referrals_destination_status', 'referrals', ['destination_provider_id', 'status'], unique=False)
        op.create_index('IX_referrals_source', 'referrals', ['source_provider_id', 'created_at'], unique=False)

    if "lab_orders" not in existing:
        op.create_table('lab_orders',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('performing_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('referral_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('accession_no', sa.String(length=40), nullable=False),
        sa.Column('external_accession_no', sa.String(length=64), nullable=True),
        sa.Column('priority', sa.String(length=10), server_default=sa.text("'routine'"), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'received'"), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("priority IN ('routine','urgent','stat')", name='CK_lab_orders_priority'),
        sa.CheckConstraint("status IN ('received','accepted','collected','in_progress','resulted','cancelled')", name='CK_lab_orders_status'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_lab_orders_patient'),
        sa.ForeignKeyConstraint(['performing_provider_id'], ['providers.id'], name='FK_lab_orders_provider'),
        sa.ForeignKeyConstraint(['referral_id', 'performing_provider_id', 'patient_id'], ['referrals.id', 'referrals.destination_provider_id', 'referrals.patient_id'], name='FK_lab_orders_referral'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'performing_provider_id', 'patient_id', name='UQ_lab_orders_id_provider_patient'),
        sa.UniqueConstraint('performing_provider_id', 'accession_no', name='UQ_lab_orders_provider_accession'),
        sa.UniqueConstraint('referral_id', name='UQ_lab_orders_referral')
        )
        op.create_index('IX_lab_orders_provider_status', 'lab_orders', ['performing_provider_id', 'status', 'created_at'], unique=False)
        op.create_index('UX_lab_orders_provider_external_accession', 'lab_orders', ['performing_provider_id', 'external_accession_no'], unique=True, mssql_where=sa.text('external_accession_no IS NOT NULL'), sqlite_where=sa.text('external_accession_no IS NOT NULL'))

    if "radiology_orders" not in existing:
        op.create_table('radiology_orders',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('performing_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('referral_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_catalog_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('accession_uid', sa.String(length=64), nullable=False),
        sa.Column('modality', sa.String(length=10), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'received'"), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('received','accepted','collected','in_progress','resulted','cancelled')", name='CK_radiology_orders_status'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_radiology_orders_patient'),
        sa.ForeignKeyConstraint(['performing_provider_id'], ['providers.id'], name='FK_radiology_orders_provider'),
        sa.ForeignKeyConstraint(['referral_id', 'performing_provider_id', 'patient_id'], ['referrals.id', 'referrals.destination_provider_id', 'referrals.patient_id'], name='FK_radiology_orders_referral'),
        sa.ForeignKeyConstraint(['service_catalog_id'], ['service_catalog.id'], name='FK_radiology_orders_service'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'performing_provider_id', 'patient_id', name='UQ_radiology_orders_id_provider_patient'),
        sa.UniqueConstraint('performing_provider_id', 'accession_uid', name='UQ_radiology_orders_provider_accession'),
        sa.UniqueConstraint('referral_id', name='UQ_radiology_orders_referral')
        )
        op.create_index('IX_radiology_orders_provider_status', 'radiology_orders', ['performing_provider_id', 'status', 'created_at'], unique=False)

    if "lab_order_items" not in existing:
        op.create_table('lab_order_items',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('lab_order_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_catalog_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('pending','resulted','cancelled')", name='CK_lab_order_items_status'),
        sa.ForeignKeyConstraint(['lab_order_id'], ['lab_orders.id'], name='FK_lab_order_items_order'),
        sa.ForeignKeyConstraint(['service_catalog_id'], ['service_catalog.id'], name='FK_lab_order_items_service'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('lab_order_id', 'service_catalog_id', name='UQ_lab_order_items_order_service')
        )

    if "radiology_studies" not in existing:
        op.create_table('radiology_studies',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('radiology_order_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('performing_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('study_instance_uid', sa.String(length=64), nullable=False),
        sa.Column('modality', sa.String(length=10), nullable=False),
        sa.Column('performed_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('storage_reference', sa.String(length=300), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'acquired'"), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('acquired','available','cancelled')", name='CK_radiology_studies_status'),
        sa.ForeignKeyConstraint(['radiology_order_id', 'performing_provider_id', 'patient_id'], ['radiology_orders.id', 'radiology_orders.performing_provider_id', 'radiology_orders.patient_id'], name='FK_radiology_studies_order'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'performing_provider_id', 'patient_id', name='UQ_radiology_studies_id_provider_patient'),
        sa.UniqueConstraint('performing_provider_id', 'study_instance_uid', name='UQ_radiology_studies_uid')
        )

    if "specimens" not in existing:
        op.create_table('specimens',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('lab_order_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('performing_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('specimen_type', sa.String(length=40), nullable=False),
        sa.Column('container_barcode', sa.String(length=64), nullable=True),
        sa.Column('collected_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('collected_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'collected'"), nullable=False),
        sa.Column('rejection_reason', sa.Unicode(length=300), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status <> 'rejected' OR rejection_reason IS NOT NULL", name='CK_specimens_rejection'),
        sa.CheckConstraint("status IN ('collected','received','rejected','consumed')", name='CK_specimens_status'),
        sa.ForeignKeyConstraint(['lab_order_id', 'performing_provider_id', 'patient_id'], ['lab_orders.id', 'lab_orders.performing_provider_id', 'lab_orders.patient_id'], name='FK_specimens_lab_order'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_specimens_order', 'specimens', ['lab_order_id'], unique=False)
        op.create_index('UX_specimens_provider_barcode', 'specimens', ['performing_provider_id', 'container_barcode'], unique=True, mssql_where=sa.text('container_barcode IS NOT NULL'), sqlite_where=sa.text('container_barcode IS NOT NULL'))


    # ---- provider services map to the network service catalog.
    _add_column("services", sa.Column("service_catalog_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    if _offline() or not _object_exists("FK_services_service_catalog"):
        op.create_foreign_key("FK_services_service_catalog", "services", "service_catalog", ["service_catalog_id"], ["id"])


def downgrade() -> None:

    _drop_constraint("services", "FK_services_service_catalog", "foreignkey")
    _drop_column("services", "service_catalog_id")
    _drop_tables(NEW_TABLES_DROP_ORDER)
