"""Secure Secret Manager client with ADC authentication and zero hardcoded keys."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any

from nimbus_ops_agent.config import AgentSettings, SETTINGS

logger = logging.getLogger("nimbus_ops_agent.secrets")


class SecretManagerClient:
    """Fetches runtime secrets from Google Cloud Secret Manager via ADC.

    In local development (`USE_SECRET_MANAGER=false`), falls back to environment
    variables injected at runtime (never hardcoded in source control).
    """

    def __init__(self, settings: AgentSettings | None = None) -> None:
        self._settings = settings or SETTINGS
        self._client: Any | None = None

    def _get_gcp_client(self) -> Any:
        if self._client is None:
            from google.cloud import secretmanager  # pylint: disable=import-outside-toplevel

            self._client = secretmanager.SecretManagerServiceClient()
        return self._client

    @lru_cache(maxsize=32)  # noqa: B019
    def access_secret(
        self,
        secret_id: str,
        version: str = "latest",
        env_fallback: str | None = None,
    ) -> str | None:
        """Retrieves a secret payload from Secret Manager or environment fallback.

        Args:
            secret_id: Secret Manager secret name (no project prefix).
            version: Secret version identifier (defaults to ``"latest"``).
            env_fallback: Environment variable name checked when Secret Manager
                is disabled for local development.

        Returns:
            Decoded secret string, or ``None`` if unavailable.
        """
        if not self._settings.use_secret_manager:
            if env_fallback:
                return os.getenv(env_fallback)
            return None

        resource_name = (
            f"projects/{self._settings.secret_manager_project_id}"
            f"/secrets/{secret_id}/versions/{version}"
        )
        try:
            client = self._get_gcp_client()
            response = client.access_secret_version(request={"name": resource_name})
            return response.payload.data.decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Secret Manager access failed; falling back to runtime env var.",
                extra={
                    "event_type": "secret_access_fallback",
                    "secret_id": secret_id,
                    "error_type": type(exc).__name__,
                },
            )
            return os.getenv(env_fallback) if env_fallback else None

    def get_pager_webhook_url(self) -> str | None:
        """Returns the synthetic paging webhook URL without exposing it in logs."""
        return self.access_secret(
            secret_id=self._settings.pager_webhook_secret_name,
            env_fallback="PAGER_WEBHOOK_URL",
        )

    def get_sla_ledger_api_key(self) -> str | None:
        """Returns the synthetic SLA ledger API key without exposing it in logs."""
        return self.access_secret(
            secret_id=self._settings.sla_ledger_api_secret_name,
            env_fallback="SLA_LEDGER_API_KEY",
        )


secret_client = SecretManagerClient()
