"""Central configuration for the Nimbus Commerce Incident & Ops Agent.

All model IDs, session/memory backends, observability toggles, and secret
names are driven by environment variables so no literals or credentials are
scattered across agent modules.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class ModelRoutingConfig:
    """Strategic model routing configuration separating fast and reasoning tiers.

    - ``fast_model`` handles latency-sensitive routing, parallel diagnostics,
      telemetry retrieval, runbook lookups, and tool execution.
    - ``reasoning_model`` handles multi-signal root-cause synthesis, remediation
      plan drafting, and self-evaluation safety critique.
    """

    fast_model: str
    reasoning_model: str


@dataclass(frozen=True)
class AgentSettings:
    """Typed runtime settings loaded from environment variables."""

    app_name: str
    gcp_project: str
    gcp_location: str
    use_vertex_ai: bool
    models: ModelRoutingConfig
    session_db_url: str
    vertex_agent_engine_id: str
    enable_cloud_logging: bool
    enable_cloud_trace: bool
    gcp_dlp_enabled: bool
    use_secret_manager: bool
    secret_manager_project_id: str
    pager_webhook_secret_name: str
    sla_ledger_api_secret_name: str
    log_level: str
    max_auto_credit_usd: float
    hard_credit_limit_usd: float


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> AgentSettings:
    """Loads and returns immutable runtime settings from environment variables."""
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "nimbus-commerce-demo")
    return AgentSettings(
        app_name=os.getenv("NIMBUS_APP_NAME", "nimbus_ops_agent"),
        gcp_project=project,
        gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        use_vertex_ai=_as_bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI"), default=True),
        models=ModelRoutingConfig(
            fast_model=os.getenv("NIMBUS_FAST_MODEL", "gemini-2.5-flash"),
            reasoning_model=os.getenv("NIMBUS_REASONING_MODEL", "gemini-2.5-pro"),
        ),
        session_db_url=os.getenv(
            "SESSION_DB_URL", "sqlite+aiosqlite:///./nimbus_sessions.db"
        ),
        vertex_agent_engine_id=os.getenv("VERTEX_AGENT_ENGINE_ID", "").strip(),
        enable_cloud_logging=_as_bool(
            os.getenv("ENABLE_CLOUD_LOGGING"), default=False
        ),
        enable_cloud_trace=_as_bool(os.getenv("ENABLE_CLOUD_TRACE"), default=False),
        gcp_dlp_enabled=_as_bool(os.getenv("GCP_DLP_ENABLED"), default=False),
        use_secret_manager=_as_bool(os.getenv("USE_SECRET_MANAGER"), default=False),
        secret_manager_project_id=os.getenv("SECRET_MANAGER_PROJECT_ID", project),
        pager_webhook_secret_name=os.getenv(
            "PAGER_WEBHOOK_SECRET_NAME", "nimbus-ops-pager-webhook"
        ),
        sla_ledger_api_secret_name=os.getenv(
            "SLA_LEDGER_API_SECRET_NAME", "nimbus-ops-sla-ledger-key"
        ),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        max_auto_credit_usd=float(os.getenv("MAX_AUTO_CREDIT_USD", "100.0")),
        hard_credit_limit_usd=float(os.getenv("HARD_CREDIT_LIMIT_USD", "5000.0")),
    )


SETTINGS = load_settings()
