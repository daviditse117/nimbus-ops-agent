"""Strictly synthetic Nimbus Commerce operational fixtures for local & demo runs."""

from __future__ import annotations

from typing import Any

SERVICE_TELEMETRY: dict[str, dict[str, Any]] = {
    "checkout-api": {
        "service_name": "checkout-api",
        "region": "us-central1",
        "current_revision": "v4.19.0",
        "last_known_good_revision": "v4.18.2",
        "error_rate_pct": 8.4,
        "p99_latency_ms": 1840,
        "saturation_cpu_pct": 79.0,
        "recent_deploy_minutes_ago": 18,
        "active_alert": "HIGH_5XX_ERROR_RATE_POST_DEPLOY",
    },
    "payments-gateway": {
        "service_name": "payments-gateway",
        "region": "us-east1",
        "current_revision": "v3.12.1",
        "last_known_good_revision": "v3.12.0",
        "error_rate_pct": 4.9,
        "p99_latency_ms": 2450,
        "saturation_cpu_pct": 64.0,
        "recent_deploy_minutes_ago": 42,
        "active_alert": "UPSTREAM_PROCESSOR_TIMEOUT",
    },
    "inventory-sync": {
        "service_name": "inventory-sync",
        "region": "us-central1",
        "current_revision": "v2.8.4",
        "last_known_good_revision": "v2.8.3",
        "error_rate_pct": 0.4,
        "p99_latency_ms": 310,
        "saturation_cpu_pct": 41.0,
        "recent_deploy_minutes_ago": 1240,
        "active_alert": "NONE",
    },
    "order-fulfillment": {
        "service_name": "order-fulfillment",
        "region": "europe-west1",
        "current_revision": "v5.3.0",
        "last_known_good_revision": "v5.2.9",
        "error_rate_pct": 2.1,
        "p99_latency_ms": 960,
        "saturation_cpu_pct": 83.0,
        "recent_deploy_minutes_ago": 115,
        "active_alert": "PUBSUB_BACKLOG_GROWING",
    },
}

INCIDENT_RECORDS: dict[str, dict[str, Any]] = {
    "INC-2026-1001": {
        "incident_id": "INC-2026-1001",
        "service_name": "checkout-api",
        "severity": "SEV1",
        "status": "INVESTIGATING",
        "impacted_region": "us-central1",
        "started_minutes_ago": 22,
        "downtime_minutes": 22,
        "summary": "Checkout HTTP 503 spike immediately following v4.19.0 rollout.",
        "suspected_symptom": "error_rate_surge",
        "affected_accounts": ["ACC-10420", "ACC-20915"],
    },
    "INC-2026-1002": {
        "incident_id": "INC-2026-1002",
        "service_name": "payments-gateway",
        "severity": "SEV2",
        "status": "MITIGATING",
        "impacted_region": "us-east1",
        "started_minutes_ago": 45,
        "downtime_minutes": 38,
        "summary": "Elevated authorization timeouts on regional card gateway.",
        "suspected_symptom": "payment_timeout",
        "affected_accounts": ["ACC-30511"],
    },
}

RUNBOOK_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    ("checkout-api", "error_rate_surge"): {
        "runbook_id": "RB-CHK-001",
        "title": "Checkout API Post-Deploy 5xx Surge Mitigation",
        "owner_team": "Checkout SRE",
        "steps": [
            "Confirm 5xx error rate exceeds 2.0% and correlates with a recent rollout.",
            "Verify last known good revision health in staging telemetry.",
            "Request explicit SRE approval and execute rollback to last known good revision.",
            "Monitor p99 latency (<400ms) and 5xx error rate (<0.5%) for 10 minutes post-rollback.",
            "Assess Enterprise SLA impact and queue approved credits if downtime >= 15 minutes.",
        ],
        "rollback_recommended": True,
        "requires_human_approval": True,
    },
    ("checkout-api", "latency_spike"): {
        "runbook_id": "RB-CHK-002",
        "title": "Checkout API Latency Degradation",
        "owner_team": "Checkout SRE",
        "steps": [
            "Inspect database connection pool saturation and cache hit ratio.",
            "Enable read-replica failover if primary CPU exceeds 80%.",
            "Scale Cloud Run / GKE replicas by +50% and confirm p99 drops below 500ms.",
        ],
        "rollback_recommended": False,
        "requires_human_approval": False,
    },
    ("payments-gateway", "payment_timeout"): {
        "runbook_id": "RB-PAY-004",
        "title": "Payments Gateway Upstream Timeout Failover",
        "owner_team": "Payments Platform",
        "steps": [
            "Verify circuit breaker state for primary card processor.",
            "Drain regional traffic to secondary gateway endpoint after operator confirmation.",
            "Reconcile idempotency keys to ensure zero duplicate customer charges.",
        ],
        "rollback_recommended": True,
        "requires_human_approval": True,
    },
    ("order-fulfillment", "queue_backlog"): {
        "runbook_id": "RB-ORD-007",
        "title": "Order Fulfillment Worker Backlog Recovery",
        "owner_team": "Fulfillment Engineering",
        "steps": [
            "Check dead-letter topic volume and poison-pill message count.",
            "Scale consumer worker concurrency from 16 to 48 pods.",
            "Verify backlog age falls below 120 seconds.",
        ],
        "rollback_recommended": False,
        "requires_human_approval": False,
    },
}

SLA_POLICY_BY_TIER: dict[str, dict[str, Any]] = {
    "enterprise": {
        "breach_threshold_minutes": 15,
        "base_credit_usd": 250.0,
        "per_extra_minute_usd": 10.0,
        "sla_target_pct": 99.99,
    },
    "growth": {
        "breach_threshold_minutes": 30,
        "base_credit_usd": 75.0,
        "per_extra_minute_usd": 3.0,
        "sla_target_pct": 99.95,
    },
    "standard": {
        "breach_threshold_minutes": 60,
        "base_credit_usd": 25.0,
        "per_extra_minute_usd": 1.0,
        "sla_target_pct": 99.9,
    },
}

CREATED_TICKETS: list[dict[str, Any]] = []
ISSUED_CREDITS: list[dict[str, Any]] = []
EXECUTED_ROLLBACKS: list[dict[str, Any]] = []
