"""Structured JSON logging for Cloud Run and local development."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sys
from typing import Any

# Scrubs embedded credentials like postgresql://user:pass@host from any log message
_URI_CREDENTIAL_PATTERN = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/]+:)([^@\s]+)(@)")
_SECRET_KEY_FRAGMENTS: tuple[str, ...] = (
    "password",
    "secret",
    "api_key",
    "apikey",
    "token",
    "database_url",
    "dsn",
    "authorization",
    "cookie",
)


def _scrub_secret_string(value: str) -> str:
    return _URI_CREDENTIAL_PATTERN.sub(r"\1[REDACTED]\3", value)


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON compatible with Google Cloud Logging."""

    STANDARD_ATTRS = frozenset(
        {
            "name",
            "msg",
            "args",
            "levelname",
            "levelno",
            "pathname",
            "filename",
            "module",
            "exc_info",
            "exc_text",
            "stack_info",
            "lineno",
            "funcName",
            "created",
            "msecs",
            "relativeCreated",
            "thread",
            "threadName",
            "processName",
            "process",
            "message",
            "taskName",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": _scrub_secret_string(record.getMessage()),
        }

        # Attach structured extra fields while strictly redacting credentials
        for key, value in record.__dict__.items():
            if key not in self.STANDARD_ATTRS and not key.startswith("_"):
                if any(secret in key.lower() for secret in _SECRET_KEY_FRAGMENTS):
                    payload[key] = "[REDACTED]"
                elif isinstance(value, str):
                    payload[key] = _scrub_secret_string(value)
                else:
                    payload[key] = value

        if record.exc_info:
            payload["exception"] = _scrub_secret_string(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO") -> logging.Logger:
    """Configure root JSON structured logging and return the application logger."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # Quiet noisy third-party loggers while keeping request logs clear
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    return logging.getLogger("paytm_business_pulse")


def get_logger(name: str = "paytm_business_pulse") -> logging.Logger:
    """Return a named structured logger."""
    return logging.getLogger(name)
