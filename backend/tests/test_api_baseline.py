"""API-01: CORS, safe error responses, the validation error shape and request IDs.

Isolated FastAPI apps and stubbed services. No database and no network. All values are test-only.
"""

import importlib
import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field, ValidationError, field_validator
from starlette.middleware.cors import CORSMiddleware

from app.api import dependencies as deps
from app.core.api_baseline import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
    UnexpectedErrorMiddleware,
    current_request_id,
    install_api_baseline,
    resolve_request_id,
    unexpected_exception_handler,
)
from app.core.config import CorsConfigError, Settings, get_settings
from mcp_server.backend_client import BackendClient
from tests.test_staging_safety import _preflight, _valid_auth_env, clean_env, no_database  # noqa: F401  fixtures

ORIGIN = "https://frontend.example.invalid"
OTHER_ORIGIN = "https://attacker.example.invalid"
SECRET = "fake-internal-secret-Server=db01;Pwd=hunter2"
INTERNAL_PATH = "C:\\internal\\path\\module.py"
NATIONAL_ID = "fake-national-id-29001011234567"
PASSWORD = "fake-submitted-password-value"
MCP_TOKEN = "mcp-server-test-token-0123456789abcdef0123"
TENANT = {"X-Tenant-ID": "clinic-001"}
INTERNAL_ERROR_BODY = {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}


class Item(BaseModel):
    national_id: str = Field(pattern=r"^\d{14}$")
    password: str = Field(min_length=64)
    age: int

    @field_validator("age")
    @classmethod
    def _echoes_the_value(cls, value):
        # Some validators quote what they received. That must not reach the client.
        if value < 0:
            raise ValueError(f"bad value {value} for {NATIONAL_ID}")
        return value


def _build(**values) -> FastAPI:
    defaults = {"cors_allowed_origins": ORIGIN}
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None, **{**defaults, **values}))

    @app.get("/ok")
    def ok():
        return {"request_id": current_request_id()}

    @app.get("/boom")
    def boom():
        raise RuntimeError(f"{SECRET} {INTERNAL_PATH} SELECT * FROM patients")

    @app.get("/boom-async")
    async def boom_async():
        raise ValueError(SECRET)

    @app.get("/missing")
    def missing():
        raise HTTPException(status_code=404, detail={"code": "NOT_HERE", "message": "Not here."})

    @app.post("/items")
    def items(item: Item):
        return {"ok": True}

    @app.get("/patients/{patient_id}")
    def patient(patient_id: str):
        return {"ok": True}

    return app


@pytest.fixture
def client():
    return TestClient(_build())


def _preflight_request(client, origin=ORIGIN, method="POST", headers="content-type"):
    return client.options(
        "/items",
        headers={"Origin": origin, "Access-Control-Request-Method": method, "Access-Control-Request-Headers": headers},
    )


def _invalid_body():
    return {"national_id": NATIONAL_ID, "password": PASSWORD, "age": "not-a-number"}


# ============================================================ CORS


def test_preflight_from_a_configured_origin_gets_cors_headers(client):
    response = _preflight_request(client)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].lower()


def test_a_configured_origin_gets_the_header_on_a_normal_request(client):
    response = client.get("/ok", headers={"Origin": ORIGIN})

    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert REQUEST_ID_HEADER.lower() in response.headers["access-control-expose-headers"].lower()


def test_preflight_from_an_unknown_origin_gets_no_permission(client):
    response = _preflight_request(client, origin=OTHER_ORIGIN)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_a_normal_request_from_an_unknown_origin_gets_no_permission(client):
    assert "access-control-allow-origin" not in client.get("/ok", headers={"Origin": OTHER_ORIGIN}).headers


def test_by_default_no_browser_origin_is_allowed():
    client = TestClient(_build(cors_allowed_origins=""))

    assert "access-control-allow-origin" not in _preflight_request(client).headers
    assert "access-control-allow-origin" not in client.get("/ok", headers={"Origin": ORIGIN}).headers


def test_a_method_or_header_that_is_not_configured_is_refused(client):
    assert _preflight_request(client, method="TRACE").status_code == 400
    assert _preflight_request(client, headers="x-medmind-service-token").status_code == 400


def test_methods_and_headers_can_be_configured():
    client = TestClient(_build(cors_allowed_methods="GET", cors_allowed_headers="X-Custom"))

    assert _preflight_request(client, method="POST").status_code == 400
    assert _preflight_request(client, method="GET", headers="x-custom").status_code == 200


@pytest.mark.parametrize("credentials", [True, False])
@pytest.mark.parametrize("origins", ["*", f"{ORIGIN},*", "https://*.example.invalid", " * "])
def test_a_wildcard_origin_is_refused_with_or_without_credentials(origins, credentials):
    with pytest.raises(CorsConfigError, match="CORS_ALLOWED_ORIGINS"):
        _build(cors_allowed_origins=origins, cors_allow_credentials=credentials)


@pytest.mark.parametrize("setting, name", [("cors_allowed_methods", "METHODS"), ("cors_allowed_headers", "HEADERS")])
def test_wildcard_methods_and_headers_are_refused(setting, name):
    with pytest.raises(CorsConfigError, match=name):
        _build(**{setting: "*"})


@pytest.mark.parametrize(
    "origin",
    ["<set-CORS_ALLOWED_ORIGINS>", "frontend.example.invalid", f"{ORIGIN}/", f"{ORIGIN}/path", "ftp://frontend.example.invalid", "null"],
)
def test_a_malformed_origin_is_refused_without_echoing_it(origin):
    with pytest.raises(CorsConfigError) as refused:
        _build(cors_allowed_origins=origin)

    assert origin not in str(refused.value)


def test_a_bare_scheme_is_refused():
    with pytest.raises(CorsConfigError):
        _build(cors_allowed_origins="https://")


def test_credentials_with_a_listed_origin_answer_that_origin_only():
    client = TestClient(_build(cors_allow_credentials=True))
    response = _preflight_request(client)

    assert response.headers["access-control-allow-credentials"] == "true"
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-origin" not in client.get("/ok", headers={"Origin": OTHER_ORIGIN}).headers


def test_credentials_are_off_by_default(client):
    assert "access-control-allow-credentials" not in _preflight_request(client).headers


def test_credentials_setting_accepts_only_true_or_false():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allow_credentials="yes")


def test_the_production_app_settings_hold_no_wildcard():
    import app.main as backend_main

    cors = next(item for item in backend_main.app.user_middleware if item.cls is CORSMiddleware)
    assert "*" not in cors.kwargs["allow_origins"]
    assert "*" not in cors.kwargs["allow_methods"]
    assert "*" not in cors.kwargs["allow_headers"]


# ============================================================ unexpected exceptions


@pytest.mark.parametrize("path", ["/boom", "/boom-async"])
def test_an_unexpected_exception_returns_a_stable_500(client, path):
    response = client.get(path)

    assert response.status_code == 500
    assert response.json() == INTERNAL_ERROR_BODY  # exact: top level, with nothing else


@pytest.mark.asyncio
async def test_the_backstop_handler_returns_the_same_body_and_the_request_id():
    request = Request({"type": "http", "method": "GET", "headers": [], "state": {"request_id": "req-backstop"}})

    response = await unexpected_exception_handler(request, RuntimeError(SECRET))

    assert response.status_code == 500
    assert json.loads(response.body) == INTERNAL_ERROR_BODY
    assert response.headers[REQUEST_ID_HEADER] == "req-backstop"
    assert SECRET.encode() not in response.body


def test_the_request_id_stays_in_the_header_and_out_of_the_500_body(client):
    response = client.get("/boom", headers={REQUEST_ID_HEADER: "req-not-in-body"})

    assert response.headers[REQUEST_ID_HEADER] == "req-not-in-body"
    assert "req-not-in-body" not in response.text


def test_the_mcp_client_reads_the_top_level_500():
    body = TestClient(_build()).get("/boom").json()

    with pytest.raises(RuntimeError, match=r"^INTERNAL_ERROR: An unexpected error occurred\. \(HTTP 500\)$"):
        BackendClient._raise_backend_error(httpx.Response(500, json=body))


@pytest.mark.parametrize("raising", [True, False])
def test_the_500_response_holds_no_internal_details(raising):
    client = TestClient(_build(), raise_server_exceptions=raising)

    text = client.get("/boom").text

    for fragment in (SECRET, "hunter2", INTERNAL_PATH, "SELECT", "RuntimeError", "Traceback", "module.py", "test_api_baseline"):
        assert fragment not in text


def test_the_500_is_logged_with_the_type_and_origin_but_not_the_message(client, caplog):
    caplog.set_level(logging.DEBUG)

    response = client.get("/boom", headers={REQUEST_ID_HEADER: "req-500-log"})

    assert response.status_code == 500
    line = next(r.getMessage() for r in caplog.records if "unexpected_exception" in r.getMessage())
    assert "request_id=req-500-log" in line and "error_type=RuntimeError" in line and "route=/boom" in line
    assert "test_api_baseline.py" in line
    for fragment in (SECRET, "hunter2", INTERNAL_PATH, "SELECT"):
        assert fragment not in caplog.text


def test_the_500_carries_cors_headers_for_a_configured_origin(client):
    response = client.get("/boom", headers={"Origin": ORIGIN})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_handled_http_errors_are_unchanged(client):
    response = client.get("/missing")

    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "NOT_HERE", "message": "Not here."}}


@pytest.mark.asyncio
async def test_an_exception_after_the_response_started_is_not_answered_twice():
    sent = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError(SECRET)

    async def send(message):
        sent.append(message)

    with pytest.raises(RuntimeError):
        await UnexpectedErrorMiddleware(app)({"type": "http", "method": "GET", "headers": []}, None, send)

    assert [message["type"] for message in sent] == ["http.response.start"]


# ============================================================ validation errors


def test_an_invalid_payload_returns_the_stable_shape(client):
    response = client.post("/items", json=_invalid_body())

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"code", "message", "fields"}  # at the top level, with no "detail"
    assert body["code"] == "VALIDATION_ERROR"
    assert body["message"] == "The request is not valid. See fields for details."
    assert {item["field"] for item in body["fields"]} == {"body.national_id", "body.password", "body.age"}
    assert all(set(item) == {"field", "code", "message"} for item in body["fields"])
    assert {"string_pattern_mismatch", "string_too_short", "int_parsing"} == {item["code"] for item in body["fields"]}


@pytest.mark.parametrize(
    "kwargs, field, code",
    [
        ({"json": {}}, "body.national_id", "missing"),
        ({"content": b"{not json", "headers": {"Content-Type": "application/json"}}, "body", "json_invalid"),
        ({"content": b"", "headers": {"Content-Type": "application/json"}}, "body", "missing"),
    ],
)
def test_every_kind_of_body_failure_has_the_same_shape(client, kwargs, field, code):
    response = client.post("/items", **kwargs)

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"code", "message", "fields"}
    assert any(item["field"].startswith(field) and item["code"] == code for item in body["fields"])


def test_no_submitted_value_is_reflected(client):
    text = client.post("/items", json=_invalid_body()).text

    for fragment in (NATIONAL_ID, "29001011234567", PASSWORD, "not-a-number", '"input"', '"ctx"'):
        assert fragment not in text


def test_a_validator_that_quotes_the_value_does_not_leak_it(client):
    response = client.post("/items", json={"national_id": "29001011234567", "password": "p" * 64, "age": -1})

    assert response.status_code == 422
    assert NATIONAL_ID not in response.text
    assert "-1" not in response.text
    assert response.json()["fields"][0]["message"] == "This value is not valid."


def test_an_unusual_submitted_key_is_not_reflected():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    class Strict(BaseModel):
        model_config = {"extra": "forbid"}

    @app.post("/strict")
    def strict(body: Strict):
        return {}

    response = TestClient(app).post("/strict", json={f"key {NATIONAL_ID}": 1})

    assert response.status_code == 422
    assert NATIONAL_ID not in response.text
    assert response.json()["fields"][0]["field"] == "body.[invalid-name]"


def test_nothing_submitted_is_logged(client, caplog):
    caplog.set_level(logging.DEBUG)

    client.post("/items", json=_invalid_body(), headers={REQUEST_ID_HEADER: "req-422-log"})

    line = next(r.getMessage() for r in caplog.records if "request_validation_failed" in r.getMessage())
    assert "request_id=req-422-log" in line and "errors=3" in line
    for fragment in (NATIONAL_ID, PASSWORD, "not-a-number"):
        assert fragment not in caplog.text


def test_query_and_path_failures_use_the_same_shape():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    @app.get("/q")
    def query(limit: int):
        return {}

    response = TestClient(app).get("/q", params={"limit": NATIONAL_ID})

    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.json()["fields"][0]["field"] == "query.limit"
    assert NATIONAL_ID not in response.text


def test_the_field_list_is_bounded():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    @app.post("/many")
    def many(values: list[int]):
        return {}

    response = TestClient(app).post("/many", json=["not-a-number"] * 200)

    assert response.status_code == 422
    assert len(response.json()["fields"]) == 50


def test_an_unusual_error_type_gets_a_generic_code():
    from app.core.api_baseline import _field_error

    assert _field_error({"type": "BAD TYPE!", "loc": ("body",)})["code"] == "invalid"


def test_a_raised_validation_error_uses_the_handler_too():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    @app.get("/raises")
    def raises():
        raise RequestValidationError([{"type": "missing", "loc": ("body", "x"), "msg": SECRET, "input": SECRET}])

    response = TestClient(app).get("/raises")

    assert response.status_code == 422
    assert SECRET not in response.text


def test_the_mcp_client_reads_the_new_shape_without_any_submitted_value():
    body = TestClient(_build()).post("/items", json=_invalid_body()).json()

    with pytest.raises(RuntimeError) as error:
        BackendClient._raise_backend_error(httpx.Response(422, json=body))

    assert str(error.value).startswith("VALIDATION_ERROR:")
    assert "(HTTP 422)" in str(error.value)
    assert NATIONAL_ID not in str(error.value)


def test_the_mcp_client_still_reads_the_detail_envelope():
    body = {"detail": {"code": "SERVICE_AUTH_REQUIRED", "message": "A trusted service credential is required."}}

    with pytest.raises(RuntimeError, match=r"^SERVICE_AUTH_REQUIRED: .*\(HTTP 401\)"):
        BackendClient._raise_backend_error(httpx.Response(401, json=body))


def test_a_business_rule_422_keeps_its_detail_envelope():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    @app.get("/rule")
    def rule():
        raise HTTPException(status_code=422, detail={"code": "INVALID_DATE_RANGE", "message": "Bad range."})

    response = TestClient(app).get("/rule")

    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "INVALID_DATE_RANGE", "message": "Bad range."}}
    with pytest.raises(RuntimeError, match="^INVALID_DATE_RANGE:"):
        BackendClient._raise_backend_error(httpx.Response(422, json=response.json()))


# ============================================================ OpenAPI


def _validator(document):
    return Draft202012Validator({"$ref": "#/components/schemas/ValidationErrorResponse", "components": document["components"]})


def _operations(document):
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method in {"get", "post", "put", "patch", "delete"}:
                yield f"{method.upper()} {path}", operation


def test_the_generated_document_describes_the_top_level_shape(client):
    document = client.get("/openapi.json").json()
    response = document["paths"]["/items"]["post"]["responses"]["422"]
    schema = document["components"]["schemas"]["ValidationErrorResponse"]

    assert response["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ValidationErrorResponse"}
    assert set(schema["properties"]) == {"code", "message", "fields"}
    assert set(schema["required"]) == {"code", "message", "fields"}
    assert schema["properties"]["code"]["const"] == "VALIDATION_ERROR"
    assert schema["properties"]["fields"]["maxItems"] == 50
    assert "detail" not in schema["properties"]
    assert set(document["components"]["schemas"]["ValidationFieldError"]["properties"]) == {"field", "code", "message"}


def test_the_default_schema_is_gone_from_the_generated_document(client):
    document = client.get("/openapi.json").json()

    assert "HTTPValidationError" not in json.dumps(document)
    assert "ValidationError\"" not in json.dumps(document["paths"])
    for name in ("HTTPValidationError", "ValidationError"):
        assert name not in document["components"]["schemas"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": _invalid_body()},
        {"json": {}},
        {"json": {"national_id": "29001011234567", "password": "p" * 64, "age": -1}},
        {"content": b"{not json", "headers": {"Content-Type": "application/json"}},
        {"content": b"", "headers": {"Content-Type": "application/json"}},
    ],
    ids=["invalid-values", "missing-fields", "validator-error", "bad-json", "empty-body"],
)
def test_every_runtime_422_matches_the_documented_schema(client, kwargs):
    document = client.get("/openapi.json").json()

    response = client.post("/items", **kwargs)

    assert response.status_code == 422
    assert list(_validator(document).iter_errors(response.json())) == []


def test_the_schema_check_can_fail(client):
    validator = _validator(client.get("/openapi.json").json())
    body = client.post("/items", json={}).json()

    assert list(validator.iter_errors({"detail": body}))  # the earlier nested shape
    assert list(validator.iter_errors({**body, "input": NATIONAL_ID}))  # an extra field
    assert list(validator.iter_errors({**body, "code": "OTHER"}))
    item = {"field": "body.x", "code": "missing", "message": "m", "input": NATIONAL_ID}
    assert list(validator.iter_errors({**body, "fields": [item]}))


def test_a_full_field_list_still_matches_the_schema():
    app = FastAPI()
    install_api_baseline(app, Settings(_env_file=None))

    @app.post("/many")
    def many(values: list[int]):
        return {}

    client = TestClient(app)
    response = client.post("/many", json=["x"] * 200)

    assert list(_validator(client.get("/openapi.json").json()).iter_errors(response.json())) == []


def test_the_documented_example_matches_the_schema(client):
    document = client.get("/openapi.json").json()
    media = document["paths"]["/items"]["post"]["responses"]["422"]["content"]["application/json"]

    assert list(_validator(document).iter_errors(media["example"])) == []


def test_the_document_says_business_rules_can_also_answer_422(client):
    document = client.get("/openapi.json").json()

    assert '"detail"' in document["paths"]["/items"]["post"]["responses"]["422"]["description"]


def test_generating_the_document_twice_gives_the_same_result():
    app = _build()

    assert json.dumps(app.openapi(), sort_keys=True) == json.dumps(app.openapi(), sort_keys=True)


def test_a_route_with_no_input_documents_no_422():
    document = _build().openapi()

    assert "422" not in document["paths"]["/ok"]["get"]["responses"]


def test_every_operation_of_the_real_application_documents_the_real_shape():
    import app.main as backend_main

    document = backend_main.app.openapi()
    text = json.dumps(document)
    documented = [name for name, operation in _operations(document) if "422" in operation["responses"]]

    assert "HTTPValidationError" not in text
    assert len(documented) >= 80
    for name, operation in _operations(document):
        if "422" in operation["responses"]:
            schema = operation["responses"]["422"]["content"]["application/json"]["schema"]
            assert schema == {"$ref": "#/components/schemas/ValidationErrorResponse"}, name


def test_every_reference_in_the_real_document_resolves():
    import app.main as backend_main

    document = backend_main.app.openapi()
    references = set(re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(document)))

    assert references and references <= set(document["components"]["schemas"])


def test_the_served_document_is_the_replaced_one():
    import app.main as backend_main

    # Generating the document runs no route dependency, so this reaches no tenant lookup.
    assert TestClient(backend_main.app).get("/openapi.json").json() == backend_main.app.openapi()


# ============================================================ access logging


BACKEND = Path(__file__).resolve().parents[1]
FAKE_PATIENT = "fake-patient-identifier-0001"
FAKE_QUERY = "fake-query-value-0002"
SERVER_SCRIPT = """
import sys, threading
import httpx, uvicorn
from fastapi import FastAPI
from app.core.api_baseline import install_api_baseline
from app.core.config import Settings

app = FastAPI()
install_api_baseline(app, Settings(_env_file=None))

@app.get("/patients/{patient_id}")
def patient(patient_id: str):
    return {"ok": True}

config = uvicorn.Config(app, host="127.0.0.1", port=0, access_log=sys.argv[1] == "on", log_level="info")
server = uvicorn.Server(config)
thread = threading.Thread(target=server.run)
thread.start()
for _ in range(600):
    if server.started:
        break
    threading.Event().wait(0.05)
port = server.servers[0].sockets[0].getsockname()[1]
with httpx.Client(trust_env=False, timeout=30) as client:
    assert client.get(f"http://127.0.0.1:{port}/patients/%s?national_id=%s").status_code == 200
server.should_exit = True
thread.join(30)
""" % (FAKE_PATIENT, FAKE_QUERY)


def _run_real_server(mode):
    # A child process: uvicorn's logging setup changes global loggers. Only an isolated
    # app on loopback, with no route that touches a tenant lookup or database.
    run = subprocess.run([sys.executable, "-B", "-c", SERVER_SCRIPT, mode], cwd=BACKEND, capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stderr[-600:]
    return run.stdout + run.stderr


def test_uvicorn_access_log_prints_concrete_paths_when_on():
    # The control: this is the exposure being turned off.
    output = _run_real_server("on")

    assert FAKE_PATIENT in output and FAKE_QUERY in output


def test_with_the_access_log_off_no_concrete_path_or_query_is_logged():
    output = _run_real_server("off")

    assert FAKE_PATIENT not in output and FAKE_QUERY not in output
    assert "route=/patients/{patient_id}" in output
    assert "status=200" in output


def test_the_docker_command_turns_the_access_log_off():
    text = (BACKEND / "Dockerfile.backend").read_text(encoding="utf-8-sig")
    command = json.loads(re.search(r"(?m)^CMD (\[.*\])$", text).group(1))

    assert command[:2] == ["uvicorn", "app.main:app"]
    assert "--no-access-log" in command


def test_the_powershell_command_turns_the_access_log_off():
    lines = (BACKEND / "run.ps1").read_text(encoding="utf-8").splitlines()
    command = next(line for line in lines if "uvicorn" in line)

    assert "app.main:app" in command and "--no-access-log" in command


def test_run_backend_turns_the_access_log_off(monkeypatch):
    import run_backend

    calls = []
    monkeypatch.setattr(run_backend.uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs)))

    run_backend.main()

    ((args, kwargs),) = calls
    assert args == ("app.main:app",)
    assert kwargs["access_log"] is False


def test_the_installed_uvicorn_accepts_the_flag():
    command = importlib.import_module("uvicorn.main").main
    option = next(item for item in command.params if "--access-log" in item.opts)

    assert "--no-access-log" in option.secondary_opts


def test_no_supported_start_command_is_missing_the_setting():
    for path in (BACKEND / "Dockerfile.backend", BACKEND / "run.ps1", BACKEND / "setup.ps1", BACKEND / "check.ps1"):
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "uvicorn" in line and "app.main:app" in line and not line.lstrip().startswith("#"):
                assert "--no-access-log" in line, path.name


# ============================================================ request IDs


@pytest.mark.parametrize("value", ["abc123", "req-2026.11_05", "a", "A" * 64, "550e8400-e29b-41d4-a716-446655440000"])
def test_a_valid_request_id_is_echoed(client, value):
    assert client.get("/ok", headers={REQUEST_ID_HEADER: value}).headers[REQUEST_ID_HEADER] == value


def test_a_missing_request_id_is_generated_and_unique(client):
    first, second = client.get("/ok").headers[REQUEST_ID_HEADER], client.get("/ok").headers[REQUEST_ID_HEADER]

    assert first != second
    assert resolve_request_id(first.encode()) == first  # a generated ID passes the same rule


@pytest.mark.parametrize("value", ["A" * 65, "x" * 10000, "has space", "semi;colon", "<script>", "-leading", ".leading", "a/b", "a=b", "a%0d%0ab"])
def test_a_malformed_or_oversized_request_id_is_replaced(client, value):
    echoed = client.get("/ok", headers={REQUEST_ID_HEADER: value}).headers[REQUEST_ID_HEADER]

    assert echoed != value
    assert len(echoed) == 32 and echoed.isalnum()


@pytest.mark.parametrize("raw", [b"", b"abc\r\nX-Injected: 1", b"abc\nnext-line", b"abc\x00", b"abc\x7f", b"caf\xe9", "\u0663".encode("utf-8"), b"a\tb"])
def test_control_characters_and_non_ascii_never_survive(raw):
    resolved = resolve_request_id(raw)

    assert resolved != raw.decode("latin-1")
    assert resolved.isalnum() and resolved.isascii()


def test_a_multiline_id_cannot_reach_the_log_or_header_through_the_asgi_layer(caplog):
    caplog.set_level(logging.DEBUG)
    sent = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        sent.append(message)

    import asyncio

    injected = b"abc\r\nfake_log_line request_id=forged"
    scope = {"type": "http", "method": "GET", "headers": [(b"x-request-id", injected)]}
    asyncio.run(RequestIdMiddleware(app)(scope, None, send))

    headers = dict(sent[0]["headers"])
    assert b"fake_log_line" not in headers[b"x-request-id"]
    assert "forged" not in caplog.text and "fake_log_line" not in caplog.text


@pytest.mark.parametrize(
    "method, path, kwargs, status",
    [
        ("get", "/ok", {}, 200),
        ("get", "/missing", {}, 404),
        ("get", "/no-such-route", {}, 404),
        ("put", "/ok", {}, 405),
        ("post", "/items", {"json": {}}, 422),
        ("get", "/boom", {}, 500),
    ],
)
def test_the_request_id_is_on_every_response(client, method, path, kwargs, status):
    response = client.request(method, path, headers={REQUEST_ID_HEADER: "req-every"}, **kwargs)

    assert response.status_code == status
    assert response.headers[REQUEST_ID_HEADER] == "req-every"


def test_the_request_id_is_on_a_preflight_response(client):
    assert REQUEST_ID_HEADER in _preflight_request(client).headers


@pytest.mark.parametrize("path, kwargs", [("/boom", {}), ("/items", {"json": {}})])
def test_the_same_failure_always_has_the_same_body(client, path, kwargs):
    method = "post" if kwargs else "get"

    first, second = client.request(method, path, **kwargs), client.request(method, path, **kwargs)

    assert first.json() == second.json()
    assert first.headers[REQUEST_ID_HEADER] != second.headers[REQUEST_ID_HEADER]


def test_route_code_can_read_the_request_id_including_in_a_sync_route(client):
    assert client.get("/ok", headers={REQUEST_ID_HEADER: "req-context"}).json() == {"request_id": "req-context"}
    assert current_request_id() is None


def test_each_request_is_logged_with_its_id_and_route_template_only(client, caplog):
    caplog.set_level(logging.DEBUG)

    client.get(f"/patients/{NATIONAL_ID}", headers={REQUEST_ID_HEADER: "req-access"})

    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("http_request"))
    assert "request_id=req-access" in line and "method=GET" in line and "status=200" in line
    assert "route=/patients/{patient_id}" in line
    # The application's own logger. httpx, used by the test client, logs the URL it requested.
    assert not [r for r in caplog.records if r.name == "uvicorn.error" and NATIONAL_ID in r.getMessage()]


# ============================================================ preflight agrees with startup


def test_preflight_fails_a_wildcard_origin_without_echoing_it(clean_env, no_database):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(CORS_ALLOWED_ORIGINS=f"{OTHER_ORIGIN},*"))

    assert report.failed
    assert "FAIL  CORS: CORS_ALLOWED_ORIGINS" in output
    assert OTHER_ORIGIN not in output


def test_preflight_reports_only_how_many_origins_are_set(clean_env, no_database):  # noqa: F811
    report, output = _preflight(**_valid_auth_env(CORS_ALLOWED_ORIGINS=ORIGIN))

    assert "INFO  CORS_ALLOWED_ORIGINS: 1 origin(s)" in output
    assert ORIGIN not in output
    assert not report.failed


# ============================================================ the real application


@pytest.fixture
def real_app(monkeypatch):
    import app.main as backend_main

    monkeypatch.setenv("MEDMIND_SERVICE_CREDENTIALS", f"mcp_server={MCP_TOKEN}@clinic-001")
    monkeypatch.delenv("BOOKING_SERVICE_AUTH_MODE", raising=False)
    monkeypatch.setattr(Settings, "model_config", {**Settings.model_config, "env_file": None})
    get_settings.cache_clear()

    class Service:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise RuntimeError(SECRET)

            return fail

    overrides = backend_main.app.dependency_overrides
    overrides[deps.get_current_provider] = lambda: SimpleNamespace(id=uuid4(), tenant_key="clinic-001", timezone="Africa/Cairo")
    overrides[deps.get_patient_service] = lambda: Service()
    # Not used as a context manager: the application lifespan does not run.
    yield TestClient(backend_main.app)
    overrides.pop(deps.get_current_provider)
    overrides.pop(deps.get_patient_service)
    get_settings.cache_clear()


def _token():
    return {**TENANT, "X-MedMind-Service-Token": MCP_TOKEN}


def test_the_application_installs_the_middleware_in_order():
    import app.main as backend_main

    order = [item.cls for item in backend_main.app.user_middleware]
    assert order == [RequestIdMiddleware, CORSMiddleware, UnexpectedErrorMiddleware]
    assert Exception in backend_main.app.exception_handlers
    assert RequestValidationError in backend_main.app.exception_handlers


def test_the_database_error_handler_is_preserved():
    from sqlalchemy.exc import SQLAlchemyError

    import app.main as backend_main

    assert SQLAlchemyError in backend_main.app.exception_handlers


def test_a_database_error_still_answers_the_existing_503(real_app):
    from sqlalchemy.exc import SQLAlchemyError

    import app.main as backend_main

    class Service:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise SQLAlchemyError(SECRET)

            return fail

    # A stub raises the error: nothing here creates a session or reaches a database.
    backend_main.app.dependency_overrides[deps.get_patient_service] = lambda: Service()

    response = real_app.post("/api/v1/patients/lookup", json={"national_id": "29001011234567"}, headers=_token())

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "DATABASE_ERROR", "message": "The database operation could not be completed."}}
    assert SECRET not in response.text
    assert REQUEST_ID_HEADER in response.headers


def test_the_application_has_no_browser_origin_until_one_is_configured(real_app):
    assert "access-control-allow-origin" not in real_app.get("/health/live", headers={"Origin": ORIGIN}).headers


def test_a_successful_application_route_has_a_request_id(real_app):
    response = real_app.get("/health/live", headers={REQUEST_ID_HEADER: "req-live"})

    assert response.json() == {"status": "ok"}
    assert response.headers[REQUEST_ID_HEADER] == "req-live"


def test_service_auth_still_rejects_a_missing_token_first(real_app):
    response = real_app.post("/api/v1/patients/lookup", json={"national_id": NATIONAL_ID}, headers=TENANT)

    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "SERVICE_AUTH_REQUIRED", "message": "A trusted service credential is required."}}
    assert REQUEST_ID_HEADER in response.headers


def test_service_auth_still_rejects_a_wrong_token(real_app):
    response = real_app.post("/api/v1/patients/lookup", json={}, headers={**TENANT, "X-MedMind-Service-Token": "w" * 40})

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_INVALID"


def test_an_application_route_returns_the_validation_shape(real_app):
    response = real_app.post("/api/v1/patients/lookup", json={"national_id": NATIONAL_ID}, headers=_token())

    assert response.status_code == 422
    assert set(response.json()) == {"code", "message", "fields"}
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.json()["fields"][0]["field"] == "body.national_id"
    assert NATIONAL_ID not in response.text
    assert REQUEST_ID_HEADER in response.headers
    assert list(_validator(real_app.get("/openapi.json").json()).iter_errors(response.json())) == []


def test_an_application_route_returns_the_safe_500(real_app, caplog):
    caplog.set_level(logging.DEBUG)

    response = real_app.post("/api/v1/patients/lookup", json={"national_id": "29001011234567"}, headers=_token())

    assert response.status_code == 500
    assert response.json() == INTERNAL_ERROR_BODY
    assert REQUEST_ID_HEADER in response.headers
    assert SECRET not in response.text and SECRET not in caplog.text
    assert "route=/patients/lookup" in caplog.text  # the template, as booking_auth also logs it
    assert "29001011234567" not in caplog.text
