locals {
  services = toset([
    "aiplatform.googleapis.com", "artifactregistry.googleapis.com", "billingbudgets.googleapis.com",
    "clouddeploy.googleapis.com", "cloudbuild.googleapis.com", "cloudtrace.googleapis.com", "firestore.googleapis.com",
    "iam.googleapis.com", "iamcredentials.googleapis.com", "logging.googleapis.com",
    "run.googleapis.com", "secretmanager.googleapis.com", "sts.googleapis.com", "telemetry.googleapis.com",
  ])
  app_roles    = toset(["roles/aiplatform.user", "roles/datastore.user", "roles/telemetry.tracesWriter", "roles/serviceusage.serviceUsageConsumer"])
  deploy_roles = toset(["roles/clouddeploy.jobRunner", "roles/run.developer"])
  github_roles = toset(["roles/aiplatform.user", "roles/clouddeploy.releaser", "roles/serviceusage.serviceUsageConsumer"])
  owner_roles  = toset(["roles/clouddeploy.approver", "roles/clouddeploy.viewer", "roles/run.invoker"])
}

resource "google_project_service" "used" {
  for_each           = local.services
  service            = each.value
  disable_on_destroy = false
}

# Containers. Old ones are removed, so storage stays small.
resource "google_artifact_registry_repository" "containers" {
  repository_id = "railway"
  location      = var.region
  format        = "DOCKER"
  cleanup_policies {
    id     = "keep-latest"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "2592000s"
    }
  }
  depends_on = [google_project_service.used]
}

resource "google_storage_bucket" "releases" {
  name                        = "${var.project_id}-railway-releases"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle_rule {
    condition {
      age = 90
    }
    action {
      type = "Delete"
    }
  }
}

# Things that were made with gcloud before Terraform. Naming them in variables takes them over
# instead of making them twice. Services and roles need no import: adding them again changes nothing.
import {
  for_each = var.app_account_exists ? toset(["app"]) : toset([])
  to       = google_service_account.app
  id       = "projects/${var.project_id}/serviceAccounts/railway-app@${var.project_id}.iam.gserviceaccount.com"
}

import {
  for_each = var.existing_budget_id == "" ? toset([]) : toset(["budget"])
  to       = google_billing_budget.demo[0]
  id       = "billingAccounts/${var.billing_account}/budgets/${var.existing_budget_id}"
}

# One identity for each job, and no keys.
resource "google_service_account" "app" {
  account_id   = "railway-app"
  display_name = "Runs the railway assistant"
}

resource "google_service_account" "deploy" {
  account_id   = "railway-deploy"
  display_name = "Puts approved releases on Cloud Run"
}

resource "google_service_account" "github" {
  account_id   = "railway-github"
  display_name = "Uploads containers and creates releases from GitHub"
}

resource "google_project_iam_member" "app" {
  for_each = local.app_roles
  project  = var.project_id
  role     = each.value
  member   = google_service_account.app.member
}

resource "google_project_iam_member" "deploy" {
  for_each = local.deploy_roles
  project  = var.project_id
  role     = each.value
  member   = google_service_account.deploy.member
}

resource "google_project_iam_member" "github" {
  for_each = local.github_roles
  project  = var.project_id
  role     = each.value
  member   = google_service_account.github.member
}

resource "google_project_iam_member" "owner" {
  for_each = local.owner_roles
  project  = var.project_id
  role     = each.value
  member   = var.owner
}

resource "google_service_account_iam_member" "deploy_runs_app" {
  service_account_id = google_service_account.app.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deploy.member
}

resource "google_service_account_iam_member" "github_uses_deploy" {
  service_account_id = google_service_account.deploy.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.github.member
}

resource "google_artifact_registry_repository_iam_member" "github_uploads" {
  repository = google_artifact_registry_repository.containers.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.github.member
}

resource "google_storage_bucket_iam_member" "releases" {
  for_each = { github = google_service_account.github.member, deploy = google_service_account.deploy.member }
  bucket   = google_storage_bucket.releases.name
  role     = "roles/storage.admin"
  member   = each.value
}

# GitHub signs in with its own short-lived token, only from this repository's main branch.
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.used]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "railway"
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
  }
  attribute_condition = "assertion.repository_id == '${var.github_repository_id}' && assertion.ref == 'refs/heads/main'"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_signs_in" {
  service_account_id = google_service_account.github.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository_id/${var.github_repository_id}"
}

# Releases go to staging by themselves. Production waits for a person.
resource "google_clouddeploy_target" "stage" {
  for_each         = { staging = false, production = true }
  name             = "railway-${each.key}"
  location         = var.region
  require_approval = each.value
  run {
    location = "projects/${var.project_id}/locations/${var.region}"
  }
  deploy_parameters = {
    project          = var.project_id
    model_location   = var.model_location
    armor_template   = var.armor_template
    google_client_id = var.google_client_id
    public_url       = lookup(var.public_urls, each.key, "")
    staff            = var.staff
    service_account  = google_service_account.app.email
  }
  execution_configs {
    usages           = ["RENDER", "DEPLOY"]
    service_account  = google_service_account.deploy.email
    artifact_storage = google_storage_bucket.releases.url
  }
  depends_on = [google_project_service.used]
}

resource "google_clouddeploy_delivery_pipeline" "railway" {
  name     = "railway"
  location = var.region
  serial_pipeline {
    stages {
      target_id = google_clouddeploy_target.stage["staging"].name
      profiles  = ["staging"]
    }
    stages {
      target_id = google_clouddeploy_target.stage["production"].name
      profiles  = ["production"]
    }
  }
}

data "google_project" "this" {}

resource "google_billing_budget" "demo" {
  count           = var.billing_account == "" ? 0 : 1
  billing_account = var.billing_account
  display_name    = "railway-demo"
  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }
  amount {
    specified_amount {
      units = tostring(var.monthly_budget)
    }
  }
  dynamic "threshold_rules" {
    for_each = [0.5, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }
}
