# Nimbus Commerce Incident & Operations Multi-Agent System (`nimbus-ops-agent`)

> **Synthetic Enterprise Agent Demo:** Built for the *AI in 5 Days* AgentOps project assessment using **Google Agent Development Kit (ADK)**. All company names, services, incidents, runbooks, and accounts are 100% synthetic.

## Problem & Solution

On-call Site Reliability Engineers (SREs) and Operations Managers lose critical minutes during high-severity e-commerce outages correlating telemetry, checking incident timelines, searching runbooks, calculating customer SLA impact, and verifying approval rules before executing rollbacks or issuing credits.

**`nimbus-ops-agent`** automates incident investigation and policy-gated operational remediation with a multi-agent ADK architecture:
- **Parallel Diagnostics (`ParallelAgent`):** Concurrently fetches service telemetry, SLA breach status, incident metadata, and SRE runbooks using fast models (`gemini-2.5-flash`).
- **Self-Evaluation Remediation Loop (`LoopAgent`):** Drafts a schema-validated mitigation plan and audits it with an independent Safety Critic (`gemini-2.5-pro`) for evidence grounding, PII hygiene, and HITL policy compliance.
- **Human-in-the-Loop Execution:** High-stakes mutations (production rollbacks, SEV1 escalations, and SLA credits `>= $100`) pause in code via ADK `FunctionTool(require_confirmation=...)` and `tool_context.request_confirmation(...)`.

## Architecture

```mermaid
flowchart TB
    User([Operator / SRE]) --> Coord["nimbus_ops_coordinator (LlmAgent · Fast Tier)"]
    Coord -->|Investigate| Seq["incident_investigation_pipeline (SequentialAgent)"]
    Coord -->|Execute Mutation| Exec["action_executor_agent (LlmAgent · Fast Tier)"]
    Coord -.->|Async after_agent_callback| Mem[("Persistent Memory + PII Scrubbing")]

    subgraph Seq["Incident Investigation Pipeline"]
        Par["parallel_diagnostics_agent (ParallelAgent)"] --> Loop["remediation_review_loop (LoopAgent)"]
        Par --> Tel["telemetry_analyst_agent (Fast · include_contents=none)"]
        Par --> RB["runbook_researcher_agent (Fast · include_contents=none)"]
        Loop --> Draft["remediation_drafter_agent (Reasoning · output_schema)"]
        Draft --> Critic["remediation_critic_agent (Reasoning · Self-Eval)"]
    end

    Exec --> HITL{"HITL Confirmation Hooks\n(Rollback / SEV1 / Credit >= $100)"}
```

## AgentOps Production Checklist (19 / 19 Criteria)

| Pillar | Criterion | Implementation |
| --- | --- | --- |
| **1. Tool & Interface Design** | 1.1 Comprehensive Docstrings | Google-style docstrings (`Args:` + `Returns:`) on every tool in `nimbus_ops_agent/tools/` |
| | 1.2 Descriptive Naming | Domain-specific `verb_object` names (`fetch_service_telemetry`, `execute_service_rollback`, `issue_customer_sla_credit`, `create_critical_incident_ticket`) |
| | 1.3 Explicit JSON Schemas | Strict Pydantic v2 `BaseModel` (`extra="forbid"`, `Enum`, `Literal`, `Field` regex/bounds) in `schemas.py` + `output_schema=RemediationPlanOutput` |
| | 1.4 Guided Error Handling | Structured `{"status": "error", "error_code": ..., "recovery_hint": ...}` returns + ADK `ReflectAndRetryToolPlugin` + `on_tool_error_callback` |
| **2. Context & Memory** | 2.1 Robust System Instructions | Dedicated `prompts.py` constitutions + ADK `GlobalInstructionPlugin` + `{telemetry_findings?}` state templating |
| | 2.2 History Compaction | `EventsCompactionConfig(compaction_interval=4, overlap_size=1)` + `ContextCacheConfig` + `include_contents="none"` on leaf analysts |
| | 2.3 Persistent Session State | `VertexAiSessionService` / `DatabaseSessionService` + `VertexAiMemoryBankService` / `SqlitePersistentMemoryService` |
| | 2.4 Async Memory Operations | Non-blocking `asyncio.create_task` in `after_agent_callback` + FastAPI `BackgroundTasks` |
| **3. Orchestration & Logic** | 3.1 Multi-Agent Patterns | Coordinator + `SequentialAgent` + `ParallelAgent` + Generator-Critic `LoopAgent` |
| | 3.2 Strategic Model Routing | Config-driven `NIMBUS_FAST_MODEL` (`gemini-2.5-flash`) vs. `NIMBUS_REASONING_MODEL` (`gemini-2.5-pro`) |
| | 3.3 Guardrails & Policy Plugins | `NimbusPolicyGuardrailPlugin(BasePlugin)` (prompt-injection blocking, service allow-list, `$5,000` credit ceiling) + Gemini `SafetySetting` + Critic Loop |
| | 3.4 Human-in-the-Loop Hooks | `ResumabilityConfig(is_resumable=True)`, `FunctionTool(require_confirmation=...)` (boolean & predicates), and `tool_context.request_confirmation(...)` |
| **4. Observability & Tracing** | 4.1 Structured JSON Logging | `JsonStructuredFormatter` + Cloud Logging `StructuredLogHandler` + ADK `LoggingPlugin` (zero `print()` calls) |
| | 4.2 Intent vs. Outcome Capture | Correlated `tool_intent` (`before_tool_callback`) and `tool_outcome` (`after_tool_callback` with `correlation_id` & `latency_ms`) |
| | 4.3 Distributed Tracing | OpenTelemetry `TracerProvider` + `CloudTraceSpanExporter` + custom tool spans + `AdkApp(enable_tracing=True)` + `--trace_to_cloud` |
| | 4.4 PII Redaction | Active Cloud DLP (`deidentify_content`) + deterministic scrubber across logs (`PiiRedactingFilter`), `before_model_callback`, and async memory |
| **5. Infrastructure & CI/CD** | 5.1 Automated Evaluation Suites | Golden `evals/nimbus_ops.evalset.json` + `evals/test_config.json` thresholds + `AgentEvaluator.evaluate` + pytest suite in GitHub Actions |
| | 5.2 Infrastructure as Code | Terraform (`terraform/`) + `Dockerfile` + `deployment/cloudbuild.yaml` + `deployment/deploy_agent_engine.py` + `.github/workflows/ci.yml` |
| | 5.3 Secure Secret Management | `SecretManagerServiceClient.access_secret_version` + Terraform `secret_key_ref` + Cloud Run `--set-secrets` + `.gitignore` & `.env.example` |

## Local Quickstart

```bash
# 1. Create virtual environment and install dependencies
make install

# 2. Configure local environment variables (never commit .env)
cp .env.example .env

# 3. Run offline unit tests & golden evaluation validation
make test
make eval

# 4. Run the interactive ADK Web UI locally with persistent SQLite sessions & Cloud Trace
make web

# 5. Run the FastAPI server locally (binds 127.0.0.1:8080)
make api
```

## Automated Evaluations

Run the golden ADK evaluation suite against Vertex AI:

```bash
# Offline schema & threshold validation (runs in CI)
.venv/bin/python evals/run_evals.py --mode validate

# Live evaluation via ADK CLI
.venv/bin/adk eval nimbus_ops_agent evals/nimbus_ops.evalset.json \
  --config_file_path evals/test_config.json \
  --print_detailed_results
```

## Cloud Deployment (Terraform, `adk deploy`, & `agents-cli`)

### Option A: Provision Infrastructure with Terraform + Cloud Build

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply

# Build and deploy via Cloud Build CI/CD pipeline
gcloud builds submit --config deployment/cloudbuild.yaml .
```

### Option B: Deploy to Vertex AI Agent Engine (`adk deploy` / `agents-cli`)

```bash
# Using Vertex AI Agent Engine deployment script
export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"
export AGENT_ENGINE_STAGING_BUCKET="gs://your-gcp-project-id-nimbus-agent-staging"
.venv/bin/python deployment/deploy_agent_engine.py

# Or via ADK CLI / Google Agents CLI with Cloud Trace enabled
adk deploy agent_engine \
  --project="${GOOGLE_CLOUD_PROJECT}" \
  --region="${GOOGLE_CLOUD_LOCATION}" \
  --staging_bucket="${AGENT_ENGINE_STAGING_BUCKET}" \
  --trace_to_cloud \
  nimbus_ops_agent
```

### Option C: Deploy Directly to Cloud Run

```bash
make deploy-cloudrun
```
