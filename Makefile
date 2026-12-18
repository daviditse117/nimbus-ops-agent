.PHONY: install test eval eval-live web api deploy-cloudrun deploy-agent-engine tf-init tf-plan

PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest
ADK ?= .venv/bin/adk

install:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e ".[dev]"

test:
	$(PYTEST) -v -m "not live_eval"

eval:
	$(PYTHON) evals/run_evals.py --mode validate

eval-live:
	$(ADK) eval nimbus_ops_agent evals/nimbus_ops.evalset.json --config_file_path evals/test_config.json --print_detailed_results

web:
	$(ADK) web --host 127.0.0.1 --port 8000 --trace_to_cloud --session_service_uri sqlite+aiosqlite:///./nimbus_sessions.db .

api:
	$(PYTHON) -m uvicorn nimbus_ops_agent.runtime:fastapi_app --host 127.0.0.1 --port 8080

deploy-cloudrun:
	gcloud run deploy nimbus-ops-agent \
		--source . \
		--region "$${GOOGLE_CLOUD_LOCATION:-us-central1}" \
		--service-account "nimbus-ops-agent-sa@$${GOOGLE_CLOUD_PROJECT}.iam.gserviceaccount.com" \
		--no-allow-unauthenticated \
		--set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=TRUE,ENABLE_CLOUD_LOGGING=true,ENABLE_CLOUD_TRACE=true,GCP_DLP_ENABLED=true,USE_SECRET_MANAGER=true,GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true" \
		--set-secrets "PAGER_WEBHOOK_URL=nimbus-ops-pager-webhook:latest,SLA_LEDGER_API_KEY=nimbus-ops-sla-ledger-key:latest"

deploy-agent-engine:
	$(PYTHON) deployment/deploy_agent_engine.py

tf-init:
	cd terraform && terraform init

tf-plan:
	cd terraform && terraform plan
