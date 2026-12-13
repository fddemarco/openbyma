variable "project_id" {
  description = "GCP project ID that hosts OpenBYMA."
  type        = string
}

variable "billing_account" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX) the project is linked to. Used only for the budget alert."
  type        = string
  sensitive   = true # kept out of plan output, which shows up in the workflow's run summary
}

variable "region" {
  description = "Region for everything. us-east1 is in Cloud Run's cheapest tier and close enough to Buenos Aires."
  type        = string
  default     = "us-east1"
}

variable "deployer_service_account" {
  description = "Email of the terraform-deployer service account (made by bootstrap.sh). It may act only as the app's own service accounts."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]+@[a-z0-9-]+\\.iam\\.gserviceaccount\\.com$", var.deployer_service_account))
    error_message = "deployer_service_account must be a service account email (repository variable GCP_DEPLOYER_SA)."
  }
}

variable "image" {
  description = "App image (Artifact Registry, tagged with the commit SHA), used by both the service and the weekly job. Set by the infra workflow."
  type        = string
}

variable "web_allowed_emails" {
  description = "Comma-separated Google accounts allowed to open the user app, e.g. \"you@gmail.com, friend@gmail.com\"."
  type        = string
  sensitive   = true # kept out of plan output, which shows up in the workflow's run summary

  validation {
    condition     = length([for e in split(",", var.web_allowed_emails) : e if can(regex("^[^@,\\s]+@[^@,\\s]+$", trimspace(e)))]) > 0 && alltrue([for e in split(",", var.web_allowed_emails) : trimspace(e) == "" || can(regex("^[^@,\\s]+@[^@,\\s]+$", trimspace(e)))])
    error_message = "web_allowed_emails must hold at least one email, separated by commas (repository variable WEB_ALLOWED_EMAILS)."
  }
}

variable "admin_emails" {
  description = "Comma-separated Google accounts allowed to open the admin app (loads, dbt, the snapshot), e.g. \"you@gmail.com\"."
  type        = string
  sensitive   = true

  validation {
    condition     = length([for e in split(",", var.admin_emails) : e if can(regex("^[^@,\\s]+@[^@,\\s]+$", trimspace(e)))]) > 0 && alltrue([for e in split(",", var.admin_emails) : trimspace(e) == "" || can(regex("^[^@,\\s]+@[^@,\\s]+$", trimspace(e)))])
    error_message = "admin_emails must hold at least one email, separated by commas (repository variable ADMIN_EMAILS)."
  }
}

variable "owner_email" {
  description = "The Google account that gets the holdings, trades, alerts and strategies saved before the app had users. Empty: nobody (they stay hidden)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "database_url_secret" {
  description = "Secret Manager secret (made by bootstrap.sh) that holds the Neon connection string, DATABASE_URL."
  type        = string
  default     = "openbyma-database-url"
}

variable "gmail_user" {
  description = "Gmail account that sends the weekly summaries and alert emails. Empty: no email. Its app password is the secret gmail_password_secret (bootstrap.sh)."
  type        = string
  default     = ""
  sensitive   = true # kept out of plan output, which shows up in the workflow's run summary
}

variable "gmail_password_secret" {
  description = "Secret Manager secret (made by bootstrap.sh) with the Gmail app password."
  type        = string
  default     = "openbyma-gmail-app-password"
}

variable "telegram_token_secret" {
  description = "Secret Manager secret (made by bootstrap.sh) with the Telegram bot token. Empty: no Telegram alerts."
  type        = string
  default     = ""
}

variable "weekly_schedule" {
  description = "Cron schedule of the weekly load, in Buenos Aires time. Default: Saturdays 09:00, after Friday's close."
  type        = string
  default     = "0 9 * * 6"
}

variable "budget_amount_usd" {
  description = "Monthly budget. Alerts at 50%, 90% and 100% of it, counting usage paid with free-trial credits too."
  type        = number
  default     = 10
}
