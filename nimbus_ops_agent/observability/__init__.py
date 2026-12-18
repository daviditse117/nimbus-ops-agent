"""Observability package: PII redaction, structured JSON logging, and OTel tracing."""

from nimbus_ops_agent.observability.logging_setup import (
    JsonStructuredFormatter,
    PiiRedactingFilter,
    configure_logging,
    get_structured_logger,
)
from nimbus_ops_agent.observability.pii_redactor import (
    PiiRedactor,
    pii_redactor,
    redact_data,
    redact_text,
)
from nimbus_ops_agent.observability.tracing import configure_tracing, get_tracer, trace_operation

__all__ = [
    "JsonStructuredFormatter",
    "PiiRedactingFilter",
    "PiiRedactor",
    "configure_logging",
    "configure_tracing",
    "get_structured_logger",
    "get_tracer",
    "pii_redactor",
    "redact_data",
    "redact_text",
    "trace_operation",
]
