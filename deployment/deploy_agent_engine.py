"""Programmatic deployment script for Vertex AI Agent Engine."""

from __future__ import annotations

import os
import sys

import vertexai
from vertexai import agent_engines

from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.observability import configure_logging, get_structured_logger
from nimbus_ops_agent.runtime import build_vertex_adk_app

configure_logging(SETTINGS)
logger = get_structured_logger("nimbus_ops_agent.deploy")


def deploy_to_agent_engine() -> str:
    """Packages and deploys the Nimbus Ops ADK agent to Vertex AI Agent Engine."""
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    staging_bucket = os.environ["AGENT_ENGINE_STAGING_BUCKET"]

    vertexai.init(
        project=project,
        location=location,
        staging_bucket=staging_bucket,
    )

    adk_app = build_vertex_adk_app()
    remote_agent = agent_engines.create(
        adk_app,
        display_name="nimbus-ops-agent",
        description=(
            "Synthetic Enterprise Incident & Operations Triage multi-agent system "
            "built with Google ADK, HITL approvals, PII redaction, and Cloud Trace."
        ),
        requirements=[
            "google-adk>=2.17.0",
            "google-cloud-logging>=3.11.0",
            "google-cloud-secret-manager>=2.21.0",
            "google-cloud-dlp>=3.25.0",
            "opentelemetry-api>=1.28.0",
            "opentelemetry-sdk>=1.28.0",
            "opentelemetry-exporter-gcp-trace>=1.8.0",
            "pydantic>=2.10.0",
            "python-dotenv>=1.0.1",
            "sqlalchemy[asyncio]>=2.0.36",
            "greenlet>=3.1.0",
            "aiosqlite>=0.20.0",
        ],
        extra_packages=["./nimbus_ops_agent"],
        env_vars={
            "GOOGLE_GENAI_USE_VERTEXAI": "TRUE",
            "NIMBUS_FAST_MODEL": SETTINGS.models.fast_model,
            "NIMBUS_REASONING_MODEL": SETTINGS.models.reasoning_model,
            "ENABLE_CLOUD_LOGGING": "true",
            "ENABLE_CLOUD_TRACE": "true",
            "GCP_DLP_ENABLED": "true",
            "USE_SECRET_MANAGER": "true",
            "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY": "true",
        },
    )
    logger.info(
        "Deployed Nimbus Ops Agent to Vertex AI Agent Engine.",
        extra={
            "event_type": "agent_engine_deployed",
            "resource_name": remote_agent.resource_name,
        },
    )
    return str(remote_agent.resource_name)


if __name__ == "__main__":
    if "GOOGLE_CLOUD_PROJECT" not in os.environ or "AGENT_ENGINE_STAGING_BUCKET" not in os.environ:
        logger.error(
            "Missing required env vars: GOOGLE_CLOUD_PROJECT and AGENT_ENGINE_STAGING_BUCKET."
        )
        sys.exit(1)
    deploy_to_agent_engine()
