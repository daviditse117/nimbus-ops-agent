variable "project_id" {
  description = "Google Cloud project ID for deploying the Nimbus Ops Agent."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Artifact Registry, and Vertex AI."
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service name."
  type        = string
  default     = "nimbus-ops-agent"
}

variable "service_account_id" {
  description = "Account ID for the least-privilege agent runtime service account."
  type        = string
  default     = "nimbus-ops-agent-sa"
}

variable "artifact_registry_repo" {
  description = "Artifact Registry Docker repository ID."
  type        = string
  default     = "nimbus-ops-agent"
}

variable "staging_bucket_suffix" {
  description = "Suffix appended to project_id for the Vertex AI Agent Engine staging bucket."
  type        = string
  default     = "nimbus-agent-staging"
}

variable "container_image" {
  description = "Container image URI deployed to Cloud Run."
  type        = string
}

variable "fast_model" {
  description = "Gemini model ID used for fast routing, diagnostics, and extraction."
  type        = string
  default     = "gemini-2.5-flash"
}

variable "reasoning_model" {
  description = "Gemini model ID used for root-cause synthesis and safety critique."
  type        = string
  default     = "gemini-2.5-pro"
}

variable "pager_webhook_secret_id" {
  description = "Secret Manager secret ID storing the synthetic paging webhook URL."
  type        = string
  default     = "nimbus-ops-pager-webhook"
}

variable "sla_ledger_secret_id" {
  description = "Secret Manager secret ID storing the synthetic SLA ledger API key."
  type        = string
  default     = "nimbus-ops-sla-ledger-key"
}
