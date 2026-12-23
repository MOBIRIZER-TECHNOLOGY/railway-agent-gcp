output "github_variables" {
  description = "Set these as variables, not secrets, in the GitHub repository."
  value = {
    GCP_PROJECT           = var.project_id
    GCP_REGION            = var.region
    GCP_IDENTITY_PROVIDER = google_iam_workload_identity_pool_provider.github.name
    GCP_SERVICE_ACCOUNT   = google_service_account.github.email
    GCP_MODEL_LOCATION    = var.model_location
  }
}
