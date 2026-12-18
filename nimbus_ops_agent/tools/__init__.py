"""Domain-specific diagnostic, remediation, and loop-control tools."""

from nimbus_ops_agent.tools.diagnostics import (
    check_customer_sla_impact,
    fetch_service_telemetry,
    lookup_incident_record,
    search_runbook_knowledge_base,
)
from nimbus_ops_agent.tools.loop_control import approve_remediation_plan
from nimbus_ops_agent.tools.remediation import (
    create_critical_incident_ticket,
    create_critical_incident_ticket_tool,
    execute_service_rollback,
    execute_service_rollback_tool,
    issue_customer_sla_credit,
    issue_customer_sla_credit_tool,
)

__all__ = [
    "approve_remediation_plan",
    "check_customer_sla_impact",
    "create_critical_incident_ticket",
    "create_critical_incident_ticket_tool",
    "execute_service_rollback",
    "execute_service_rollback_tool",
    "fetch_service_telemetry",
    "issue_customer_sla_credit",
    "issue_customer_sla_credit_tool",
    "lookup_incident_record",
    "search_runbook_knowledge_base",
]
