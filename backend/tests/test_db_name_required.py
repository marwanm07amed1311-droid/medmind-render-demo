"""DB_NAME has no implicit default, and a missing or unusable value stops before any connection."""

import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core import config
from app.core.config import DatabaseNameConfigError, Settings
from app.core.db_target import UnsafeDatabaseTargetError, ensure_safe_database_target
from tests.test_staging_safety import _preflight, _valid_auth_env, clean_env, no_database  # noqa: F401  fixtures

BACKEND = Path(__file__).resolve().parents[1]
PRODUCTION = "MedMind_Booking_DB"


def _settings(monkeypatch, **environ):
    monkeypatch.delenv("DB_NAME", raising=False)
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_the_setting_has_no_default():
    assert Settings.model_fields["db_name"].default is None


def test_the_configuration_source_names_no_production_database():
    assert PRODUCTION not in inspect.getsource(config)


def test_missing_db_name_is_refused(monkeypatch):
    settings = _settings(monkeypatch)

    assert settings.db_name is None
    with pytest.raises(DatabaseNameConfigError, match="must be set explicitly"):
        settings.database_url


@pytest.mark.parametrize("value", ["", " ", "   ", "\t", "\n"], ids=["empty", "space", "spaces", "tab", "newline"])
def test_blank_db_name_is_refused(monkeypatch, value):
    settings = _settings(monkeypatch, DB_NAME=value)

    with pytest.raises(DatabaseNameConfigError, match="must be set explicitly"):
        settings.database_url


@pytest.mark.parametrize(
    "value",
    ["Audit;DATABASE=MedMind_Booking_DB", "a=b", "{name}", "name}"],
    ids=["second-database-key", "equals", "braces", "closing-brace"],
)
def test_ambiguous_db_name_is_refused_without_echoing_it(monkeypatch, value):
    settings = _settings(monkeypatch, DB_NAME=value)

    with pytest.raises(DatabaseNameConfigError) as caught:
        settings.database_url

    assert value not in str(caught.value)


def test_the_template_placeholder_is_refused(monkeypatch):
    settings = _settings(monkeypatch, DB_NAME="<set-the-approved-database-name>")

    with pytest.raises(DatabaseNameConfigError, match="placeholder"):
        settings.database_url


def test_nothing_falls_back_to_another_database(monkeypatch):
    settings = _settings(monkeypatch)

    with pytest.raises(DatabaseNameConfigError) as caught:
        settings.required_db_name

    assert PRODUCTION not in str(caught.value)


@pytest.mark.parametrize("value", ["Any_Explicit_Database", "MedMind_Audit_Final2", PRODUCTION])
def test_an_explicit_name_is_accepted_and_used_exactly(monkeypatch, value):
    settings = _settings(monkeypatch, DB_NAME=value)

    assert settings.required_db_name == value
    assert f"DATABASE={value};" in make_url(settings.database_url).query["odbc_connect"]


def test_surrounding_whitespace_is_trimmed(monkeypatch):
    settings = _settings(monkeypatch, DB_NAME="  Explicit_Name  ")

    assert "DATABASE=Explicit_Name;" in make_url(settings.database_url).query["odbc_connect"]


# ------------------------------------------------------------ existing staging behavior


def test_staging_guard_still_refuses_a_missing_name(monkeypatch):
    settings = _settings(monkeypatch, APP_ENV="staging")

    with pytest.raises(UnsafeDatabaseTargetError, match="set explicitly"):
        ensure_safe_database_target(settings)


@pytest.mark.parametrize("value", [PRODUCTION, PRODUCTION.lower(), f" {PRODUCTION} "])
def test_staging_guard_still_refuses_the_production_name(monkeypatch, value):
    settings = _settings(monkeypatch, APP_ENV="staging", DB_NAME=value)

    with pytest.raises(UnsafeDatabaseTargetError, match="production database"):
        ensure_safe_database_target(settings)


def test_the_guard_handles_an_explicit_none(monkeypatch):
    monkeypatch.delenv("DB_NAME", raising=False)
    monkeypatch.setenv("APP_ENV", "staging")

    with pytest.raises(UnsafeDatabaseTargetError, match="non-empty"):
        ensure_safe_database_target(Settings(_env_file=None, db_name=None))


# ------------------------------------------------------------ preflight


@pytest.mark.parametrize(
    "env",
    [{"DB_NAME": None}, {"DB_NAME": ""}, {"DB_NAME": "   "}, {"DB_NAME": "<set-the-approved-database-name>"}, {"DB_NAME": "a;b"}],
    ids=["missing", "empty", "blank", "placeholder", "ambiguous"],
)
def test_preflight_fails_outside_staging(clean_env, no_database, env):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(APP_ENV="development", **env))

    assert report.failed
    assert "FAIL  DB_NAME" in output


def test_preflight_passes_an_explicit_name_outside_staging(clean_env, no_database):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(APP_ENV="development", DB_NAME="Explicit_Test_Database"))

    assert "FAIL  DB_NAME" not in output
    assert not report.failed


def test_preflight_reports_a_missing_name_without_a_default(clean_env, no_database):  # noqa: F811
    _, output = _preflight(**_valid_auth_env(DB_NAME=None))

    assert "DB_NAME: (not set)" in output
    assert "DB_NAME source: not set" in output
    assert PRODUCTION not in output.replace(f"production database {PRODUCTION}", "")


# ------------------------------------------------------------ importing the application


def _import_session(tmp_path, *drop, **extra):
    """Imports app.db.session in a guarded child, from an empty folder with no .env."""
    log = tmp_path / "guard.log"
    env = {key: value for key, value in os.environ.items() if key not in {"DB_NAME", "PYTEST_CURRENT_TEST", *drop}}
    env.update(extra)
    env["MEDMIND_GUARD_LOG"] = str(log)
    script = "import app.db.session as s\nprint('ENGINE_CREATED', s.engine.dialect.name)\n"
    run = subprocess.run([sys.executable, "-B", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=180)
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return run, rows


@pytest.mark.parametrize("extra", [{}, {"DB_NAME": ""}, {"DB_NAME": "   "}], ids=["missing", "empty", "blank"])
def test_the_application_stops_at_import_before_any_connection(tmp_path, extra):
    run, rows = _import_session(tmp_path, **extra)

    assert run.returncode != 0
    assert "DatabaseNameConfigError" in run.stderr
    assert "must be set explicitly" in run.stderr
    assert "ENGINE_CREATED" not in run.stdout
    assert rows == []  # no database driver, port or network attempt reached the guard


def test_the_application_imports_with_an_explicit_name_and_does_not_connect(tmp_path):
    run, rows = _import_session(tmp_path, DB_NAME="Explicit_Test_Database")

    assert run.returncode == 0, run.stderr[-500:]
    assert "ENGINE_CREATED mssql" in run.stdout
    assert rows == []
