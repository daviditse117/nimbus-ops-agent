terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  required_apis = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudtrace.googleapis.com",
    "dlp.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
  ])
}

# Enable Google Cloud services required for Vertex AI, Cloud Run, Trace, DLP & Secrets.
resource "google_project_service" "enabled_apis" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Dedicated least-privilege runtime service account for the agent.
resource "google_service_account" "agent_runtime" {
  account_id   = var.service_account_id
  display_name = "Nimbus Ops Agent Runtime Service Account"
  description  = "Least-privilege identity for the Nimbus Commerce Incident & Ops ADK Agent."
  depends_on   = [google_project_service.enabled_apis]
}

locals {
  runtime_iam_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/secretmanager.secretAccessor",
    "roles/storage.objectUser",
  ])
}

resource "google_project_iam_member" "agent_runtime_roles" {
  for_each = local.runtime_iam_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.agent_runtime.email}"
}

# Artifact Registry repository for container images built via Cloud Build / CI.
resource "google_artifact_registry_repository" "agent_images" {
  location      = var.region
  repository_id = var.artifact_registry_repo
  description   = "Container registry for Nimbus Commerce Incident & Ops Agent."
  format        = "DOCKER"
  depends_on    = [google_project_service.enabled_apis]
}

# Staging bucket for Vertex AI Agent Engine deployments and evaluation artifacts.
resource "google_storage_bucket" "staging_bucket" {
  name                        = "${var.project_id}-${var.staging_bucket_suffix}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.enabled_apis]
}

# Secret Manager containers (secret versions are populated out-of-band; never hardcoded in Terraform).
resource "google_secret_manager_secret" "pager_webhook" {
  secret_id = var.pager_webhook_secret_id

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled_apis]
}

resource "google_secret_manager_secret" "sla_ledger_api_key" {
  secret_id = var.sla_ledger_secret_id

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled_apis]
}

# Cloud Run v2 runtime service wired to Secret Manager, Cloud Trace, and Cloud Logging.
resource "google_cloud_run_v2_service" "nimbus_ops_agent" {
  name                = var.service_name
  location            = var.region
  deletion_protection = false

  template {
    service_account = google_service_account.agent_runtime.email

    scaling {
      min_instance_count = 0
      max_instance_count = 4
    }

    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "NIMBUS_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "NIMBUS_REASONING_MODEL"
        value = var.reasoning_model
      }
      env {
        name  = "ENABLE_CLOUD_LOGGING"
        value = "true"
      }
      env {
        name  = "ENABLE_CLOUD_TRACE"
        value = "true"
      }
      env {
        name  = "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"
        value = "true"
      }
      env {
        name  = "GCP_DLP_ENABLED"
        value = "true"
      }
      env {
        name  = "USE_SECRET_MANAGER"
        value = "true"
      }
      env {
        name  = "SECRET_MANAGER_PROJECT_ID"
        value = var.project_id
      }

      env {
        name = "PAGER_WEBHOOK_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.pager_webhook.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "SLA_LEDGER_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.sla_ledger_api_key.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
      }
    }
  }

  depends_on = [
    google_project_iam_member.agent_runtime_roles,
    google_secret_manager_secret.pager_webhook,
    google_secret_manager_secret.sla_ledger_api_key,
  ]
}
