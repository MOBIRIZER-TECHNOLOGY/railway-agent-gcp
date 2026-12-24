# Runs with a stand-in for Google, so it needs no account: terraform -chdir=infra test
mock_provider "google" {
  mock_resource "google_service_account" {
    defaults = {
      name   = "projects/demo-project/serviceAccounts/x@demo-project.iam.gserviceaccount.com"
      email  = "x@demo-project.iam.gserviceaccount.com"
      member = "serviceAccount:x@demo-project.iam.gserviceaccount.com"
    }
  }
}

variables {
  project_id           = "demo-project"
  github_repository_id = "123"
  owner                = "user:owner@example.com"
}

run "safe_defaults" {
  command = plan

  assert {
    condition     = google_clouddeploy_target.stage["production"].require_approval && !google_clouddeploy_target.stage["staging"].require_approval
    error_message = "Only production must wait for approval."
  }
  assert {
    condition     = strcontains(google_iam_workload_identity_pool_provider.github.attribute_condition, "repository_id == '123'") && strcontains(google_iam_workload_identity_pool_provider.github.attribute_condition, "refs/heads/main")
    error_message = "Only this repository's main branch may sign in."
  }
  assert {
    condition     = !contains(keys(google_project_iam_member.github), "roles/clouddeploy.approver")
    error_message = "GitHub must not be able to approve its own release."
  }
  assert {
    condition     = google_storage_bucket.releases.public_access_prevention == "enforced"
    error_message = "The release bucket must stay private."
  }
  assert {
    condition     = length(google_billing_budget.demo) == 0
    error_message = "No budget without a billing account."
  }
}

run "budget_when_billing_is_given" {
  command = plan
  variables {
    billing_account = "000000-000000-000000"
    monthly_budget  = 500
  }
  assert {
    condition     = length(google_billing_budget.demo) == 1 && google_billing_budget.demo[0].display_name == "railway-demo"
    error_message = "The budget alert is missing."
  }
}

run "a_repository_name_is_refused" {
  command = plan
  variables {
    github_repository_id = "owner/name"
  }
  expect_failures = [var.github_repository_id]
}

run "a_budget_needs_an_amount" {
  command = plan
  variables {
    billing_account = "000000-000000-000000"
  }
  expect_failures = [var.monthly_budget]
}

run "a_known_budget_needs_its_billing_account" {
  command = plan
  variables {
    existing_budget_id = "abc"
  }
  expect_failures = [var.existing_budget_id]
}

run "things_made_with_gcloud_are_taken_over" {
  command = plan
  variables {
    billing_account    = "000000-000000-000000"
    monthly_budget     = 500
    app_account_exists = true
    existing_budget_id = "abc"
  }
  # A stand-in cannot be imported from, so these say what Google would return.
  override_resource {
    target = google_service_account.app
    values = {
      name   = "projects/demo-project/serviceAccounts/railway-app@demo-project.iam.gserviceaccount.com"
      email  = "railway-app@demo-project.iam.gserviceaccount.com"
      member = "serviceAccount:railway-app@demo-project.iam.gserviceaccount.com"
    }
  }
  override_resource {
    target = google_billing_budget.demo
  }
  assert {
    condition     = google_service_account.app.account_id == "railway-app" && length(google_billing_budget.demo) == 1
    error_message = "The existing account and budget must keep their places."
  }
}
