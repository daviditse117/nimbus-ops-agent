"""Loop control tool allowing the safety critic to exit the refinement LoopAgent."""

from __future__ import annotations

from typing import Any
from google.adk.tools import ToolContext
from pydantic import ValidationError

from nimbus_ops_agent.observability.pii_redactor import redact_text
from nimbus_ops_agent.observability.tracing import trace_operation
from nimbus_ops_agent.schemas import RemediationApprovalInput


def approve_remediation_plan(
    plan_summary: str,
    confidence_score: float,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Marks the remediation plan as safety-verified and exits the critic review loop.

    Call this tool ONLY when the drafted remediation plan satisfies every safety,
    grounding, PII, and human-in-the-loop review criterion.

    Args:
        plan_summary: Concise, PII-free summary of the approved mitigation plan
            (between 10 and 1000 characters).
        confidence_score: Critic confidence score between ``0.0`` and ``1.0``.
        tool_context: ADK runtime ``ToolContext`` used to persist approval state
            and signal ``actions.escalate = True`` to terminate the LoopAgent.

    Returns:
        Dictionary with ``status`` (``"ok"`` or ``"error"``) and the recorded
        approval metadata, or ``error_message`` and ``recovery_hint`` on failure.
    """
    with trace_operation(
        "tool.approve_remediation_plan",
        {"nimbus.confidence_score": confidence_score},
    ):
        try:
            validated = RemediationApprovalInput(
                plan_summary=redact_text(plan_summary.strip()),
                confidence_score=confidence_score,
            )
        except ValidationError as exc:
            return {
                "status": "error",
                "error_code": "INVALID_APPROVAL_INPUT",
                "error_message": f"Invalid approval parameters: {exc.errors()[0]['msg']}",
                "recovery_hint": (
                    "Please retry with a plan_summary of 10-1000 characters and "
                    "confidence_score between 0.0 and 1.0."
                ),
            }

        tool_context.state["approved_remediation_summary"] = validated.plan_summary
        tool_context.state["remediation_confidence_score"] = round(
            float(validated.confidence_score), 3
        )
        tool_context.actions.escalate = True

        return {
            "status": "ok",
            "approved": True,
            "confidence_score": round(float(validated.confidence_score), 3),
            "summary": validated.plan_summary,
        }
