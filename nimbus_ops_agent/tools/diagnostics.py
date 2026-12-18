"""Read-only diagnostic tools with strict Pydantic validation and guided errors."""

from __future__ import annotations

from typing import Any
from pydantic import ValidationError

from nimbus_ops_agent.data.synthetic_store import (
    INCIDENT_RECORDS,
    RUNBOOK_CATALOG,
    SERVICE_TELEMETRY,
    SLA_POLICY_BY_TIER,
)
from nimbus_ops_agent.observability.tracing import trace_operation
from nimbus_ops_agent.schemas import (
    CustomerTier,
    IncidentLookupInput,
    RunbookSearchInput,
    ServiceName,
    SlaImpactInput,
    SymptomCategory,
    TelemetryQueryInput,
)

_VALID_SERVICES = ", ".join(s.value for s in ServiceName)
_VALID_SYMPTOMS = ", ".join(s.value for s in SymptomCategory)
_VALID_TIERS = ", ".join(t.value for t in CustomerTier)


def fetch_service_telemetry(
    service_name: str,
    window_minutes: int = 30,
) -> dict[str, Any]:
    """Fetches synthetic error rate, latency, CPU saturation, and rollout metadata.

    Use this tool during incident triage to inspect live operational health and
    compare the currently deployed release against the last known good revision.

    Args:
        service_name: Approved Nimbus Commerce service name. Valid options are
            ``checkout-api``, ``payments-gateway``, ``inventory-sync``, or
            ``order-fulfillment``.
        window_minutes: Lookback window in minutes (integer between 5 and 1440;
            defaults to 30).

    Returns:
        Dictionary with ``status`` (``"ok"`` or ``"error"``). On success,
        includes ``telemetry`` with ``error_rate_pct``, ``p99_latency_ms``,
        ``current_revision``, ``last_known_good_revision``, and ``active_alert``.
        On error, includes ``error_message`` and ``recovery_hint``.
    """
    with trace_operation(
        "tool.fetch_service_telemetry",
        {"nimbus.service_name": service_name, "nimbus.window_minutes": window_minutes},
    ):
        try:
            validated = TelemetryQueryInput(
                service_name=service_name, window_minutes=window_minutes
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_TELEMETRY_QUERY",
                "error_message": f"Invalid telemetry query parameters: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    f"Please retry with a valid service_name ({_VALID_SERVICES}) "
                    "and window_minutes between 5 and 1440."
                ),
            }

        snapshot = SERVICE_TELEMETRY.get(validated.service_name.value)
        if not snapshot:
            return {
                "status": "error",
                "error_code": "SERVICE_NOT_FOUND",
                "error_message": f"No telemetry stream found for '{validated.service_name.value}'.",
                "recovery_hint": f"Valid values are: {_VALID_SERVICES}. Please check the service name.",
            }

        return {
            "status": "ok",
            "window_minutes": validated.window_minutes,
            "telemetry": dict(snapshot),
        }


def lookup_incident_record(incident_id: str) -> dict[str, Any]:
    """Retrieves an active or historical synthetic incident record by ID.

    Use this tool whenever an operator references an incident identifier so that
    downstream root-cause analysis and SLA calculations are grounded in official
    incident metadata.

    Args:
        incident_id: Canonical incident identifier in ``INC-YYYY-NNNN`` format
            (for example, ``INC-2026-1001``).

    Returns:
        Dictionary with ``status`` (``"ok"`` or ``"error"``). On success,
        includes ``incident`` containing severity, status, impacted region,
        downtime minutes, suspected symptom, and affected synthetic accounts.
        On error, includes ``error_message`` and ``recovery_hint``.
    """
    with trace_operation(
        "tool.lookup_incident_record", {"nimbus.incident_id": incident_id}
    ):
        try:
            validated = IncidentLookupInput(incident_id=incident_id.strip().upper())
        except ValidationError:
            return {
                "status": "error",
                "error_code": "INVALID_INCIDENT_ID",
                "error_message": f"Incident ID '{incident_id}' does not match INC-YYYY-NNNN.",
                "recovery_hint": (
                    "Please ask the operator to confirm the canonical incident ID "
                    "in INC-YYYY-NNNN format (for example, INC-2026-1001)."
                ),
            }

        record = INCIDENT_RECORDS.get(validated.incident_id)
        if not record:
            known_ids = ", ".join(sorted(INCIDENT_RECORDS.keys()))
            return {
                "status": "error",
                "error_code": "INCIDENT_NOT_FOUND",
                "error_message": f"Incident '{validated.incident_id}' was not found.",
                "recovery_hint": (
                    f"Known synthetic incidents in this environment are: {known_ids}. "
                    "Please ask the operator to verify the incident ID or create a new ticket."
                ),
            }

        return {"status": "ok", "incident": dict(record)}


def search_runbook_knowledge_base(
    service_name: str,
    symptom_category: str,
) -> dict[str, Any]:
    """Searches the Nimbus Commerce SRE runbook catalog for mitigation steps.

    Use this tool after identifying the impacted service and symptom category to
    retrieve verified mitigation steps and rollback guidance.

    Args:
        service_name: Approved Nimbus Commerce service name (``checkout-api``,
            ``payments-gateway``, ``inventory-sync``, or ``order-fulfillment``).
        symptom_category: Normalized operational symptom category. Valid values
            are ``latency_spike``, ``error_rate_surge``, ``database_lock``,
            ``payment_timeout``, or ``queue_backlog``.

    Returns:
        Dictionary with ``status`` (``"ok"`` or ``"error"``). On success,
        includes ``runbook`` with ``runbook_id``, ``title``, ``steps``, and
        ``requires_human_approval``. On error, includes ``error_message`` and
        ``recovery_hint``.
    """
    with trace_operation(
        "tool.search_runbook_knowledge_base",
        {
            "nimbus.service_name": service_name,
            "nimbus.symptom_category": symptom_category,
        },
    ):
        try:
            validated = RunbookSearchInput(
                service_name=service_name, symptom_category=symptom_category
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_RUNBOOK_QUERY",
                "error_message": f"Invalid runbook query: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    f"Please retry with service_name in ({_VALID_SERVICES}) and "
                    f"symptom_category in ({_VALID_SYMPTOMS})."
                ),
            }

        key = (validated.service_name.value, validated.symptom_category.value)
        runbook = RUNBOOK_CATALOG.get(key)
        if not runbook:
            available_for_service = [
                sym for svc, sym in RUNBOOK_CATALOG if svc == validated.service_name.value
            ]
            suggestion = (
                f"Available symptom runbooks for {validated.service_name.value}: "
                f"{', '.join(available_for_service)}."
                if available_for_service
                else "No dedicated runbook exists for this service yet; escalate to SRE on-call."
            )
            return {
                "status": "error",
                "error_code": "RUNBOOK_NOT_FOUND",
                "error_message": (
                    f"No runbook matched service='{validated.service_name.value}' "
                    f"and symptom='{validated.symptom_category.value}'."
                ),
                "recovery_hint": f"{suggestion} Please retry with one of the listed symptoms.",
            }

        return {"status": "ok", "runbook": dict(runbook)}


def check_customer_sla_impact(
    incident_id: str,
    customer_tier: str,
) -> dict[str, Any]:
    """Calculates synthetic SLA breach status and recommended credit amount.

    Use this tool to determine whether an incident exceeded the contract
    downtime threshold for a given customer tier and whether any recommended
    SLA credit requires human-in-the-loop approval.

    Args:
        incident_id: Canonical incident ID in ``INC-YYYY-NNNN`` format.
        customer_tier: Contract tier (``enterprise``, ``growth``, or
            ``standard``).

    Returns:
        Dictionary with ``status`` (``"ok"`` or ``"error"``). On success,
        includes ``sla_breached`` (bool), ``downtime_minutes``,
        ``recommended_credit_usd``, and ``requires_human_approval`` (bool).
    """
    with trace_operation(
        "tool.check_customer_sla_impact",
        {"nimbus.incident_id": incident_id, "nimbus.customer_tier": customer_tier},
    ):
        try:
            validated = SlaImpactInput(
                incident_id=incident_id.strip().upper(),
                customer_tier=customer_tier.strip().lower(),
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_SLA_QUERY",
                "error_message": f"Invalid SLA impact parameters: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    f"Please provide an incident_id in INC-YYYY-NNNN format and "
                    f"customer_tier in ({_VALID_TIERS})."
                ),
            }

        incident = INCIDENT_RECORDS.get(validated.incident_id)
        if not incident:
            return {
                "status": "error",
                "error_code": "INCIDENT_NOT_FOUND",
                "error_message": f"Cannot evaluate SLA impact; incident '{validated.incident_id}' does not exist.",
                "recovery_hint": "Please verify the incident ID via lookup_incident_record and try again.",
            }

        policy = SLA_POLICY_BY_TIER[validated.customer_tier.value]
        downtime = int(incident["downtime_minutes"])
        threshold = int(policy["breach_threshold_minutes"])
        breached = downtime >= threshold

        recommended_credit = 0.0
        if breached:
            extra_minutes = max(0, downtime - threshold)
            recommended_credit = round(
                float(policy["base_credit_usd"])
                + extra_minutes * float(policy["per_extra_minute_usd"]),
                2,
            )

        return {
            "status": "ok",
            "incident_id": validated.incident_id,
            "customer_tier": validated.customer_tier.value,
            "downtime_minutes": downtime,
            "breach_threshold_minutes": threshold,
            "sla_breached": breached,
            "recommended_credit_usd": recommended_credit,
            "requires_human_approval": recommended_credit >= 100.0,
        }
