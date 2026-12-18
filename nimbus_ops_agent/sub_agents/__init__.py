"""Sub-agents package exposing multi-agent pipelines and action executors."""

from nimbus_ops_agent.sub_agents.triage_pipeline import (
    action_executor_agent,
    incident_investigation_pipeline,
    parallel_diagnostics_agent,
    remediation_critic_agent,
    remediation_drafter_agent,
    remediation_review_loop,
    runbook_researcher_agent,
    telemetry_analyst_agent,
)

__all__ = [
    "action_executor_agent",
    "incident_investigation_pipeline",
    "parallel_diagnostics_agent",
    "remediation_critic_agent",
    "remediation_drafter_agent",
    "remediation_review_loop",
    "runbook_researcher_agent",
    "telemetry_analyst_agent",
]
