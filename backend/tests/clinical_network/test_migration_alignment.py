"""The P0.1..P1 migrations create exactly what the ORM models declare (no database involved).

Each migration's upgrade() runs inside an Alembic *offline* MigrationContext for the SQL
Server dialect. The Table/Column/Index objects it emits are captured and compared with
Base.metadata: column names, SQL Server types, nullability, foreign keys, CHECK and UNIQUE
constraints, indexes (uniqueness and filters). The seeded RBAC catalog and notification
templates must match their runtime modules. Rendering T-SQL is not executing it: SQL Server
execution is tests/sqlserver/ (NOT EXECUTED without an authorized scratch database).
"""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy.dialects import mssql

import app.models  # noqa: F401  (registers every table)
from app.db.base import Base
from app.security.rbac_catalog import PERMISSIONS, ROLE_PERMISSIONS, ROLES, uid
from app.services.notification_catalog import CHANNELS, TEMPLATES, template_id

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
NEW = [
    "h2c4e6a8b0d1_p01_identity_rbac_sessions_consent_grants.py",
    "i3d5f7b9c1e2_p02_clinical_orders_and_referrals.py",
    "j4e6a8c0d2f3_p03_diagnostic_report_release.py",
    "k5f7b9d1e3a4_p04_patient_record_and_notifications.py",
    "m6a8c0e2f4b5_p05_clinical_depth_and_soap.py",
    "n7b9d1f3a5c6_p1_interoperability_compliance_operations.py",
    "p9d1f3b5c7e8_blueprint_agent_execution_logs.py",
]
DIALECT = mssql.dialect()


def _load(name):
    spec = importlib.util.spec_from_file_location(name[:-3], VERSIONS / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def captured():
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="mssql", opts={"as_sql": True, "output_buffer": buffer})
    tables, columns, indexes, constraints = {}, {}, {}, {}
    impl = context.impl
    original_create_table, original_add_column = impl.create_table, impl.add_column
    original_create_index, original_add_constraint = impl.create_index, impl.add_constraint

    def create_table(table, **kw):
        tables[table.name] = table
        return original_create_table(table, **kw)

    def add_column(table_name, column, **kw):
        columns.setdefault(table_name, {})[column.name] = column
        return original_add_column(table_name, column, **kw)

    def create_index(index, **kw):
        indexes[index.name] = index
        return original_create_index(index, **kw)

    def add_constraint(const, **kw):
        constraints[const.name] = const
        return original_add_constraint(const, **kw)

    impl.create_table, impl.add_column, impl.create_index, impl.add_constraint = create_table, add_column, create_index, add_constraint
    with Operations.context(context):
        for name in NEW:
            _load(name).upgrade()
    return {"tables": tables, "columns": columns, "indexes": indexes, "constraints": constraints, "sql": buffer.getvalue()}


def _type(column) -> str:
    return column.type.compile(dialect=DIALECT).replace("NTEXT", "NVARCHAR(max)").replace("IMAGE", "VARBINARY(max)")


def _fks(table):
    return {fk.name: ([e.parent.name for e in fk.elements], [e.target_fullname for e in fk.elements]) for fk in table.foreign_key_constraints}


def _named(table, kind):
    return {c.name for c in table.constraints if type(c).__name__ == kind}


def test_chain_is_linear_with_one_head():
    revisions = {}
    for path in VERSIONS.glob("*.py"):
        module = _load(path.name)
        revisions[module.revision] = module.down_revision
    heads = set(revisions) - set(revisions.values())
    assert heads == {"p9d1f3b5c7e8"}  # blueprint agent_execution_logs on top of the closure revision
    assert [revisions[r] for r in ("h2c4e6a8b0d1", "i3d5f7b9c1e2", "j4e6a8c0d2f3", "k5f7b9d1e3a4", "m6a8c0e2f4b5", "n7b9d1f3a5c6", "o8c0e2a4b6d7")] == [
        "g1b7d4c9e2a8", "h2c4e6a8b0d1", "i3d5f7b9c1e2", "j4e6a8c0d2f3", "k5f7b9d1e3a4", "m6a8c0e2f4b5", "n7b9d1f3a5c6"]


def test_every_new_table_matches_its_model(captured):
    created = captured["tables"]
    assert len(created) == 73  # 47 pre-existing mapped tables + 73 new = 120 (72 + agent_execution_logs)
    for name, table in created.items():
        model = Base.metadata.tables[name]
        assert [c.name for c in table.columns] == [c.name for c in model.columns], name
        for column in model.columns:
            made = table.columns[column.name]
            assert _type(made) == _type(column), (name, column.name)
            assert made.nullable == column.nullable, (name, column.name)
            assert made.primary_key == column.primary_key, (name, column.name)
        model_fks = _fks(model)
        if name == "medical_documents":  # added by P0.4 once service_events exists
            assert "FK_medical_documents_service_event" in captured["constraints"]
            model_fks.pop("FK_medical_documents_service_event")
        assert _fks(table) == model_fks, name
        assert _named(table, "CheckConstraint") == _named(model, "CheckConstraint"), name
        assert _named(table, "UniqueConstraint") == _named(model, "UniqueConstraint"), name
        for index in model.indexes:
            made = captured["indexes"][index.name]
            assert made.unique == index.unique and [c.name for c in made.columns] == [c.name for c in index.columns], index.name
            assert str(made.dialect_options["mssql"]["where"]) == str(index.dialect_options["mssql"]["where"]), index.name


def test_columns_added_to_existing_tables_match_models(captured):
    added = captured["columns"]
    expected_tables = {
        "providers", "provider_status_history", "provider_relationships", "patient_consents", "patient_access_grants",
        "staff_audit_logs", "services", "lab_reports", "clinical_notes", "patient_conditions", "patient_allergies", "patient_medications",
    }
    assert set(added) == expected_tables
    for table, cols in added.items():
        model = Base.metadata.tables[table]
        for name, column in cols.items():
            assert _type(column) == _type(model.columns[name]), (table, name)
            assert column.nullable == model.columns[name].nullable, (table, name)
    # And every model column on those tables exists after the chain (old columns + added ones).
    for table in expected_tables:
        assert set(added[table]) <= {c.name for c in Base.metadata.tables[table].columns}


def test_new_constraints_and_indexes_on_existing_tables(captured):
    sql = captured["sql"]
    for name in (
        "CK_providers_lifecycle_status", "UQ_provider_relationships_id_source_target", "FK_patient_access_grants_consent",
        "UX_lab_reports_diagnostic_attachment", "FK_lab_reports_lab_order", "IX_ehr_encounters_patient_provider_started",
        "TR_report_revisions_protect_released", "TR_record_release_events_append_only", "TR_clinical_note_versions_append_only",
        "TR_staff_audit_logs_append_only", "CK_clinical_notes_released",
    ):
        assert name in sql, name
    assert "ALTER TABLE staff_audit_logs ALTER COLUMN user_id UNIQUEIDENTIFIER NULL" in sql
    assert "NTEXT" not in sql and " IMAGE" not in sql  # triggers cannot read NTEXT/IMAGE in inserted/deleted


def test_gap_analysis_4_9_constraints_are_present():
    tables = Base.metadata.tables
    assert "UQ_lab_orders_provider_accession" in _named(tables["lab_orders"], "UniqueConstraint")
    assert any(i.name == "UX_lab_orders_provider_external_accession" and i.unique for i in tables["lab_orders"].indexes)
    assert "UQ_notification_jobs_dedupe_key" in _named(tables["notification_jobs"], "UniqueConstraint")
    assert "UQ_inbox_events_consumer_event" in _named(tables["inbox_events"], "UniqueConstraint")
    assert any(i.name == "IX_diagnostic_reports_patient_released" for i in tables["diagnostic_reports"].indexes)
    assert any(i.name == "IX_referrals_destination_status" for i in tables["referrals"].indexes)
    assert any([c.name for c in i.columns] == ["patient_id", "provider_id", "started_at"] for i in tables["ehr_encounters"].indexes)
    assert "UQ_patient_record_index_entry" in _named(tables["patient_record_index"], "UniqueConstraint")


def test_seed_data_matches_runtime_catalogs():
    p01 = (VERSIONS / NEW[0]).read_text(encoding="utf-8")
    for code, _, _ in ROLES:
        assert str(uid("role:" + code)) in p01
    for code in PERMISSIONS:
        assert str(uid("perm:" + code)) in p01
    for role, perms in ROLE_PERMISSIONS.items():
        for perm in perms:
            assert str(uid(f"rp:{role}:{perm}")) in p01
    p04 = (VERSIONS / NEW[3]).read_text(encoding="utf-8")
    for code, _, locale, _, body in TEMPLATES:
        assert body in p04
        for channel in CHANNELS:
            assert str(template_id(code, channel, locale)) in p04
