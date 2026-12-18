"""OpenTelemetry distributed tracing wired to Google Cloud Trace."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from nimbus_ops_agent.config import AgentSettings, SETTINGS
from nimbus_ops_agent.observability.logging_setup import get_structured_logger
from nimbus_ops_agent.observability.pii_redactor import redact_text

logger = get_structured_logger("nimbus_ops_agent.tracing")
_TRACING_CONFIGURED = False


def configure_tracing(settings: AgentSettings | None = None) -> trace.Tracer:
    """Configures OpenTelemetry TracerProvider and CloudTraceSpanExporter."""
    global _TRACING_CONFIGURED  # noqa: PLW0603
    active_settings = settings or SETTINGS

    if not _TRACING_CONFIGURED:
        resource = Resource.create(
            {
                "service.name": active_settings.app_name,
                "service.version": "0.1.0",
                "cloud.provider": "gcp",
                "cloud.region": active_settings.gcp_location,
            }
        )
        provider = TracerProvider(resource=resource)

        if active_settings.enable_cloud_trace:
            try:
                from opentelemetry.exporter.cloud_trace import (  # pylint: disable=import-outside-toplevel
                    CloudTraceSpanExporter,
                )

                exporter = CloudTraceSpanExporter(project_id=active_settings.gcp_project)
                provider.add_span_processor(BatchSpanProcessor(exporter))
                logger.info(
                    "OpenTelemetry Cloud Trace exporter initialized.",
                    extra={
                        "event_type": "tracing_initialized",
                        "project_id": active_settings.gcp_project,
                    },
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Cloud Trace exporter unavailable; continuing with local OTel spans.",
                    extra={
                        "event_type": "tracing_fallback",
                        "error_type": type(exc).__name__,
                    },
                )

        trace.set_tracer_provider(provider)
        _TRACING_CONFIGURED = True

    return trace.get_tracer(active_settings.app_name)


def get_tracer() -> trace.Tracer:
    """Returns the application OpenTelemetry tracer."""
    return configure_tracing()


@contextmanager
def trace_operation(
    span_name: str, attributes: dict[str, Any] | None = None
) -> Iterator[trace.Span]:
    """Context manager creating a scrubbed OpenTelemetry span around tool calls."""
    tracer = get_tracer()
    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            for key, value in attributes.items():
                if isinstance(value, (bool, int, float)):
                    span.set_attribute(key, value)
                else:
                    span.set_attribute(key, redact_text(str(value)))
        yield span
