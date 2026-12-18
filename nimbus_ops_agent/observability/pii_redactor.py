"""Active PII & secret redaction for logs, model inputs, and async memory pipelines.

Supports Google Cloud Sensitive Data Protection (Cloud DLP ``deidentify_content``)
when ``GCP_DLP_ENABLED=true`` and always runs deterministic local pattern
scrubbing as defense-in-depth so sensitive values never reach logs or memory.
"""

from __future__ import annotations

import re
from typing import Any

from nimbus_ops_agent.config import AgentSettings, SETTINGS

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "[REDACTED_EMAIL]",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "[REDACTED_SSN]",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "[REDACTED_CREDIT_CARD]",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    ),
    (
        "[REDACTED_PHONE]",
        re.compile(
            r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}(?!\w)"
        ),
    ),
    (
        "[REDACTED_IPV4]",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
        ),
    ),
    (
        "[REDACTED_SECRET]",
        re.compile(
            r"(?:Bearer\s+[A-Za-z0-9._\-]{12,}|AIza[0-9A-Za-z\-_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})"
        ),
    ),
)

_SENSITIVE_KEY_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
    "credit_card",
    "ssn",
    "email",
    "phone",
)


class PiiRedactor:
    """Scrubs PII and credentials using Cloud DLP (when enabled) plus local regexes."""

    def __init__(self, settings: AgentSettings | None = None) -> None:
        self._settings = settings or SETTINGS
        self._dlp_client: Any | None = None

    def _deidentify_with_cloud_dlp(self, text: str) -> str:
        """Calls Google Cloud DLP ``deidentify_content`` when configured."""
        if not self._settings.gcp_dlp_enabled or not text:
            return text
        try:
            if self._dlp_client is None:
                from google.cloud import dlp_v2  # pylint: disable=import-outside-toplevel

                self._dlp_client = dlp_v2.DlpServiceClient()
            parent = f"projects/{self._settings.gcp_project}/locations/global"
            inspect_config = {
                "info_types": [
                    {"name": "EMAIL_ADDRESS"},
                    {"name": "PHONE_NUMBER"},
                    {"name": "CREDIT_CARD_NUMBER"},
                    {"name": "US_SOCIAL_SECURITY_NUMBER"},
                    {"name": "IP_ADDRESS"},
                ]
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = self._dlp_client.deidentify_content(
                request={
                    "parent": parent,
                    "deidentify_config": deidentify_config,
                    "inspect_config": inspect_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception:  # noqa: BLE001
            # Fail safe: deterministic local scrubbing still runs below.
            return text

    def redact_text(self, text: str) -> str:
        """Redacts PII and secret patterns from an arbitrary string."""
        if not text:
            return text
        cleaned = self._deidentify_with_cloud_dlp(text)
        for placeholder, pattern in _PATTERNS:
            cleaned = pattern.sub(placeholder, cleaned)
        return cleaned

    def redact_data(self, payload: Any) -> Any:
        """Recursively redacts strings and sensitive dictionary keys."""
        if isinstance(payload, str):
            return self.redact_text(payload)
        if isinstance(payload, dict):
            redacted: dict[Any, Any] = {}
            for key, value in payload.items():
                key_lower = str(key).lower()
                if any(token in key_lower for token in _SENSITIVE_KEY_SUBSTRINGS):
                    redacted[key] = "[REDACTED_FIELD]"
                else:
                    redacted[key] = self.redact_data(value)
            return redacted
        if isinstance(payload, list):
            return [self.redact_data(item) for item in payload]
        if isinstance(payload, tuple):
            return tuple(self.redact_data(item) for item in payload)
        return payload


pii_redactor = PiiRedactor()


def redact_text(text: str) -> str:
    """Module-level helper to redact PII from text."""
    return pii_redactor.redact_text(text)


def redact_data(payload: Any) -> Any:
    """Module-level helper to recursively redact PII from structured payloads."""
    return pii_redactor.redact_data(payload)
