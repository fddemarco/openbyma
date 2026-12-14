#!/usr/bin/env bash
# Turns OpenBYMA off on Google Cloud: removes what bootstrap.sh made, and the snapshot bucket with its data. Run it in
# Cloud Shell, as the project's owner, after the infra workflow's destroy (Actions -> infra -> Run workflow, with
# destroy_project set to the project id), which removes everything Terraform made:
#
#   PROJECT_ID=<project-id> <repo>/infra/gcp/teardown.sh [--dry-run]
#
# After one confirmation (typing the project id), in order:
#   - the snapshot bucket <project>-openbyma-data, every object and version (the warehouse snapshot);
#   - the GitHub trust: the "github" Workload Identity pool and its provider (GitHub can't sign in from here on);
#   - the deployer's role on the billing account, then the terraform-deployer account;
#   - the app's service accounts (openbyma-admin, -app, -weekly, -scheduler) and the two custom roles;
#   - the secrets: the Neon connection string, the Gmail app password and the Telegram bot token (Google's copies only;
#     revoke the originals too, see infra/gcp/README.md);
#   - last, the Terraform state bucket <project>-tfstate.
# APIs stay enabled (they cost nothing). The project itself stays: shut it down in the console to remove everything
# else, including the IAP sign-in client. --dry-run only reports what it finds and what it would delete.
set -euo pipefail

usage() {
  sed -n '/^#   PROJECT_ID=/p' "$0" | sed 's/^#   //' >&2
}
fail() { echo "teardown.sh: $*" >&2; exit 1; }

DRY_RUN=
case "$*" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  *) usage; fail "takes no arguments except --dry-run; pass PROJECT_ID as a variable." ;;
esac
[ -n "${PROJECT_ID:-}" ] || { usage; fail "missing required variable: PROJECT_ID"; }

# Printed on a copy of stderr, so the commands' own redirections don't hide it.
exec 3>&2
change() {
  if [ -n "$DRY_RUN" ]; then
    echo "  [dry run] would run: $*" >&3
  else
    "$@"
  fi
}

# Names made by bootstrap.sh and app.tf; fixed, not inputs.
DATA_BUCKET="$PROJECT_ID-openbyma-data"
STATE_BUCKET="$PROJECT_ID-tfstate"
POOL=github
DEPLOYER="terraform-deployer@$PROJECT_ID.iam.gserviceaccount.com"
APP_ACCOUNTS=(openbyma-admin openbyma-app openbyma-weekly openbyma-scheduler)
ROLES=(openbymaSecretAccessManager openbymaBucketManager)
SECRETS=(openbyma-database-url openbyma-gmail-app-password openbyma-telegram-bot-token)
SERVICES=(openbyma openbyma-admin)

# For this script's gcloud calls only; your gcloud configuration is left as it is.
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)' >/dev/null ||
  fail "can't read project $PROJECT_ID (does it exist, and are you signed in as its owner?)"
RUNNING="$(gcloud run services list --format='value(metadata.name)' 2>/dev/null || true)"
for service in "${SERVICES[@]}"; do
  if grep -qx "$service" <<<"$RUNNING"; then
    fail "Cloud Run service $service still exists. Run the infra workflow's destroy first (Actions -> infra -> Run workflow, destroy_project = $PROJECT_ID)."
  fi
done

if [ -n "$DRY_RUN" ]; then
  echo "Dry run: nothing will be deleted."
else
  echo "This deletes OpenBYMA's data snapshot, secrets, service accounts, GitHub trust and Terraform state in $PROJECT_ID."
  read -rp "Type the project id to go on: " TYPED
  [ "$TYPED" = "$PROJECT_ID" ] || fail "that isn't $PROJECT_ID; nothing was deleted."
fi

delete_bucket() { # <bucket>: the bucket, with every object and noncurrent version
  if gcloud storage buckets describe "gs://$1" >/dev/null 2>&1; then
    change gcloud storage rm --recursive --all-versions "gs://$1"
  else
    echo "gs://$1 is already gone."
  fi
}

echo "== Snapshot bucket gs://$DATA_BUCKET"
delete_bucket "$DATA_BUCKET"

echo "== GitHub trust: Workload Identity pool $POOL"
if gcloud iam workload-identity-pools describe "$POOL" --location=global --format='value(state)' 2>/dev/null |
  grep -qx ACTIVE; then
  # Deleted pools stay recoverable for 30 days (gcloud iam workload-identity-pools undelete), then go for good.
  change gcloud iam workload-identity-pools delete "$POOL" --location=global --quiet
else
  echo "Already gone."
fi

echo "== Deployer $DEPLOYER"
BILLING="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)' 2>/dev/null || true)"
BILLING="${BILLING#billingAccounts/}"
if [ -n "$BILLING" ]; then
  change gcloud billing accounts remove-iam-policy-binding "$BILLING" --member="serviceAccount:$DEPLOYER" \
    --role=roles/billing.costsManager >/dev/null 2>&1 || true
fi
if gcloud iam service-accounts describe "$DEPLOYER" >/dev/null 2>&1; then
  change gcloud iam service-accounts delete "$DEPLOYER" --quiet
else
  echo "Already gone."
fi

echo "== The app's service accounts and the custom roles"
for account in "${APP_ACCOUNTS[@]}"; do
  if gcloud iam service-accounts describe "$account@$PROJECT_ID.iam.gserviceaccount.com" >/dev/null 2>&1; then
    change gcloud iam service-accounts delete "$account@$PROJECT_ID.iam.gserviceaccount.com" --quiet
  fi
done
for role in "${ROLES[@]}"; do
  # describe prints True for a role deleted earlier (kept 7 days), and False or nothing for a live one.
  ROLE_DELETED="$(gcloud iam roles describe "$role" --project="$PROJECT_ID" --format='value(deleted)' 2>/dev/null ||
    echo missing)"
  case "$ROLE_DELETED" in
    "" | False | false) change gcloud iam roles delete "$role" --project="$PROJECT_ID" --quiet >/dev/null ;;
  esac
done

echo "== Secrets (Google's copies; revoke the originals too)"
for secret in "${SECRETS[@]}"; do
  if gcloud secrets describe "$secret" >/dev/null 2>&1; then
    change gcloud secrets delete "$secret" --quiet
  fi
done

echo "== Terraform state gs://$STATE_BUCKET"
delete_bucket "$STATE_BUCKET"

if [ -n "$DRY_RUN" ]; then
  echo
  echo "Dry run done: nothing was deleted. The lines marked [dry run] are what a real run would do."
  exit 0
fi

cat <<EOF

Done: OpenBYMA is off in $PROJECT_ID. To finish (infra/gcp/README.md, Turning it off):
  - shut the project down: https://console.cloud.google.com/iam-admin/settings?project=$PROJECT_ID
  - in GitHub, delete the repository variables and the gcp environment;
  - revoke the Gmail app password and the Telegram bot token, and delete or keep the Neon project.
EOF
