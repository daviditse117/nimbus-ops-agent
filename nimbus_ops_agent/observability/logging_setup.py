"""Structured JSON logging with automatic PII scrubbing and Cloud Logging integration."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from nimbus_ops_agent.config import AgentSettings, SETTINGS
from nimbus_ops_agent.observability.pii_redactor import redact_data, redact_text

_RESERVED_LOG_RECORD_FIELDS = frozenset({
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
    "taskName",
})


class PiiRedactingFilter(logging.Filter):
    """Logging filter that scrubs PII from messages and structured extra fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(redact_data(arg) for arg in record.args)
            else:
                record.args = redact_data(record.args)
        for key in list(record.__dict__.keys()):
            if key not in _RESERVED_LOG_RECORD_FIELDS:
                record.__dict__[key] = redact_data({key: record.__dict__[key]})[key]
        return True


class JsonStructuredFormatter(logging.Formatter):
    """Formats log records as single-line Cloud Logging-compatible JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_RECORD_FIELDS and not key.startswith("_"):
                payload[key] = redact_data({key: value})[key]
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=True)


_LOGGING_CONFIGURED = False


def configure_logging(settings: AgentSettings | None = None) -> logging.Logger:
    """Configures structured JSON logging (plus Cloud Logging when enabled)."""
    global _LOGGING_CONFIGURED  # noqa: PLW0603
    active_settings = settings or SETTINGS
    root_logger = logging.getLogger("nimbus_ops_agent")
    level = getattr(logging, active_settings.log_level, logging.INFO)
    root_logger.setLevel(level)

    if _LOGGING_CONFIGURED:
        return root_logger

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(JsonStructuredFormatter())
    stream_handler.addFilter(PiiRedactingFilter())
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)
    root_logger.propagate = False

    if active_settings.enable_cloud_logging:
        try:
            import google.cloud.logging as cloud_logging  # pylint: disable=import-outside-toplevel
            from google.cloud.logging_v2.handlers import StructuredLogHandler  # pylint: disable=import-outside-toplevel

            cloud_logging.Client(project=active_settings.gcp_project)
            gcp_handler = StructuredLogHandler()
            gcp_handler.addFilter(PiiRedactingFilter())
            root_logger.addHandler(gcp_handler)
        except Exception as exc:  # noqa: BLE001
            root_logger.warning(
                "Cloud Logging handler unavailable; using JSON stdout handler.",
                extra={
                    "event_type": "logging_fallback",
                    "error_type": type(exc).__name__,
                },
            )

    _LOGGING_CONFIGURED = True
    return root_logger


def get_structured_logger(name: str) -> logging.Logger:
    """Returns a child logger under the configured structured JSON root."""
    configure_logging()
    return logging.getLogger(name)
