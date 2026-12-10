# Emails the billing account's admins (you) when this project's spend crosses 50%, 90% and 100% of the budget, or is
# forecast to cross 100%. Budgets alert; they don't stop spending.
resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "openbyma monthly"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
    # Count usage paid with free-trial credits too, so the alert protects the credits.
    credit_types_treatment = "EXCLUDE_ALL_CREDITS"
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_amount_usd)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }
  threshold_rules {
    threshold_percent = 1.0
    spend_basis       = "FORECASTED_SPEND"
  }

  depends_on = [google_project_service.this]
}
