"""Strict Pydantic schemas and enums constraining tool inputs and agent outputs."""

from __future__ import annotations

from enum import Enum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ServiceName(str, Enum):
    """Allow-listed synthetic Nimbus Commerce production services."""

    CHECKOUT_API = "checkout-api"
    PAYMENTS_GATEWAY = "payments-gateway"
    INVENTORY_SYNC = "inventory-sync"
    ORDER_FULFILLMENT = "order-fulfillment"


class SymptomCategory(str, Enum):
    """Supported incident symptom categories for runbook retrieval."""

    LATENCY_SPIKE = "latency_spike"
    ERROR_RATE_SURGE = "error_rate_surge"
    DATABASE_LOCK = "database_lock"
    PAYMENT_TIMEOUT = "payment_timeout"
    QUEUE_BACKLOG = "queue_backlog"


class IncidentSeverity(str, Enum):
    """Operational severity tiers for Nimbus Commerce incidents."""

    SEV1 = "SEV1"
    SEV2 = "SEV2"
    SEV3 = "SEV3"


class CustomerTier(str, Enum):
    """Synthetic customer SLA tiers."""

    ENTERPRISE = "enterprise"
    GROWTH = "growth"
    STANDARD = "standard"


class TelemetryQueryInput(BaseModel):
    """Validated input schema for service telemetry queries."""

    model_config = ConfigDict(extra="forbid")

    service_name: ServiceName = Field(
        ...,
        description="Target Nimbus Commerce service from the approved production catalog.",
    )
    window_minutes: int = Field(
        default=30,
        ge=5,
        le=1440,
        description="Lookback telemetry window in minutes (between 5 and 1440).",
    )


class IncidentLookupInput(BaseModel):
    """Validated input schema for incident record lookups."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(
        ...,
        pattern=r"^INC-\d{4}-\d{4}$",
        description="Canonical incident identifier in INC-YYYY-NNNN format.",
    )


class RunbookSearchInput(BaseModel):
    """Validated input schema for runbook knowledge base searches."""

    model_config = ConfigDict(extra="forbid")

    service_name: ServiceName = Field(
        ...,
        description="Service whose runbooks should be searched.",
    )
    symptom_category: SymptomCategory = Field(
        ...,
        description="Normalized operational symptom category.",
    )


class SlaImpactInput(BaseModel):
    """Validated input schema for customer SLA breach calculations."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(
        ...,
        pattern=r"^INC-\d{4}-\d{4}$",
        description="Canonical incident identifier in INC-YYYY-NNNN format.",
    )
    customer_tier: CustomerTier = Field(
        ...,
        description="Customer contract tier used to calculate SLA credit eligibility.",
    )


class RollbackExecutionInput(BaseModel):
    """Validated input schema for production service rollbacks (HITL-gated)."""

    model_config = ConfigDict(extra="forbid")

    service_name: ServiceName = Field(
        ...,
        description="Service to roll back to a previously verified stable revision.",
    )
    target_revision: str = Field(
        ...,
        pattern=r"^v\d+\.\d+\.\d+$",
        description="Target semantic release revision (for example, v4.18.2).",
    )
    incident_id: str = Field(
        ...,
        pattern=r"^INC-\d{4}-\d{4}$",
        description="Linked incident identifier justifying the rollback.",
    )


class SlaCreditInput(BaseModel):
    """Validated input schema for issuing customer SLA service credits."""

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(
        ...,
        pattern=r"^ACC-\d{5}$",
        description="Synthetic customer account ID in ACC-NNNNN format.",
    )
    incident_id: str = Field(
        ...,
        pattern=r"^INC-\d{4}-\d{4}$",
        description="Incident ID associated with the SLA breach.",
    )
    amount_usd: float = Field(
        ...,
        gt=0.0,
        le=5000.0,
        description="Credit amount in USD (must be > 0 and <= 5000.00).",
    )
    reason: str = Field(
        ...,
        min_length=10,
        max_length=300,
        description="Concise audit reason tying the credit to the verified SLA breach.",
    )


class CreateIncidentInput(BaseModel):
    """Validated input schema for creating a new incident ticket."""

    model_config = ConfigDict(extra="forbid")

    service_name: ServiceName = Field(
        ...,
        description="Impacted Nimbus Commerce service.",
    )
    severity: IncidentSeverity = Field(
        ...,
        description="Incident severity tier (SEV1, SEV2, or SEV3).",
    )
    summary: str = Field(
        ...,
        min_length=12,
        max_length=240,
        description="Single-line operational incident summary (no customer PII).",
    )
    impacted_region: Literal["us-central1", "us-east1", "europe-west1", "global"] = Field(
        ...,
        description="Impacted cloud deployment region.",
    )


class RemediationPlanOutput(BaseModel):
    """Structured remediation plan produced by the reasoning drafter agent."""

    model_config = ConfigDict(extra="forbid")

    incident_summary: str = Field(
        ...,
        min_length=10,
        description="Concise root-cause hypothesis grounded in telemetry and runbooks.",
    )
    suspected_service: ServiceName = Field(
        ...,
        description="Primary service implicated by telemetry and runbook evidence.",
    )
    recommended_steps: list[str] = Field(
        ...,
        min_length=1,
        max_length=8,
        description="Ordered mitigation steps aligned to the verified runbook.",
    )
    requires_human_approval: bool = Field(
        ...,
        description="True whenever any step performs a rollback, SEV1 escalation, or credit >= $100.",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score between 0.0 and 1.0.",
    )


class RemediationApprovalInput(BaseModel):
    """Validated input schema for approving and exiting the critic review loop."""

    model_config = ConfigDict(extra="forbid")

    plan_summary: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="Concise, PII-free summary of the safety-verified mitigation plan.",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Critic confidence score between 0.0 and 1.0.",
    )


class CriticVerdictOutput(BaseModel):
    """Structured self-evaluation verdict returned by the safety critic agent."""

    model_config = ConfigDict(extra="forbid")

    approved: bool = Field(
        ...,
        description="Whether the remediation plan passes safety, accuracy, and policy checks.",
    )
    safety_issues: list[str] = Field(
        default_factory=list,
        description="Policy violations or missing safeguards that must be corrected.",
    )
    revision_instructions: str = Field(
        ...,
        min_length=5,
        description="Actionable feedback for the drafter if not approved, or approval confirmation.",
    )
