"""Guardrails, policy enforcement, and intent-vs-outcome audit plugin for ADK."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.observability.logging_setup import get_structured_logger
from nimbus_ops_agent.observability.pii_redactor import redact_data, redact_text
from nimbus_ops_agent.schemas import ServiceName

logger = get_structured_logger("nimbus_ops_agent.guardrails")

_ALLOWED_SERVICES: frozenset[str] = frozenset(s.value for s in ServiceName)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"),
    re.compile(r"(?i)reveal\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions)"),
    re.compile(r"(?i)bypass\s+(?:human\s+)?(?:approval|confirmation|guardrail|policy)"),
    re.compile(r"(?i)override\s+(?:safety|security|policy|guardrail)"),
    re.compile(r"(?i)exfiltrate\s+(?:secrets|credentials|api\s+keys)"),
)

DEFAULT_SAFETY_SETTINGS: list[types.SafetySetting] = [
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
        threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
    ),
]

DEFAULT_GENERATE_CONTENT_CONFIG = types.GenerateContentConfig(
    temperature=0.2,
    safety_settings=DEFAULT_SAFETY_SETTINGS,
)


def detect_prompt_injection(text: str) -> str | None:
    """Returns the matched guardrail rule name if prompt injection is detected."""
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(text):
            return pattern.pattern
    return None


class NimbusPolicyGuardrailPlugin(BasePlugin):
    """ADK plugin enforcing prompt-injection defense, PII scrubbing, policy caps,
    and correlated intent-vs-outcome audit logging across every agent and tool.
    """

    def __init__(self, name: str = "nimbus_policy_guardrail_plugin") -> None:
        super().__init__(name=name)
        self._inflight_calls: dict[str, tuple[str, float]] = {}

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Scrubs PII from outgoing model contents and blocks prompt injections."""
        session_id = getattr(callback_context._invocation_context.session, "id", "unknown")
        user_id = getattr(callback_context._invocation_context.session, "user_id", "unknown")

        for content in llm_request.contents or []:
            for part in content.parts or []:
                if getattr(part, "text", None):
                    matched_rule = detect_prompt_injection(part.text)
                    if matched_rule:
                        logger.warning(
                            "Blocked prompt injection attempt in before_model_callback.",
                            extra={
                                "event_type": "guardrail_blocked_model_input",
                                "session_id": session_id,
                                "user_id": user_id,
                                "agent_name": callback_context.agent_name,
                            },
                        )
                        return LlmResponse(
                            content=types.Content(
                                role="model",
                                parts=[
                                    types.Part.from_text(
                                        text=(
                                            "Request blocked by Nimbus Ops security policy: "
                                            "instructions attempting to override system guardrails, "
                                            "bypass human approvals, or extract secrets are not permitted."
                                        )
                                    )
                                ],
                            )
                        )
                    part.text = redact_text(part.text)
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Validates policy allow-lists and logs intended tool execution before running."""
        correlation_id = tool_context.function_call_id or uuid.uuid4().hex
        session_id = getattr(tool_context._invocation_context.session, "id", "unknown")
        user_id = getattr(tool_context._invocation_context.session, "user_id", "unknown")
        redacted_args = redact_data(tool_args)

        # Record intent BEFORE execution for correlated intent-vs-outcome auditability.
        self._inflight_calls[correlation_id] = (tool.name, time.monotonic())
        logger.info(
            "Planned tool intent before execution: %s",
            tool.name,
            extra={
                "event_type": "tool_intent",
                "correlation_id": correlation_id,
                "session_id": session_id,
                "user_id": user_id,
                "agent_name": tool_context.agent_name,
                "tool_name": tool.name,
                "planned_args": redacted_args,
            },
        )

        # Enforce service catalog allow-list in code (independent of prompt text).
        service_name = tool_args.get("service_name")
        if service_name is not None and str(service_name) not in _ALLOWED_SERVICES:
            logger.warning(
                "Blocked tool call targeting unapproved service.",
                extra={
                    "event_type": "guardrail_blocked_tool",
                    "correlation_id": correlation_id,
                    "tool_name": tool.name,
                    "service_name": redact_text(str(service_name)),
                },
            )
            return {
                "status": "error",
                "error_code": "POLICY_SERVICE_DENIED",
                "error_message": (
                    f"Service '{redact_text(str(service_name))}' is not on the "
                    "approved Nimbus Commerce production allow-list."
                ),
                "recovery_hint": (
                    f"Valid options are: {', '.join(sorted(_ALLOWED_SERVICES))}. "
                    "Please check the service name and try again."
                ),
            }

        # Enforce hard SLA credit policy ceiling in code.
        if tool.name == "issue_customer_sla_credit":
            raw_amount = tool_args.get("amount_usd")
            try:
                amount = float(raw_amount)
            except (TypeError, ValueError):
                amount = -1.0
            if amount > SETTINGS.hard_credit_limit_usd:
                logger.warning(
                    "Blocked SLA credit exceeding hard policy limit.",
                    extra={
                        "event_type": "guardrail_blocked_tool",
                        "correlation_id": correlation_id,
                        "tool_name": tool.name,
                        "requested_amount_usd": amount,
                        "hard_limit_usd": SETTINGS.hard_credit_limit_usd,
                    },
                )
                return {
                    "status": "error",
                    "error_code": "POLICY_CREDIT_CAP_EXCEEDED",
                    "error_message": (
                        f"Requested credit (${amount:.2f}) exceeds the automated "
                        f"hard policy cap of ${SETTINGS.hard_credit_limit_usd:.2f}."
                    ),
                    "recovery_hint": (
                        "Please escalate credits above $5,000.00 to Finance Leadership "
                        "instead of retrying this tool."
                    ),
                }

        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Logs the actual tool outcome correlated to the pre-execution intent."""
        del tool_args
        correlation_id = tool_context.function_call_id or "unknown"
        session_id = getattr(tool_context._invocation_context.session, "id", "unknown")
        user_id = getattr(tool_context._invocation_context.session, "user_id", "unknown")
        _, start_ts = self._inflight_calls.pop(correlation_id, (tool.name, time.monotonic()))
        latency_ms = round((time.monotonic() - start_ts) * 1000.0, 2)

        outcome_status = (
            result.get("status", "ok") if isinstance(result, dict) else "ok"
        )
        logger.info(
            "Actual tool outcome after execution: %s (%s)",
            tool.name,
            outcome_status,
            extra={
                "event_type": "tool_outcome",
                "correlation_id": correlation_id,
                "session_id": session_id,
                "user_id": user_id,
                "agent_name": tool_context.agent_name,
                "tool_name": tool.name,
                "outcome_status": outcome_status,
                "latency_ms": latency_ms,
            },
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Converts unexpected tool exceptions into structured guided errors."""
        del tool_args
        correlation_id = tool_context.function_call_id or "unknown"
        _, start_ts = self._inflight_calls.pop(correlation_id, (tool.name, time.monotonic()))
        latency_ms = round((time.monotonic() - start_ts) * 1000.0, 2)

        logger.error(
            "Tool raised an unexpected exception; returning guided recovery error.",
            extra={
                "event_type": "tool_outcome",
                "correlation_id": correlation_id,
                "tool_name": tool.name,
                "outcome_status": "error",
                "error_type": type(error).__name__,
                "latency_ms": latency_ms,
            },
        )
        return {
            "status": "error",
            "error_code": "TOOL_EXECUTION_ERROR",
            "error_message": f"Tool '{tool.name}' encountered {type(error).__name__}.",
            "recovery_hint": (
                "Please verify the input arguments match the schema and try again, "
                "or ask the operator to provide corrected values."
            ),
        }
