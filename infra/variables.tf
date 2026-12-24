variable "project_id" {
  description = "Google Cloud project that holds the demo."
  type        = string
}

variable "region" {
  description = "Region for the app, containers and releases. Mumbai by default."
  type        = string
  default     = "asia-south1"
}

variable "model_location" {
  description = "Where Gemini answers. Pay-as-you-go Flash-Lite is offered on global, us and eu."
  type        = string
  default     = "global"
  validation {
    condition     = contains(["global", "us", "eu"], var.model_location)
    error_message = "Use global, us or eu."
  }
}

variable "github_repository_id" {
  description = "Numeric ID of the GitHub repository. An ID cannot be claimed again, unlike a name."
  type        = string
  validation {
    condition     = can(regex("^[0-9]+$", var.github_repository_id))
    error_message = "Use the number, not the repository name."
  }
}

variable "owner" {
  description = "Who may open the demo and approve releases, for example user:name@example.com."
  type        = string
  validation {
    condition     = can(regex("^(user|group):", var.owner))
    error_message = "Start with user: or group:."
  }
}

variable "billing_account" {
  description = "Billing account ID for the budget alert. Leave empty to skip the alert."
  type        = string
  default     = ""
}

variable "monthly_budget" {
  description = "Budget for the alert, in the billing account's own currency. It alerts and does not stop spending."
  type        = number
  default     = null
  validation {
    condition     = var.billing_account == "" || var.monthly_budget != null
    error_message = "Give a monthly budget with the billing account."
  }
}

variable "app_account_exists" {
  description = "Set to true when gcloud already made the railway-app service account in this project."
  type        = bool
  default     = false
}

variable "existing_budget_id" {
  description = "ID of a budget that gcloud already made, the last part of its name. Leave empty to make a new one."
  type        = string
  default     = ""
  validation {
    condition     = var.existing_budget_id == "" || var.billing_account != ""
    error_message = "Give the billing account that the budget belongs to."
  }
}

variable "armor_template" {
  description = "Full name of a Model Armor template, or empty to leave Model Armor off."
  type        = string
  default     = ""
}

variable "google_client_id" {
  description = "The OAuth web client for Google sign-in. It is not a secret."
  type        = string
  default     = ""
}

variable "public_urls" {
  description = "The https address of each service, such as { staging = \"https://...\" }. It switches on the public MCP server."
  type        = map(string)
  default     = {}
}

variable "staff" {
  description = "Emails of staff, with spaces between them."
  type        = string
  default     = ""
}
