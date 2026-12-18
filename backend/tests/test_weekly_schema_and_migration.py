"""The weekly-plan schema: one Alembic head, the migration and the SQL script
create the same ten tables, are safe to re-run, and hold no message text."""

import importlib.util
import io
import re
from pathlib import Path
from types import SimpleNamespace

from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

import app.models  # noqa: F401
from app.db.base import Base

BACKEND = Path(__file__).resolve().parents[1]
SQL_DIR = BACKEND.parent / "Database_latest"
MIGRATION = BACKEND / "migrations" / "versions" / "g1b7d4c9e2a8_add_outbound_calls_consent_conversations.py"

NEW_TABLES = [
    "patient_consents", "patient_communication_preferences", "outbound_calls", "outbound_call_attempts",
    "outbound_call_events", "conversation_sessions", "human_escalations", "provider_status_history",
    "provider_relationships", "booking_attempts",
]


def _migration():
    spec = importlib.util.spec_from_file_location("weekly_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_migration_is_the_single_head_on_top_of_doctor_verification():
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))

    assert script.get_heads() == ["g1b7d4c9e2a8"]
    assert script.get_revision("g1b7d4c9e2a8").down_revision == "c3d9e6a2f8b1"


def test_the_models_register_exactly_the_new_tables():
    assert set(NEW_TABLES) <= set(Base.metadata.tables)


def _render(existing=None):
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="mssql", opts={"as_sql": True, "output_buffer": buffer})
    with Operations.context(context):
        _migration().upgrade()
    return buffer.getvalue()


def test_the_migration_renders_valid_sql_server_ddl_for_all_ten_tables():
    sql = _render()

    assert re.findall(r"CREATE TABLE (\w+)", sql) == NEW_TABLES
    assert "CREATE UNIQUE INDEX uq_outbound_calls_provider_idempotency" in sql
    assert "WHERE idempotency_key IS NOT NULL" in sql
    assert "UNIQUEIDENTIFIER" in sql and "DATETIMEOFFSET" in sql


def test_the_migration_skips_tables_that_already_exist(monkeypatch):
    module = _migration()
    calls = []

    class Recorder:
        def __getattr__(self, name):
            return lambda *args, **kwargs: calls.append((name, args))

        def get_context(self):
            return SimpleNamespace(as_sql=False)

        def get_bind(self):
            return object()

    monkeypatch.setattr(module, "op", Recorder())
    monkeypatch.setattr(module.sa, "inspect", lambda bind: SimpleNamespace(get_table_names=lambda: NEW_TABLES[:6]))

    module.upgrade()

    assert [args[0] for name, args in calls if name == "create_table"] == NEW_TABLES[6:]
    # Indexes of tables that were skipped are not created either.
    assert {args[1] for name, args in calls if name == "create_index"} <= set(NEW_TABLES[6:])


def test_the_downgrade_drops_the_tables_in_reverse_order(monkeypatch):
    module = _migration()
    dropped = []
    monkeypatch.setattr(module, "op", SimpleNamespace(drop_table=dropped.append))

    module.downgrade()

    assert dropped == list(reversed(NEW_TABLES))


def test_the_sql_script_and_its_rollback_cover_the_same_tables():
    script = (SQL_DIR / "09_weekly_plan_tables.sql").read_text(encoding="utf-8")
    rollback = (SQL_DIR / "09b_rollback_weekly_plan_tables.sql").read_text(encoding="utf-8")

    assert re.findall(r"IF OBJECT_ID\(N'dbo\.(\w+)', N'U'\) IS NULL\nBEGIN", script) == NEW_TABLES
    assert re.findall(r"DROP TABLE dbo\.(\w+);", rollback) == list(reversed(NEW_TABLES))
    # Additive only: never alters or drops an existing table.
    assert not re.search(r"\b(ALTER TABLE|DROP TABLE|TRUNCATE|DELETE FROM)\b", script)
    # Every CREATE TABLE sits inside its own IF OBJECT_ID(...) IS NULL guard (first assert),
    # so a second run changes nothing.
    assert script.count("CREATE TABLE") == len(NEW_TABLES)


def test_the_sql_script_matches_what_the_models_generate():
    from sqlalchemy.dialects import mssql
    from sqlalchemy.schema import CreateTable

    script = (SQL_DIR / "09_weekly_plan_tables.sql").read_text(encoding="utf-8")
    for name in NEW_TABLES:
        ddl = str(CreateTable(Base.metadata.tables[name]).compile(dialect=mssql.dialect())).strip()
        assert ddl.replace("'", "''") in script, f"{name} differs from the models; regenerate 09_weekly_plan_tables.sql"


def test_conversation_tables_store_no_message_text_or_raw_session_id():
    columns = {
        column.name
        for table in ("conversation_sessions", "human_escalations")
        for column in Base.metadata.tables[table].columns
    }

    assert not columns & {"content", "message", "transcript", "text", "ai_session_id", "session_id"}
    assert "ai_session_hash" in columns


def test_only_outbound_calls_holds_a_phone_number_and_booking_attempts_has_no_foreign_keys():
    for name in NEW_TABLES:
        has_phone = any("phone" in column.name for column in Base.metadata.tables[name].columns)
        assert has_phone == (name == "outbound_calls"), name

    assert not Base.metadata.tables["booking_attempts"].foreign_keys
