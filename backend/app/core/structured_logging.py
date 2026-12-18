"""Structured JSON logging without PHI (gap analysis 5.9).

configure_structured_logging() installs a JSON formatter and a redaction filter on
the root and uvicorn loggers. The filter drops values of keys that may carry PHI or
secrets from `extra` fields and masks digit runs of 7+ characters (phone numbers,
national IDs) inside messages. It is a safety net: application code still never
logs patient data on purpose.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

SENSITIVE_KEYS = re.compile(r"(national|phone|email|name|address|password|token|secret|authorization|diagnos|result|value|note_text|birth)", re.I)
DIGITS = re.compile(r"\d{7,}")
_STANDARD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}


def redact(value):
    if isinstance(value, str):
        return DIGITS.sub("[redacted]", value)
    if isinstance(value, dict):
        return {k: ("[redacted]" if SENSITIVE_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


class PhiRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg, record.args = DIGITS.sub("[redacted]", message), ()
        for key in list(record.__dict__):
            if key not in _STANDARD:
                record.__dict__[key] = "[redacted]" if SENSITIVE_KEYS.search(key) else redact(record.__dict__[key])
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_structured_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(PhiRedactionFilter())
    for name in ("", "uvicorn.error", "medmind.worker"):
        logger = logging.getLogger(name)
        if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
            logger.addHandler(handler)
        logger.setLevel(level)
