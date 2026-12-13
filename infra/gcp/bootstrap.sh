#!/usr/bin/env bash
# One-time setup so GitHub Actions can run Terraform for this project, with no keys or secrets anywhere.
# Run it in Google Cloud Shell (https://shell.cloud.google.com), which is already signed in as you. Every input is
# required and has no default, so nothing is trusted by accident:
#
#   git clone https://github.com/fddemarco/openbyma
#   PROJECT_ID=<project-id> REGION=us-east1 GITHUB_REPO=fddemarco/openbyma GITHUB_REPO_ID=1485153474 \
#     GITHUB_OWNER_ID=77105949 GITHUB_ACTOR_ID=77105949 openbyma/infra/gcp/bootstrap.sh
#
# The GitHub ids are public: `curl -s https://api.github.com/repos/<owner>/<repo>` gives the repository's "id" and its
# owner's "id"; `curl -s https://api.github.com/users/<login>` gives a person's "id". The script checks them against
# GitHub before changing anything.
#
# It creates (and is safe to re-run; existing pieces are left as they are):
#   - a versioned, private GCS bucket for the Terraform state;
#   - a Secret Manager secret with the Neon connection string (asked for once, without echoing);
#   - a "terraform-deployer" service account with only the roles the Terraform in this folder needs (on the secrets,
#     a custom role that manages who reads them but can't read them);
#   - a Workload Identity pool that trusts GitHub's OIDC tokens only from this repository's infra workflow, run by its
#     owner, from a release or a manual run on main, on a protected ref (see "GitHub OIDC trust" below);
#   - removes the auto-created default network (open SSH/RDP firewall rules) and disables the default compute account;
# and prints the repository variables to add in GitHub. Re-run it after pulling a newer version: it adds what is missing
# (for example a role the Terraform now needs) and resets the GitHub trust condition to the one below.
set -euo pipefail

usage() {
  sed -n '/^#   PROJECT_ID=/,/bootstrap.sh$/p' "$0" | sed 's/^#   //' >&2
}
fail() { echo "bootstrap.sh: $*" >&2; exit 1; }

# PROJECT_ID  the Google Cloud project       REGION           where the state bucket lives (= GCP_REGION in GitHub)
# GITHUB_REPO owner/name of the repository   GITHUB_REPO_ID   its numeric id (survives renames; a recreated repository
# GITHUB_OWNER_ID numeric id of its owner    GITHUB_ACTOR_ID  gets a new one, so nobody can take over the name)
#                                                             the only account whose runs may sign in to Google
REQUIRED=(PROJECT_ID REGION GITHUB_REPO GITHUB_REPO_ID GITHUB_OWNER_ID GITHUB_ACTOR_ID)
[ "$#" -eq 0 ] || { usage; fail "takes no arguments; pass every input as a variable (above)."; }
MISSING=()
for name in "${REQUIRED[@]}"; do [ -n "${!name:-}" ] || MISSING+=("$name"); done
[ "${#MISSING[@]}" -eq 0 ] || { usage; fail "missing required variable(s): ${MISSING[*]}"; }
[[ "$GITHUB_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || fail "GITHUB_REPO must look like owner/name, got '$GITHUB_REPO'"
for name in GITHUB_REPO_ID GITHUB_OWNER_ID GITHUB_ACTOR_ID; do
  [[ "${!name}" =~ ^[0-9]+$ ]] || fail "$name must be a numeric GitHub id, got '${!name}'"
done

# A typo in an id would either lock GitHub out or trust the wrong repository or person: check them with GitHub first.
github_field() { # <api path> <python expression on the parsed JSON, j>
  local body
  body="$(curl -fsS -H 'Accept: application/vnd.github+json' "https://api.github.com/$1")" || return 1
  python3 -c "import json, sys; j = json.loads(sys.argv[1]); print($2)" "$body"
}
IDS="$(github_field "repos/$GITHUB_REPO" 'j["id"], j["owner"]["id"]')" || fail "couldn't read $GITHUB_REPO from GitHub"
[ "$IDS" = "$GITHUB_REPO_ID $GITHUB_OWNER_ID" ] ||
  fail "GitHub says $GITHUB_REPO has repository id and owner id '$IDS', not '$GITHUB_REPO_ID $GITHUB_OWNER_ID'"
ACTOR="$(github_field "user/$GITHUB_ACTOR_ID" 'j["login"]')" || fail "couldn't find a GitHub account with id $GITHUB_ACTOR_ID"
echo "Trusting runs of $GITHUB_REPO (id $GITHUB_REPO_ID) started by $ACTOR (id $GITHUB_ACTOR_ID)."

WORKFLOW=.github/workflows/infra.yml # the only workflow that may sign in; fixed, not an input
BUCKET="$PROJECT_ID-tfstate"
SA_NAME=terraform-deployer
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
POOL=github
DB_SECRET=openbyma-database-url # var.database_url_secret in variables.tf
GMAIL_SECRET=openbyma-gmail-app-password # var.gmail_password_secret
TELEGRAM_SECRET=openbyma-telegram-bot-token # var.telegram_token_secret
PROVIDER=github
SECRET_ROLE_ID=openbymaSecretAccessManager
SECRET_ROLE="projects/$PROJECT_ID/roles/$SECRET_ROLE_ID"

gcloud config set project "$PROJECT_ID" >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
BILLING="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)')"
BILLING="${BILLING#billingAccounts/}"
[ -n "$BILLING" ] || { echo "Project $PROJECT_ID has no billing account linked. Link it in the console (Billing) first."; exit 1; }

echo "== APIs the deployer needs before Terraform can enable the rest"
gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com iam.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com storage.googleapis.com billingbudgets.googleapis.com \
  secretmanager.googleapis.com

echo "== State bucket gs://$BUCKET"
if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention
fi
gcloud storage buckets update "gs://$BUCKET" --versioning >/dev/null

echo "== Service account $SA"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 ||
  gcloud iam service-accounts create "$SA_NAME" --display-name="Terraform deployer (GitHub Actions)"

# What infra/gcp/*.tf manages, and nothing else (no Owner/Editor). No project-wide "act as" (serviceAccountUser):
# Terraform grants it on the app's three service accounts only. Note that serviceAccountAdmin could still grant it
# elsewhere; the real boundary is the GitHub trust condition below.
for role in \
  roles/run.admin \
  roles/storage.admin \
  roles/cloudscheduler.admin \
  roles/iam.serviceAccountAdmin \
  roles/artifactregistry.admin \
  roles/iap.admin \
  roles/serviceusage.serviceUsageAdmin \
  roles/browser; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role="$role" \
    --condition=None --quiet >/dev/null
done
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" \
  --role=roles/storage.objectAdmin >/dev/null
# The budget alert lives on the billing account.
gcloud billing accounts add-iam-policy-binding "$BILLING" --member="serviceAccount:$SA" \
  --role=roles/billing.costsManager >/dev/null

echo "== Role $SECRET_ROLE: manage who reads a secret, without reading it"
# Terraform only looks a secret up and grants the apps access to it. roles/secretmanager.admin would also let the
# deployer read every value (the Neon connection string, the Gmail password, the Telegram token) and add new ones.
SECRET_PERMISSIONS=secretmanager.secrets.get,secretmanager.secrets.getIamPolicy,secretmanager.secrets.setIamPolicy
if gcloud iam roles describe "$SECRET_ROLE_ID" --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud iam roles update "$SECRET_ROLE_ID" --project="$PROJECT_ID" --permissions="$SECRET_PERMISSIONS" \
    --stage=GA --quiet >/dev/null
else
  gcloud iam roles create "$SECRET_ROLE_ID" --project="$PROJECT_ID" --title="OpenBYMA secret access manager" \
    --description="Look up a secret and manage its IAM policy; cannot read or add versions." \
    --permissions="$SECRET_PERMISSIONS" --stage=GA >/dev/null
fi
grant_secret_iam() { # <secret>: the deployer manages who reads it; older versions of this script granted admin
  gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$SA" --role="$SECRET_ROLE" >/dev/null
  gcloud secrets remove-iam-policy-binding "$1" --member="serviceAccount:$SA" --role=roles/secretmanager.admin \
    >/dev/null 2>&1 || true
}

echo "== App database: secret $DB_SECRET (the Neon connection string)"
# Kept out of Terraform on purpose: the value never reaches the state, a plan or GitHub. The deployer may only manage
# who reads this one secret (it grants the apps and the weekly job access); it can't read the value itself.
gcloud secrets describe "$DB_SECRET" >/dev/null 2>&1 ||
  gcloud secrets create "$DB_SECRET" --replication-policy=user-managed --locations="$REGION"
if [ -z "$(gcloud secrets versions list "$DB_SECRET" --filter=state=enabled --format='value(name)' --limit=1)" ]; then
  read -rsp "Neon connection string (postgresql://...; not shown): " DATABASE_URL
  echo
  [[ "$DATABASE_URL" == postgres://* || "$DATABASE_URL" == postgresql://* ]] ||
    fail "that doesn't look like a Postgres connection string"
  printf '%s' "$DATABASE_URL" | gcloud secrets versions add "$DB_SECRET" --data-file=- >/dev/null
  unset DATABASE_URL
else
  echo "It already has a value (to change it: gcloud secrets versions add $DB_SECRET --data-file=-)."
fi
grant_secret_iam "$DB_SECRET"

echo "== Weekly summary email: secret $GMAIL_SECRET (optional)"
if gcloud secrets describe "$GMAIL_SECRET" >/dev/null 2>&1; then
  echo "It exists (to change it: gcloud secrets versions add $GMAIL_SECRET --data-file=-)."
else
  read -rsp "Gmail app password for the weekly summary (not shown; empty to skip the email): " GMAIL_APP_PASSWORD
  echo
  if [ -n "$GMAIL_APP_PASSWORD" ]; then
    gcloud secrets create "$GMAIL_SECRET" --replication-policy=user-managed --locations="$REGION"
    printf '%s' "$GMAIL_APP_PASSWORD" | gcloud secrets versions add "$GMAIL_SECRET" --data-file=- >/dev/null
  fi
  unset GMAIL_APP_PASSWORD
fi
if gcloud secrets describe "$GMAIL_SECRET" >/dev/null 2>&1; then
  grant_secret_iam "$GMAIL_SECRET"
fi

echo "== Telegram alerts: secret $TELEGRAM_SECRET (optional)"
if gcloud secrets describe "$TELEGRAM_SECRET" >/dev/null 2>&1; then
  echo "It exists (to change it: gcloud secrets versions add $TELEGRAM_SECRET --data-file=-)."
else
  read -rsp "Telegram bot token from @BotFather (not shown; empty to skip Telegram): " TELEGRAM_BOT_TOKEN
  echo
  if [ -n "$TELEGRAM_BOT_TOKEN" ]; then
    gcloud secrets create "$TELEGRAM_SECRET" --replication-policy=user-managed --locations="$REGION"
    printf '%s' "$TELEGRAM_BOT_TOKEN" | gcloud secrets versions add "$TELEGRAM_SECRET" --data-file=- >/dev/null
  fi
  unset TELEGRAM_BOT_TOKEN
fi
if gcloud secrets describe "$TELEGRAM_SECRET" >/dev/null 2>&1; then
  grant_secret_iam "$TELEGRAM_SECRET"
fi

echo "== Hardening: the auto-created default network and default compute service account (OpenBYMA uses neither)"
# Enabling Compute creates a "default" network in every region, with firewall rules that admit SSH, RDP and ICMP from
# anywhere, and a default service account that may hold Editor. OpenBYMA never enables Compute, so on a fresh project
# there is nothing to remove; this cleans up projects where it was enabled before.
COMPUTE="$(gcloud services list --enabled --filter=config.name=compute.googleapis.com --format='value(config.name)')"
if [ -n "$COMPUTE" ] && gcloud compute networks describe default >/dev/null 2>&1; then
  for rule in $(gcloud compute firewall-rules list --filter="network ~ /global/networks/default$" --format="value(name)"); do
    gcloud compute firewall-rules delete "$rule" --quiet
  done
  gcloud compute networks delete default --quiet
fi
DEFAULT_SA="$NUMBER-compute@developer.gserviceaccount.com"
if gcloud iam service-accounts describe "$DEFAULT_SA" >/dev/null 2>&1; then
  gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEFAULT_SA" --role=roles/editor \
    --condition=None --quiet >/dev/null 2>&1 || true # not bound when the org enforces no automatic grants
  gcloud iam service-accounts disable "$DEFAULT_SA" --quiet
fi

echo "== GitHub OIDC trust ($GITHUB_REPO, $WORKFLOW only)"
# Google only accepts a GitHub token when every check holds. Each one closes a way in:
#   - repository_id, repository_owner_id: this repository, not one that later takes its name;
#   - actor_id: started by the owner. Pull requests from forks, collaborators, bots and Dependabot are refused;
#   - workflow_ref + event_name: infra.yml from a published release (a v* tag) or a manual run on main. A branch whose
#     infra.yml was edited to run on push or pull_request is refused, and so is a manual run of another branch;
#   - ref_protected: main and the v* tags must be protected by a ruleset in GitHub, so only the owner can move them.
# GitHub sends every claim as a string. Fails closed: if a check doesn't hold (say the tag ruleset is missing), the
# Google sign-in step fails and nothing is deployed.
CONDITION="assertion.repository_id == '$GITHUB_REPO_ID' && assertion.repository_owner_id == '$GITHUB_OWNER_ID'"
CONDITION+=" && assertion.actor_id == '$GITHUB_ACTOR_ID' && assertion.ref_protected == 'true'"
CONDITION+=" && ((assertion.event_name == 'workflow_dispatch'"
CONDITION+=" && assertion.workflow_ref == '$GITHUB_REPO/$WORKFLOW@refs/heads/main')"
CONDITION+=" || (assertion.event_name == 'release' && assertion.ref_type == 'tag'"
CONDITION+=" && assertion.workflow_ref.startsWith('$GITHUB_REPO/$WORKFLOW@refs/tags/v')))"
MAPPING="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.workflow_ref=assertion.workflow_ref,attribute.actor_id=assertion.actor_id"
gcloud iam workload-identity-pools describe "$POOL" --location=global >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools create "$POOL" --location=global --display-name="GitHub Actions"
if gcloud iam workload-identity-pools providers describe "$PROVIDER" --location=global \
  --workload-identity-pool="$POOL" >/dev/null 2>&1; then
  # Always rewrite it, so a provider made by an older version of this script gets the current condition.
  gcloud iam workload-identity-pools providers update-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" --attribute-mapping="$MAPPING" --attribute-condition="$CONDITION"
else
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" --display-name="GitHub" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="$MAPPING" --attribute-condition="$CONDITION"
fi
gcloud iam service-accounts add-iam-policy-binding "$SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/attribute.repository/$GITHUB_REPO" \
  >/dev/null

cat <<EOF

Done. In GitHub: $GITHUB_REPO -> Settings -> Secrets and variables -> Actions -> Variables tab -> New repository variable.
None of these are secrets. Add each one:

  GCP_PROJECT_ID       $PROJECT_ID
  GCP_BILLING_ACCOUNT  $BILLING
  GCP_WIF_PROVIDER     projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/providers/$PROVIDER
  GCP_DEPLOYER_SA      $SA
  TF_STATE_BUCKET      $BUCKET
  USER_ACCESS          <who may open the user app, comma-separated: you@gmail.com, group:<group email>, domain:<domain>>
  ADMIN_ACCESS         <who may open the admin app, in the same form, e.g. you@gmail.com>
  GCP_REGION           $REGION
  GMAIL_USER           <optional: the Gmail account that sends summaries and alerts; needs the secret above>
  TELEGRAM_TOKEN_SECRET <optional: $TELEGRAM_SECRET, if you entered a Telegram bot token>

Then run the "infra" workflow (Actions -> infra -> Run workflow) to see the plan.
EOF
