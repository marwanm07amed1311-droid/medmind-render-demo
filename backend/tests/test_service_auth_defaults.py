"""SEC-01: service authentication is enforced by default on the backend and MCP server.

Audit mode needs an explicit APP_ENV=development. No database, no network: services
are recorders, and all tokens are test-only values.
"""

import os
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI

from app.core import preflight
from app.core.config import ServiceAuthModeConfigError, Settings, ensure_safe_service_auth_mode, get_settings
from mcp_server import http_server, server
from mcp_server.auth import MCPUnauthorizedError, authorize_mcp_request
from mcp_server.config import MCPAuthModeConfigError, MCPSettings, ensure_safe_mcp_auth_mode
from tests.test_booking_service_auth import MCP_TOKEN, NATIONAL_ID, WRONG_TOKEN, world  # noqa: F401  fixture
from tests.test_mcp_service_auth import SERVER_TOKEN, _headers
from tests.test_staging_safety import _preflight, _valid_auth_env, clean_env, no_database  # noqa: F401  fixtures

LOOKUP = "/api/v1/patients/lookup"
BODY = {"national_id": NATIONAL_ID}
NOT_DEVELOPMENT = ["production", "staging", "test", "prod", "", "  ", "development-2"]
DEVELOPMENT = ["development", " Development ", "DEVELOPMENT"]


@pytest.fixture
def no_env(monkeypatch):
    for key in ("APP_ENV", "BOOKING_SERVICE_AUTH_MODE", "MCP_AUTH_MODE", "MCP_APP_ENV"):
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def _backend(no_env, **env):
    for key, value in env.items():
        no_env.setenv(key, value)
    return Settings(_env_file=None)


def _mcp(**values):
    return MCPSettings(_env_file=None, **values)


# ============================================================ backend: settings


def test_the_backend_defaults_to_enforce(no_env):
    assert _backend(no_env).booking_service_auth_mode == "enforce"


@pytest.mark.parametrize("app_env", [*NOT_DEVELOPMENT, *DEVELOPMENT, None])
def test_enforce_starts_in_every_environment(no_env, app_env):
    env = {} if app_env is None else {"APP_ENV": app_env}

    ensure_safe_service_auth_mode(_backend(no_env, **env))


@pytest.mark.parametrize("app_env", DEVELOPMENT)
def test_audit_is_allowed_with_an_explicit_development_environment(no_env, app_env):
    ensure_safe_service_auth_mode(_backend(no_env, BOOKING_SERVICE_AUTH_MODE="audit", APP_ENV=app_env))


@pytest.mark.parametrize("app_env", NOT_DEVELOPMENT)
def test_audit_is_refused_outside_development_without_echoing_the_value(no_env, app_env):
    settings = _backend(no_env, BOOKING_SERVICE_AUTH_MODE="audit", APP_ENV=app_env)

    with pytest.raises(ServiceAuthModeConfigError) as refused:
        ensure_safe_service_auth_mode(settings)

    assert "BOOKING_SERVICE_AUTH_MODE=audit" in str(refused.value)
    if app_env.strip():
        assert app_env not in str(refused.value).replace("development", "")


def test_audit_is_refused_when_app_env_was_never_set(no_env):
    # app_env's own default is "development": that default must not unlock audit mode.
    settings = _backend(no_env, BOOKING_SERVICE_AUTH_MODE="audit")

    assert settings.app_env == "development"
    with pytest.raises(ServiceAuthModeConfigError):
        ensure_safe_service_auth_mode(settings)


@pytest.mark.parametrize("value", [" AUDIT ", "audit"])
def test_every_spelling_of_audit_is_refused(no_env, value):
    with pytest.raises(ServiceAuthModeConfigError):
        ensure_safe_service_auth_mode(_backend(no_env, BOOKING_SERVICE_AUTH_MODE=value, APP_ENV="production"))


def test_a_dotenv_file_counts_as_explicit(no_env, tmp_path):
    path = tmp_path / "settings.env"
    path.write_text("APP_ENV=development\nBOOKING_SERVICE_AUTH_MODE=audit\n", encoding="utf-8")

    ensure_safe_service_auth_mode(Settings(_env_file=path))


def test_the_process_environment_beats_a_dotenv_development_value(no_env, tmp_path):
    path = tmp_path / "settings.env"
    path.write_text("APP_ENV=development\nBOOKING_SERVICE_AUTH_MODE=audit\n", encoding="utf-8")
    no_env.setenv("APP_ENV", "production")

    with pytest.raises(ServiceAuthModeConfigError):
        ensure_safe_service_auth_mode(Settings(_env_file=path))


# ============================================================ backend: startup


class _Reached(Exception):
    pass


def _startup(monkeypatch, settings):
    import app.main as backend_main

    called = []

    def first_step():
        called.append("embedding")
        raise _Reached()

    monkeypatch.setattr(backend_main, "settings", settings)
    monkeypatch.setattr(backend_main, "load_dotenv", lambda **kwargs: called.append("load_dotenv"))
    monkeypatch.setattr(backend_main, "get_embedding_model", first_step)
    monkeypatch.setattr(backend_main, "warm_db_pool", lambda: called.append("warm_db_pool"))
    return backend_main, called


@pytest.mark.asyncio
@pytest.mark.parametrize("app_env", ["production", "staging", "test"])
async def test_startup_refuses_audit_before_any_other_step(no_env, app_env):
    backend_main, called = _startup(no_env, _backend(no_env, BOOKING_SERVICE_AUTH_MODE="audit", APP_ENV=app_env))

    with pytest.raises(ServiceAuthModeConfigError):
        async with backend_main.lifespan(FastAPI()):
            pass

    assert called == []  # no .env load, no model, no database connection


@pytest.mark.asyncio
async def test_startup_refuses_audit_when_app_env_was_never_set(no_env):
    backend_main, called = _startup(no_env, _backend(no_env, BOOKING_SERVICE_AUTH_MODE="audit"))

    with pytest.raises(ServiceAuthModeConfigError):
        async with backend_main.lifespan(FastAPI()):
            pass

    assert called == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "env",
    [{}, {"APP_ENV": "production"}, {"BOOKING_SERVICE_AUTH_MODE": "enforce", "APP_ENV": "production"}, {"BOOKING_SERVICE_AUTH_MODE": "audit", "APP_ENV": "development"}],
    ids=["default", "production-default", "production-enforce", "development-audit"],
)
async def test_startup_continues_past_the_check_when_allowed(no_env, env):
    backend_main, called = _startup(no_env, _backend(no_env, **env))

    with pytest.raises(_Reached):
        async with backend_main.lifespan(FastAPI()):
            pass

    assert called[-1] == "embedding" and "warm_db_pool" not in called


# ============================================================ backend: POST /api/v1/patients/lookup


def _default_config(world, monkeypatch, **env):  # noqa: F811
    monkeypatch.delenv("BOOKING_SERVICE_AUTH_MODE", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setattr(Settings, "model_config", {**Settings.model_config, "env_file": None})
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return world


def test_the_default_rejects_a_missing_token_with_401(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch)

    response = client.call("post", LOOKUP, BODY)

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_REQUIRED"
    assert client.lookups == [] and client.service.calls == []


def test_the_default_answers_503_when_credentials_are_not_configured(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch)
    monkeypatch.delenv("MEDMIND_SERVICE_CREDENTIALS")
    get_settings.cache_clear()

    response = client.call("post", LOOKUP, BODY)

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_NOT_CONFIGURED"
    assert client.lookups == [] and client.service.calls == []


@pytest.mark.parametrize("token", [WRONG_TOKEN, ""])
def test_the_default_rejects_an_invalid_token(world, monkeypatch, token):  # noqa: F811
    client = _default_config(world, monkeypatch)

    assert client.call("post", LOOKUP, BODY, token=token).status_code == 401
    assert client.lookups == [] and client.service.calls == []


def test_the_default_serves_a_valid_token(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch)

    assert client.call("post", LOOKUP, BODY, token=MCP_TOKEN).status_code == 418  # reached the service
    assert client.lookups == ["clinic-001"]


@pytest.mark.parametrize("env", [{"APP_ENV": "production"}, {"APP_ENV": "staging"}, {}], ids=["production", "staging", "unset"])
def test_audit_outside_development_still_rejects_if_startup_was_bypassed(world, monkeypatch, env):  # noqa: F811
    # The routes run here without the lifespan, as with uvicorn --lifespan off.
    client = _default_config(world, monkeypatch, BOOKING_SERVICE_AUTH_MODE="audit", **env)

    response = client.call("post", LOOKUP, BODY)

    assert response.status_code == 401
    assert client.lookups == [] and client.service.calls == []


def test_audit_in_development_serves_a_missing_token(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch, BOOKING_SERVICE_AUTH_MODE="audit", APP_ENV="development")

    assert client.call("post", LOOKUP, BODY).status_code == 418


def test_audit_in_development_still_rejects_a_wrong_token(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch, BOOKING_SERVICE_AUTH_MODE="audit", APP_ENV="development")

    assert client.call("post", LOOKUP, BODY, token=WRONG_TOKEN).status_code == 401


# ============================================================ backend: POST /api/v1/patients


PATIENTS = "/api/v1/patients"  # the same handler as /patients/resolve
PATIENT_BODY = {"national_id": NATIONAL_ID, "patient_name": "Test Patient", "phone": "+201000000000", "channel": "voice"}


def test_post_patients_rejects_a_missing_token_before_the_route_runs(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch)

    response = client.call("post", PATIENTS, PATIENT_BODY)

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_REQUIRED"
    assert client.lookups == [] and client.service.calls == []


def test_post_patients_rejects_a_wrong_token_before_the_route_runs(world, monkeypatch):  # noqa: F811
    client = _default_config(world, monkeypatch)

    response = client.call("post", PATIENTS, PATIENT_BODY, token=WRONG_TOKEN)

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_INVALID"
    assert client.lookups == [] and client.service.calls == []


def test_post_patients_reaches_the_service_with_a_valid_token(world, monkeypatch):  # noqa: F811
    # Control: the two rejections above come from authentication, not a broken route or body.
    client = _default_config(world, monkeypatch)

    assert client.call("post", PATIENTS, PATIENT_BODY, token=MCP_TOKEN).status_code == 418  # reached the service
    assert client.lookups == ["clinic-001"] and len(client.service.calls) == 1


# ============================================================ MCP: settings and requests


def test_mcp_defaults_to_enforce(no_env):
    assert _mcp().auth_mode == "enforce"


def test_mcp_refuses_a_missing_token_by_default(no_env):
    with pytest.raises(MCPUnauthorizedError):
        authorize_mcp_request(_headers(), settings=_mcp(server_token=SERVER_TOKEN))


def test_mcp_refuses_every_call_by_default_when_no_token_is_configured(no_env):
    for token in (None, SERVER_TOKEN):
        with pytest.raises(MCPUnauthorizedError):
            authorize_mcp_request(_headers(token), settings=_mcp())


@pytest.mark.parametrize("token", ["wrong-token-0123456789abcdef0123456789", ""])
def test_mcp_refuses_an_invalid_token_by_default(no_env, token):
    with pytest.raises(MCPUnauthorizedError):
        authorize_mcp_request(_headers(token), settings=_mcp(server_token=SERVER_TOKEN))


def test_mcp_accepts_the_configured_token_by_default(no_env):
    assert authorize_mcp_request(_headers(SERVER_TOKEN), settings=_mcp(server_token=SERVER_TOKEN)) is None


@pytest.mark.parametrize("app_env", DEVELOPMENT)
def test_mcp_audit_is_allowed_with_an_explicit_development_environment(no_env, app_env):
    no_env.setenv("APP_ENV", app_env)
    settings = _mcp(auth_mode="audit", server_token=SERVER_TOKEN)

    ensure_safe_mcp_auth_mode(settings)
    assert authorize_mcp_request(_headers(), settings=settings) is None


@pytest.mark.parametrize("app_env", [*NOT_DEVELOPMENT, None])
def test_mcp_audit_is_refused_outside_development_at_startup_and_per_request(no_env, app_env):
    if app_env is not None:
        no_env.setenv("APP_ENV", app_env)
    settings = _mcp(auth_mode="audit", server_token=SERVER_TOKEN)

    with pytest.raises(MCPAuthModeConfigError, match="MCP_AUTH_MODE=audit"):
        ensure_safe_mcp_auth_mode(settings)
    with pytest.raises(MCPUnauthorizedError):
        authorize_mcp_request(_headers(), settings=settings)


def test_a_prefixed_app_env_cannot_unlock_mcp_audit(no_env):
    no_env.setenv("MCP_APP_ENV", "development")

    with pytest.raises(MCPAuthModeConfigError):
        ensure_safe_mcp_auth_mode(_mcp(auth_mode="audit"))


def test_mcp_reads_app_env_from_its_dotenv_file(no_env, tmp_path):
    path = tmp_path / "settings.env"
    path.write_text("APP_ENV=development\nMCP_AUTH_MODE=audit\n", encoding="utf-8")

    ensure_safe_mcp_auth_mode(MCPSettings(_env_file=path))


@pytest.mark.parametrize("app_env", [*NOT_DEVELOPMENT, *DEVELOPMENT])
def test_mcp_enforce_starts_in_every_environment(no_env, app_env):
    no_env.setenv("APP_ENV", app_env)

    ensure_safe_mcp_auth_mode(_mcp())


# ============================================================ MCP: startup


@pytest.fixture
def mcp_start(no_env):
    run = []
    no_env.setattr(server.mcp, "run", lambda **kwargs: run.append(kwargs))

    def use(settings):
        no_env.setattr(server, "get_mcp_settings", lambda: settings)

    return use, run


def test_the_server_does_not_start_with_audit_outside_development(mcp_start):
    use, run = mcp_start
    use(_mcp(auth_mode="audit", app_env="production"))

    with pytest.raises(MCPAuthModeConfigError):
        server.main()

    assert run == []


def test_the_http_entry_point_uses_the_same_check():
    assert http_server.main is server.main


@pytest.mark.parametrize(
    "values",
    [{}, {"app_env": "production"}, {"auth_mode": "audit", "app_env": "development"}],
    ids=["default", "production-default", "development-audit"],
)
def test_the_server_starts_when_allowed(mcp_start, values):
    use, run = mcp_start
    use(_mcp(**values))

    server.main()

    assert run == [{"transport": "streamable-http"}]


@pytest.mark.asyncio
async def test_the_session_lifespan_also_refuses_before_the_backend_client_starts(no_env):
    start = AsyncMock()
    no_env.setattr(server.backend_client, "start", start)
    no_env.setattr(server, "get_mcp_settings", lambda: _mcp(auth_mode="audit", app_env="production"))

    with pytest.raises(MCPAuthModeConfigError):
        async with server.mcp_lifespan(server.mcp):
            pass

    start.assert_not_called()


# ============================================================ the agent agrees with the server


def test_the_agent_defaults_to_enforce_and_needs_a_token(no_env):
    from medmind.mcp_config import _mcp_auth_mode, _mcp_request_headers

    no_env.delenv("MCP_SERVER_TOKEN", raising=False)

    assert _mcp_auth_mode() == "enforce" == _mcp().auth_mode
    with pytest.raises(RuntimeError, match="MCP_SERVER_TOKEN"):
        _mcp_request_headers("clinic-001")


# ============================================================ preflight agrees with startup


@pytest.mark.parametrize("env", [{"APP_ENV": "production"}, {"APP_ENV": "staging"}, {}], ids=["production", "staging", "unset"])
def test_preflight_fails_backend_audit_outside_development(clean_env, no_database, env):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(BOOKING_SERVICE_AUTH_MODE="audit", **env))

    assert report.failed
    assert "FAIL  BOOKING_SERVICE_AUTH_MODE: audit is allowed only with APP_ENV=development" in output


@pytest.mark.parametrize("env", [{"APP_ENV": "production"}, {"APP_ENV": "staging"}, {}], ids=["production", "staging", "unset"])
def test_preflight_fails_mcp_audit_outside_development(clean_env, no_database, env):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(MCP_AUTH_MODE="audit", **env))

    assert report.failed
    assert "FAIL  MCP_AUTH_MODE (MCP server): audit is allowed only with APP_ENV=development" in output


def test_preflight_only_warns_about_audit_in_development(clean_env, no_database):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(BOOKING_SERVICE_AUTH_MODE="audit", MCP_AUTH_MODE="audit", APP_ENV="development"))

    assert not report.failed
    assert "WARN  BOOKING_SERVICE_AUTH_MODE: audit" in output
    assert "FAIL" not in output


def test_preflight_reports_enforce_by_default(clean_env, no_database):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(BOOKING_SERVICE_AUTH_MODE=None, MCP_AUTH_MODE=None))

    assert not report.failed
    assert "OK    BOOKING_SERVICE_AUTH_MODE: enforce" in output
    assert "OK    MCP_AUTH_MODE (MCP server): enforce" in output
    assert "OK    MCP_AUTH_MODE (agent): enforce" in output


# ============================================================ the environment example


def _example():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env.example")
    with open(path, encoding="utf-8") as handle:
        rows = [line.strip().split("=", 1) for line in handle if "=" in line and not line.startswith("#")]
    return dict(rows)


def test_the_example_uses_enforce_for_both_services():
    values = _example()

    assert values["BOOKING_SERVICE_AUTH_MODE"] == "enforce"
    assert values["MCP_AUTH_MODE"] == "enforce"


def test_the_example_still_holds_no_token_values():
    values = _example()

    for key in ("MCP_SERVER_TOKEN", "MCP_BACKEND_SERVICE_TOKEN", "MEDMIND_SERVICE_CREDENTIALS", "MEDMIND_SERVICE_TOKEN"):
        assert values[key].startswith("<set-") and values[key].endswith(">"), key


def _mcp_template():
    return os.path.join(os.path.dirname(server.__file__), ".env.example")


def test_the_mcp_template_loads_as_enforce_and_its_placeholder_opens_nothing(no_env):
    settings = MCPSettings(_env_file=_mcp_template())

    assert settings.auth_mode == "enforce" and settings.app_env is None
    assert settings.server_token.get_secret_value() == "<set-MCP_SERVER_TOKEN>"
    assert settings.backend_service_token.get_secret_value() == "<set-MCP_BACKEND_SERVICE_TOKEN>"
    ensure_safe_mcp_auth_mode(settings)
    for token in (None, "<set-MCP_SERVER_TOKEN>"):
        with pytest.raises(MCPUnauthorizedError):
            authorize_mcp_request(_headers(token), settings=settings)


def test_the_mcp_template_explains_audit_without_enabling_it():
    with open(_mcp_template(), encoding="utf-8") as handle:
        lines = [line.strip() for line in handle]

    assert "MCP_AUTH_MODE=enforce" in lines and "MCP_AUTH_MODE=audit" not in lines
    assert "APP_ENV=development" not in lines and "# APP_ENV=development" in lines
