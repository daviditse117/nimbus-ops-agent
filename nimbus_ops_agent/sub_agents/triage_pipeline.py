"""Multi-agent orchestration sub-agents with strategic Flash vs. Pro routing."""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent

from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.guardrails.plugins import DEFAULT_GENERATE_CONTENT_CONFIG
from nimbus_ops_agent.prompts import (
    ACTION_EXECUTOR_INSTRUCTION,
    REMEDIATION_CRITIC_INSTRUCTION,
    REMEDIATION_DRAFTER_INSTRUCTION,
    RUNBOOK_RESEARCHER_INSTRUCTION,
    TELEMETRY_ANALYST_INSTRUCTION,
)
from nimbus_ops_agent.schemas import RemediationPlanOutput
from nimbus_ops_agent.tools import (
    approve_remediation_plan,
    check_customer_sla_impact,
    create_critical_incident_ticket_tool,
    execute_service_rollback_tool,
    fetch_service_telemetry,
    issue_customer_sla_credit_tool,
    lookup_incident_record,
    search_runbook_knowledge_base,
)

# ---------------------------------------------------------------------------
# Parallel Diagnostics Stage (Fast Model Tier: low-latency tool execution)
# Uses include_contents="none" to prevent conversation bloat in leaf analysts.
# ---------------------------------------------------------------------------
telemetry_analyst_agent = LlmAgent(
    name="telemetry_analyst_agent",
    model=SETTINGS.models.fast_model,
    description=(
        "Fast diagnostic specialist that queries live service telemetry and "
        "calculates customer SLA breach impact."
    ),
    instruction=TELEMETRY_ANALYST_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    include_contents="none",
    tools=[fetch_service_telemetry, check_customer_sla_impact],
    output_key="telemetry_findings",
)

runbook_researcher_agent = LlmAgent(
    name="runbook_researcher_agent",
    model=SETTINGS.models.fast_model,
    description=(
        "Fast incident specialist that retrieves canonical incident records "
        "and verified SRE mitigation runbooks."
    ),
    instruction=RUNBOOK_RESEARCHER_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    include_contents="none",
    tools=[lookup_incident_record, search_runbook_knowledge_base],
    output_key="runbook_findings",
)

parallel_diagnostics_agent = ParallelAgent(
    name="parallel_diagnostics_agent",
    description=(
        "Executes telemetry/SLA analysis and incident/runbook retrieval "
        "concurrently to minimize triage latency."
    ),
    sub_agents=[telemetry_analyst_agent, runbook_researcher_agent],
)

# ---------------------------------------------------------------------------
# Self-Evaluation Remediation Loop (Reasoning Model Tier: synthesis & critique)
# ---------------------------------------------------------------------------
remediation_drafter_agent = LlmAgent(
    name="remediation_drafter_agent",
    model=SETTINGS.models.reasoning_model,
    description=(
        "Reasoning architect that synthesizes telemetry and runbook evidence "
        "into a schema-validated remediation plan."
    ),
    instruction=REMEDIATION_DRAFTER_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    output_schema=RemediationPlanOutput,
    output_key="remediation_draft",
)

remediation_critic_agent = LlmAgent(
    name="remediation_critic_agent",
    model=SETTINGS.models.reasoning_model,
    description=(
        "Self-evaluation safety critic that audits the drafted plan for "
        "grounding, HITL enforcement, and PII hygiene before approving."
    ),
    instruction=REMEDIATION_CRITIC_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    tools=[approve_remediation_plan],
    output_key="critic_feedback",
)

remediation_review_loop = LoopAgent(
    name="remediation_review_loop",
    description=(
        "Generator-critic self-evaluation loop that refines the remediation "
        "plan until all safety and grounding checks pass (max 3 iterations)."
    ),
    sub_agents=[remediation_drafter_agent, remediation_critic_agent],
    max_iterations=3,
)

incident_investigation_pipeline = SequentialAgent(
    name="incident_investigation_pipeline",
    description=(
        "End-to-end incident investigation workflow: concurrent evidence "
        "gathering followed by generator-critic remediation planning."
    ),
    sub_agents=[parallel_diagnostics_agent, remediation_review_loop],
)

# ---------------------------------------------------------------------------
# Policy-Gated Action Executor (Fast Model Tier + HITL Confirmation Hooks)
# ---------------------------------------------------------------------------
action_executor_agent = LlmAgent(
    name="action_executor_agent",
    model=SETTINGS.models.fast_model,
    description=(
        "Executes policy-gated operational mutations (service rollbacks, "
        "customer SLA credits, and incident tickets) with human confirmation."
    ),
    instruction=ACTION_EXECUTOR_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    tools=[
        execute_service_rollback_tool,
        issue_customer_sla_credit_tool,
        create_critical_incident_ticket_tool,
    ],
)
