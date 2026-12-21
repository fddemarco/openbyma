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

variable "image" {
  description = "App image (Artifact Registry, tagged with the commit SHA), used by both the service and the weekly job. Set by the infra workflow."
  type        = string
}

variable "user_access" {
  description = "Who may open the user app (IAP's role on that service), comma-separated: Google accounts (you@gmail.com), Google Groups (group:friends@googlegroups.com) or domains (domain:example.com)."
  type        = string
  sensitive   = true # kept out of plan output, which shows up in the workflow's run summary

  validation {
    condition     = length([for e in split(",", var.user_access) : e if trimspace(e) != ""]) > 0 && alltrue([for e in split(",", var.user_access) : trimspace(e) == "" || can(regex("^((user:|group:)?[^@,\\s:]+@[^@,\\s:]+|domain:[^@,\\s:]+\\.[^@,\\s:]+)$", trimspace(e)))])
    error_message = "user_access must hold at least one entry, separated by commas: an email, group:<group email> or domain:<domain> (repository variable USER_ACCESS)."
  }
}

variable "admin_access" {
  description = "Who may open the admin app (loads, dbt, the snapshot), in the same form as user_access. Being let in by IAP is what makes someone an admin."
  type        = string
  sensitive   = true # kept out of plan output, which shows up in the workflow's run summary

  validation {
    condition     = length([for e in split(",", var.admin_access) : e if trimspace(e) != ""]) > 0 && alltrue([for e in split(",", var.admin_access) : trimspace(e) == "" || can(regex("^((user:|group:)?[^@,\\s:]+@[^@,\\s:]+|domain:[^@,\\s:]+\\.[^@,\\s:]+)$", trimspace(e)))])
    error_message = "admin_access must hold at least one entry, separated by commas: an email, group:<group email> or domain:<domain> (repository variable ADMIN_ACCESS)."
  }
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

variable "run_timeout_minutes" {
  description = "How long one load started from the admin app may run. Cloud Run stops the run job's execution then, and the app marks the run failed."
  type        = number
  default     = 30

  validation {
    condition     = var.run_timeout_minutes >= 5 && var.run_timeout_minutes <= 1440 && floor(var.run_timeout_minutes) == var.run_timeout_minutes
    error_message = "run_timeout_minutes must be a whole number of minutes from 5 to 1440."
  }
}

variable "budget_amount_usd" {
  description = "Monthly budget. Alerts at 50%, 90% and 100% of it, counting usage paid with free-trial credits too."
  type        = number
  default     = 10
}
