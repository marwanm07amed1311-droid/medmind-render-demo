"""The committed configuration template holds placeholders, never working values."""

import re
from pathlib import Path

import pytest

from app.core.db_target import EXAMPLE_PLACEHOLDER_DB_NAME

BACKEND = Path(__file__).resolve().parents[1]
ACTIVE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def _values():
    pairs = {}
    for line in (BACKEND / ".env.example").read_text(encoding="utf-8").splitlines():
        match = ACTIVE.match(line)
        if match:
            pairs[match.group(1)] = match.group(2)
    return pairs


@pytest.mark.parametrize(
    "key, placeholder",
    [
        ("LANGGRAPH_POSTGRES_URI", "<set-your-local-test-postgres-uri>"),
        ("N8N_WHATSAPP_WEBHOOK_URL", "<set-your-local-test-webhook-url>"),
        ("N8N_WHATSAPP_WEBHOOK_SECRET", "<set-your-local-test-webhook-secret>"),
        ("DB_NAME", EXAMPLE_PLACEHOLDER_DB_NAME),
    ],
)
def test_sensitive_settings_hold_their_placeholder(key, placeholder):
    assert _values()[key] == placeholder


def test_the_template_has_no_working_url_or_embedded_credential():
    text = (BACKEND / ".env.example").read_text(encoding="utf-8")

    assert not re.search(r"[a-z][a-z0-9+]*://", text, re.I)


@pytest.mark.parametrize("pattern", [r"(?i)key$", r"(?i)secret$", r"(?i)password$", r"(?i)_token$", r"(?i)credentials"])
def test_secret_settings_are_empty_or_placeholders(pattern):
    for key, value in _values().items():
        if re.search(pattern, key):
            assert value == "" or (value.startswith("<") and value.endswith(">")), key


def test_no_real_env_file_is_in_the_backend_folder():
    assert not (BACKEND / ".env").exists()
    assert [path.name for path in BACKEND.glob(".env.*") if path.name != ".env.example"] == []
