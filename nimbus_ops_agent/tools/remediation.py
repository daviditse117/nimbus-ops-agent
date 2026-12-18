"""High-stakes operational tools protected by Human-in-the-Loop confirmation hooks."""

from __future__ import annotations

import uuid
from typing import Any
from google.adk.tools import FunctionTool, ToolContext
from pydantic import ValidationError

from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.data.synthetic_store import (
    CREATED_TICKETS,
    EXECUTED_ROLLBACKS,
    INCIDENT_RECORDS,
    ISSUED_CREDITS,
    SERVICE_TELEMETRY,
)
from nimbus_ops_agent.observability.pii_redactor import redact_text
from nimbus_ops_agent.observability.tracing import trace_operation
from nimbus_ops_agent.schemas import (
    CreateIncidentInput,
    IncidentSeverity,
    RollbackExecutionInput,
    ServiceName,
    SlaCreditInput,
)
from nimbus_ops_agent.secrets.secret_manager import secret_client

_VALID_SERVICES = ", ".join(s.value for s in ServiceName)


def _credit_requires_approval(
    account_id: str,
    incident_id: str,
    amount_usd: float,
    reason: str,
) -> bool:
    """Policy predicate requiring human approval for credits >= configured threshold."""
    del account_id, incident_id, reason
    try:
        return float(amount_usd) >= SETTINGS.max_auto_credit_usd
    except (TypeError, ValueError):
        return True


def _is_sev1_incident(
    service_name: str,
    severity: str,
    summary: str,
    impacted_region: str,
) -> bool:
    """Policy predicate requiring human confirmation before paging SEV1 on-call."""
    del service_name, summary, impacted_region
    return str(severity).strip().upper() == IncidentSeverity.SEV1.value


def execute_service_rollback(
    service_name: str,
    target_revision: str,
    incident_id: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Executes a production service rollback after explicit human confirmation.

    High-stakes mutation tool. Always stops for human-in-the-loop approval via
    ADK ``require_confirmation=True`` and verifies ``tool_confirmation.confirmed``
    before mutating synthetic deployment state.

    Args:
        service_name: Approved Nimbus Commerce service to roll back.
        target_revision: Stable semantic release version (for example, ``v4.18.2``).
        incident_id: Linked incident identifier in ``INC-YYYY-NNNN`` format.
        tool_context: ADK runtime ``ToolContext`` used to enforce human approval.

    Returns:
        Dictionary with ``status`` (``"ok"``, ``"pending_approval"``,
        ``"rejected"``, or ``"error"``), rollback audit details, or a guided
        ``recovery_hint`` on failure.
    """
    with trace_operation(
        "tool.execute_service_rollback",
        {
            "nimbus.service_name": service_name,
            "nimbus.target_revision": target_revision,
            "nimbus.incident_id": incident_id,
        },
    ):
        try:
            validated = RollbackExecutionInput(
                service_name=service_name,
                target_revision=target_revision.strip(),
                incident_id=incident_id.strip().upper(),
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_ROLLBACK_PARAMS",
                "error_message": f"Invalid rollback request: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    f"Please retry with service_name in ({_VALID_SERVICES}), "
                    "target_revision formatted as vX.Y.Z, and incident_id as INC-YYYY-NNNN."
                ),
            }

        if validated.incident_id not in INCIDENT_RECORDS:
            return {
                "status": "error",
                "error_code": "INCIDENT_NOT_FOUND",
                "error_message": f"Cannot execute rollback for unknown incident '{validated.incident_id}'.",
                "recovery_hint": "Please confirm the incident ID with lookup_incident_record before rolling back.",
            }

        # Explicit HITL verification inside the tool body (defense-in-depth).
        if tool_context is not None:
            confirmation = tool_context.tool_confirmation
            if confirmation is None:
                tool_context.request_confirmation(
                    hint=(
                        f"Approve production rollback of '{validated.service_name.value}' "
                        f"to revision {validated.target_revision} for {validated.incident_id}?"
                    ),
                    payload={
                        "service_name": validated.service_name.value,
                        "target_revision": validated.target_revision,
                        "incident_id": validated.incident_id,
                    },
                )
                return {
                    "status": "pending_approval",
                    "message": (
                        "Human confirmation is required before executing a production rollback. "
                        "Awaiting explicit operator approval."
                    ),
                }
            if not confirmation.confirmed:
                return {
                    "status": "rejected",
                    "message": (
                        f"Operator declined rollback of '{validated.service_name.value}' "
                        f"to {validated.target_revision}."
                    ),
                }

        telemetry = SERVICE_TELEMETRY[validated.service_name.value]
        previous_revision = telemetry["current_revision"]
        telemetry["current_revision"] = validated.target_revision
        telemetry["active_alert"] = "ROLLBACK_IN_PROGRESS_MONITORING"

        audit_entry = {
            "rollback_id": f"RBK-{uuid.uuid4().hex[:8].upper()}",
            "service_name": validated.service_name.value,
            "previous_revision": previous_revision,
            "target_revision": validated.target_revision,
            "incident_id": validated.incident_id,
            "approved_by_human": True,
        }
        EXECUTED_ROLLBACKS.append(audit_entry)
        return {"status": "ok", "rollback": audit_entry}


def issue_customer_sla_credit(
    account_id: str,
    incident_id: str,
    amount_usd: float,
    reason: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Issues a synthetic customer SLA credit with threshold-based HITL approval.

    Credits below ``$100.00`` may execute automatically after schema validation.
    Credits of ``$100.00`` or more require explicit human approval via
    ``require_confirmation=_credit_requires_approval`` and ``request_confirmation``.

    Args:
        account_id: Synthetic customer account ID in ``ACC-NNNNN`` format.
        incident_id: Verified incident identifier in ``INC-YYYY-NNNN`` format.
        amount_usd: Positive credit amount in USD (maximum ``5000.00``).
        reason: PII-free audit justification linking the credit to the SLA breach.
        tool_context: ADK runtime ``ToolContext`` used to enforce human approval.

    Returns:
        Dictionary with ``status`` (``"ok"``, ``"pending_approval"``,
        ``"rejected"``, or ``"error"``), synthetic credit ledger confirmation,
        or a guided ``recovery_hint`` on validation failure.
    """
    with trace_operation(
        "tool.issue_customer_sla_credit",
        {
            "nimbus.account_id": account_id,
            "nimbus.incident_id": incident_id,
            "nimbus.amount_usd": amount_usd,
        },
    ):
        try:
            validated = SlaCreditInput(
                account_id=account_id.strip().upper(),
                incident_id=incident_id.strip().upper(),
                amount_usd=amount_usd,
                reason=redact_text(reason.strip()),
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_CREDIT_PARAMS",
                "error_message": f"Invalid SLA credit request: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    "Please provide account_id (ACC-NNNNN), incident_id (INC-YYYY-NNNN), "
                    "amount_usd (> 0 and <= 5000.00), and a reason of at least 10 characters."
                ),
            }

        if validated.incident_id not in INCIDENT_RECORDS:
            return {
                "status": "error",
                "error_code": "INCIDENT_NOT_FOUND",
                "error_message": f"Incident '{validated.incident_id}' not found in ledger.",
                "recovery_hint": "Please verify the incident ID before issuing an SLA credit.",
            }

        needs_approval = validated.amount_usd >= SETTINGS.max_auto_credit_usd
        if needs_approval and tool_context is not None:
            confirmation = tool_context.tool_confirmation
            if confirmation is None:
                tool_context.request_confirmation(
                    hint=(
                        f"Approve SLA credit of ${validated.amount_usd:.2f} USD for "
                        f"{validated.account_id} ({validated.incident_id})?"
                    ),
                    payload={
                        "account_id": validated.account_id,
                        "incident_id": validated.incident_id,
                        "amount_usd": validated.amount_usd,
                    },
                )
                return {
                    "status": "pending_approval",
                    "message": (
                        f"SLA credit of ${validated.amount_usd:.2f} USD meets or exceeds "
                        f"the ${SETTINGS.max_auto_credit_usd:.2f} approval threshold. "
                        "Awaiting explicit human confirmation."
                    ),
                }
            if not confirmation.confirmed:
                return {
                    "status": "rejected",
                    "message": (
                        f"Operator rejected SLA credit of ${validated.amount_usd:.2f} USD "
                        f"for {validated.account_id}."
                    ),
                }

        # Demonstrate secure Secret Manager retrieval without logging or exposing the credential.
        ledger_api_key = secret_client.get_sla_ledger_api_key()
        auth_mode = "secret_manager_key" if ledger_api_key else "adc_synthetic_ledger"

        credit_record = {
            "credit_id": f"CRD-{uuid.uuid4().hex[:8].upper()}",
            "account_id": validated.account_id,
            "incident_id": validated.incident_id,
            "amount_usd": round(validated.amount_usd, 2),
            "reason": validated.reason,
            "human_approved": needs_approval,
            "ledger_auth_mode": auth_mode,
        }
        ISSUED_CREDITS.append(credit_record)
        return {"status": "ok", "credit": credit_record}


def create_critical_incident_ticket(
    service_name: str,
    severity: str,
    summary: str,
    impacted_region: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Creates a synthetic Nimbus Commerce incident ticket and pages on-call for SEV1.

    SEV1 ticket creation triggers an executive/on-call page and therefore
    requires explicit human confirmation via ``require_confirmation=_is_sev1_incident``.

    Args:
        service_name: Approved Nimbus Commerce service name.
        severity: Incident severity tier (``SEV1``, ``SEV2``, or ``SEV3``).
        summary: Concise operational summary (12-240 characters; PII is scrubbed).
        impacted_region: Cloud region (``us-central1``, ``us-east1``,
            ``europe-west1``, or ``global``).
        tool_context: ADK runtime ``ToolContext`` used to enforce SEV1 confirmation.

    Returns:
        Dictionary with ``status`` (``"ok"``, ``"pending_approval"``,
        ``"rejected"``, or ``"error"``) and created ticket metadata.
    """
    with trace_operation(
        "tool.create_critical_incident_ticket",
        {
            "nimbus.service_name": service_name,
            "nimbus.severity": severity,
            "nimbus.region": impacted_region,
        },
    ):
        scrubbed_summary = redact_text(summary.strip())
        try:
            validated = CreateIncidentInput(
                service_name=service_name,
                severity=severity.strip().upper(),
                summary=scrubbed_summary,
                impacted_region=impacted_region.strip().lower(),
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_INCIDENT_TICKET",
                "error_message": f"Invalid incident ticket fields: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    f"Please retry with service_name in ({_VALID_SERVICES}), "
                    "severity in (SEV1, SEV2, SEV3), a summary of 12-240 chars, and "
                    "impacted_region in (us-central1, us-east1, europe-west1, global)."
                ),
            }

        is_sev1 = validated.severity == IncidentSeverity.SEV1
        if is_sev1 and tool_context is not None:
            confirmation = tool_context.tool_confirmation
            if confirmation is None:
                tool_context.request_confirmation(
                    hint=(
                        f"Confirm opening a SEV1 incident and paging on-call for "
                        f"'{validated.service_name.value}' ({validated.impacted_region})?"
                    ),
                    payload={
                        "service_name": validated.service_name.value,
                        "severity": validated.severity.value,
                        "impacted_region": validated.impacted_region,
                    },
                )
                return {
                    "status": "pending_approval",
                    "message": "SEV1 escalation requires explicit human confirmation before paging on-call.",
                }
            if not confirmation.confirmed:
                return {
                    "status": "rejected",
                    "message": "Operator canceled SEV1 incident creation.",
                }

        webhook_configured = bool(secret_client.get_pager_webhook_url())
        new_id = f"INC-2026-{2000 + len(CREATED_TICKETS) + 1}"
        ticket = {
            "incident_id": new_id,
            "service_name": validated.service_name.value,
            "severity": validated.severity.value,
            "summary": validated.summary,
            "impacted_region": validated.impacted_region,
            "status": "OPEN",
            "pager_notified": is_sev1 and webhook_configured,
        }
        CREATED_TICKETS.append(ticket)
        INCIDENT_RECORDS[new_id] = {
            **ticket,
            "started_minutes_ago": 0,
            "downtime_minutes": 0,
            "suspected_symptom": "error_rate_surge",
            "affected_accounts": [],
        }
        return {"status": "ok", "ticket": ticket}


execute_service_rollback_tool = FunctionTool(
    execute_service_rollback, require_confirmation=True
)
issue_customer_sla_credit_tool = FunctionTool(
    issue_customer_sla_credit, require_confirmation=_credit_requires_approval
)
create_critical_incident_ticket_tool = FunctionTool(
    create_critical_incident_ticket, require_confirmation=_is_sev1_incident
)
