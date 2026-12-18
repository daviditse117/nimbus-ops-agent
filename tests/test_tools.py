"""Unit tests for diagnostic, remediation, HITL, and loop-control tools."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from nimbus_ops_agent.data.synthetic_store import (
    CREATED_TICKETS,
    EXECUTED_ROLLBACKS,
    ISSUED_CREDITS,
    SERVICE_TELEMETRY,
)
from nimbus_ops_agent.tools import (
    approve_remediation_plan,
    check_customer_sla_impact,
    create_critical_incident_ticket,
    create_critical_incident_ticket_tool,
    execute_service_rollback,
    execute_service_rollback_tool,
    fetch_service_telemetry,
    issue_customer_sla_credit,
    issue_customer_sla_credit_tool,
    lookup_incident_record,
    search_runbook_knowledge_base,
)


def _make_tool_context(confirmed: bool | None = None) -> MagicMock:
    ctx = MagicMock()
    ctx.state = {}
    ctx.actions = SimpleNamespace(escalate=False)
    if confirmed is None:
        ctx.tool_confirmation = None
    else:
        ctx.tool_confirmation = SimpleNamespace(confirmed=confirmed)
    return ctx


def test_fetch_service_telemetry_valid_and_guided_error() -> None:
    ok = fetch_service_telemetry("checkout-api", window_minutes=30)
    assert ok["status"] == "ok"
    assert ok["telemetry"]["service_name"] == "checkout-api"

    bad = fetch_service_telemetry("unknown-svc", window_minutes=30)
    assert bad["status"] == "error"
    assert "recovery_hint" in bad
    assert "checkout-api" in bad["recovery_hint"]


def test_lookup_incident_record_and_sla_impact() -> None:
    inc = lookup_incident_record("INC-2026-1001")
    assert inc["status"] == "ok"
    assert inc["incident"]["severity"] == "SEV1"

    bad = lookup_incident_record("BAD-ID")
    assert bad["status"] == "error"
    assert "INC-YYYY-NNNN" in bad["recovery_hint"]

    sla = check_customer_sla_impact("INC-2026-1001", "enterprise")
    assert sla["status"] == "ok"
    assert sla["sla_breached"] is True
    assert sla["recommended_credit_usd"] == 320.0
    assert sla["requires_human_approval"] is True


def test_search_runbook_knowledge_base() -> None:
    found = search_runbook_knowledge_base("checkout-api", "error_rate_surge")
    assert found["status"] == "ok"
    assert found["runbook"]["runbook_id"] == "RB-CHK-001"

    missing = search_runbook_knowledge_base("inventory-sync", "database_lock")
    assert missing["status"] == "error"
    assert "recovery_hint" in missing


def test_rollback_enforces_hitl_confirmation() -> None:
    assert execute_service_rollback_tool._require_confirmation is True

    original_rev = SERVICE_TELEMETRY["checkout-api"]["current_revision"]
    try:
        pending_ctx = _make_tool_context(confirmed=None)
        pending = execute_service_rollback(
            "checkout-api", "v4.18.2", "INC-2026-1001", tool_context=pending_ctx
        )
        assert pending["status"] == "pending_approval"
        pending_ctx.request_confirmation.assert_called_once()

        rejected_ctx = _make_tool_context(confirmed=False)
        rejected = execute_service_rollback(
            "checkout-api", "v4.18.2", "INC-2026-1001", tool_context=rejected_ctx
        )
        assert rejected["status"] == "rejected"

        approved_ctx = _make_tool_context(confirmed=True)
        approved = execute_service_rollback(
            "checkout-api", "v4.18.2", "INC-2026-1001", tool_context=approved_ctx
        )
        assert approved["status"] == "ok"
        assert approved["rollback"]["target_revision"] == "v4.18.2"
        assert len(EXECUTED_ROLLBACKS) >= 1
    finally:
        SERVICE_TELEMETRY["checkout-api"]["current_revision"] = original_rev


def test_sla_credit_threshold_predicate_and_hitl() -> None:
    predicate = issue_customer_sla_credit_tool._require_confirmation
    assert callable(predicate)
    assert predicate("ACC-10420", "INC-2026-1001", 50.0, "Minor latency breach") is False
    assert predicate("ACC-10420", "INC-2026-1001", 250.0, "Major SEV1 breach") is True

    # Under $100 executes cleanly without blocking on confirmation.
    low_ctx = _make_tool_context(confirmed=None)
    low_res = issue_customer_sla_credit(
        "ACC-10420",
        "INC-2026-1001",
        50.0,
        "Verified minor SLA delay credit",
        tool_context=low_ctx,
    )
    assert low_res["status"] == "ok"
    assert low_res["credit"]["human_approved"] is False

    # >= $100 pauses for human approval when unconfirmed.
    high_ctx = _make_tool_context(confirmed=None)
    high_res = issue_customer_sla_credit(
        "ACC-10420",
        "INC-2026-1001",
        320.0,
        "Enterprise SEV1 downtime SLA breach",
        tool_context=high_ctx,
    )
    assert high_res["status"] == "pending_approval"
    high_ctx.request_confirmation.assert_called_once()
    assert len(ISSUED_CREDITS) >= 1


def test_create_incident_ticket_sev1_hitl_and_pii_scrubbing() -> None:
    predicate = create_critical_incident_ticket_tool._require_confirmation
    assert callable(predicate)
    assert predicate("checkout-api", "SEV1", "Major outage", "us-central1") is True
    assert predicate("checkout-api", "SEV3", "Minor latency", "us-central1") is False

    ctx = _make_tool_context(confirmed=True)
    res = create_critical_incident_ticket(
        service_name="checkout-api",
        severity="SEV2",
        summary="Checkout retries reported by alice@example.com from 10.20.30.40",
        impacted_region="us-central1",
        tool_context=ctx,
    )
    assert res["status"] == "ok"
    assert "alice@example.com" not in res["ticket"]["summary"]
    assert "[REDACTED_EMAIL]" in res["ticket"]["summary"]
    assert len(CREATED_TICKETS) >= 1


def test_approve_remediation_plan_escalates_loop() -> None:
    ctx = _make_tool_context()
    res = approve_remediation_plan(
        plan_summary="Roll back checkout-api to v4.18.2 after operator confirmation.",
        confidence_score=0.92,
        tool_context=ctx,
    )
    assert res["status"] == "ok"
    assert ctx.actions.escalate is True
    assert ctx.state["remediation_confidence_score"] == 0.92
