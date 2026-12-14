#!/usr/bin/env bash
# One-time setup so GitHub Actions can run Terraform for this project, with no keys or secrets anywhere.
# Run it in Google Cloud Shell (https://shell.cloud.google.com), which is already signed in as you. Every input is
# required and has no default, so nothing is trusted by accident:
#
#   git clone https://github.com/<owner>/<repo>
#   PROJECT_ID=<project-id> REGION=<region> GITHUB_REPO=<owner>/<repo> GITHUB_ACTOR=<your-github-login> \
#     <repo>/infra/gcp/bootstrap.sh [--dry-run]
#
# --dry-run checks everything (GitHub ids and rulesets, the project, billing, APIs, the state bucket, existing roles,
# accounts and secrets) and prints each change it would make, without making any and without asking for secret values.
# Run it first after pulling a newer version.
# Names are for you; Google trusts numeric ids, which survive renames (a recreated repository or account gets new ones,
# so nobody can take over a name). The script looks up the repository's id, its owner's id and GITHUB_ACTOR's id on
# GitHub's public API, shows them, and asks you to confirm before changing anything.
#
# It creates (and is safe to re-run; existing pieces are left as they are):
#   - a versioned, private GCS bucket for the Terraform state;
#   - Secret Manager secrets with the Neon connection string and, optionally, the Gmail and Telegram credentials (asked
#     for once, without echoing; asked again if a secret exists without a value);
#   - the service accounts the apps, the weekly job and the scheduler run as;
#   - a "terraform-deployer" service account with only the roles the Terraform in this folder needs (on the secrets,
#     a custom role that manages who reads them but can't read them);
#   - a Workload Identity pool that trusts GitHub's OIDC tokens only from this repository's infra workflow, run by its
#     owner, from a release or a manual run on main, on a protected ref (see "GitHub OIDC trust" below);
#   - offers to remove the auto-created default network (open SSH/RDP firewall rules) and disable the default compute
#     account, asking before each;
# and prints the repository variables to add in GitHub. Re-run it after pulling a newer version: it adds what is missing
# (for example a role the Terraform now needs) and resets the GitHub trust condition to the one below.
set -euo pipefail

usage() {
  sed -n '/^#   PROJECT_ID=/,/bootstrap.sh$/p' "$0" | sed 's/^#   //' >&2
}
fail() { echo "bootstrap.sh: $*" >&2; exit 1; }

confirm() { local answer; read -rp "$1 [y/N] " answer; [[ "$answer" =~ ^[Yy]$ ]]; }

# --dry-run runs every check and lookup but no command that changes anything: change() prints those instead. Printed on
# a copy of stderr, so the commands' own redirections don't hide it.
exec 3>&2
change() {
  if [ -n "$DRY_RUN" ]; then
    echo "  [dry run] would run: $*" >&3
  else
    "$@"
  fi
}

# PROJECT_ID   the Google Cloud project              REGION        where the state bucket lives (= GCP_REGION in GitHub)
# GITHUB_REPO  owner/name of the repository          GITHUB_ACTOR  login of the only account whose runs may sign in
REQUIRED=(PROJECT_ID REGION GITHUB_REPO GITHUB_ACTOR)
DRY_RUN=
case "$*" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  *) usage; fail "takes no arguments except --dry-run; pass every input as a variable (above)." ;;
esac
MISSING=()
for name in "${REQUIRED[@]}"; do [ -n "${!name:-}" ] || MISSING+=("$name"); done
[ "${#MISSING[@]}" -eq 0 ] || { usage; fail "missing required variable(s): ${MISSING[*]}"; }
[[ "$GITHUB_REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || fail "GITHUB_REPO must look like owner/name, got '$GITHUB_REPO'"
[[ "$GITHUB_ACTOR" =~ ^[A-Za-z0-9-]+$ ]] || fail "GITHUB_ACTOR must be a GitHub login, got '$GITHUB_ACTOR'"

github_field() { # <api path> <python expression on the parsed JSON, j>
  local body
  body="$(curl -fsS -H 'Accept: application/vnd.github+json' "https://api.github.com/$1")" || return 1
  python3 -c "import json, sys; j = json.loads(sys.argv[1]); print($2)" "$body"
}
read -r GITHUB_REPO_ID GITHUB_OWNER_ID OWNER_LOGIN OWNER_TYPE REPO_NAME < <(
  github_field "repos/$GITHUB_REPO" 'j["id"], j["owner"]["id"], j["owner"]["login"], j["owner"]["type"], j["full_name"]'
) || fail "couldn't read $GITHUB_REPO from GitHub"
read -r GITHUB_ACTOR_ID ACTOR < <(github_field "users/$GITHUB_ACTOR" 'j["id"], j["login"]') ||
  fail "couldn't find the GitHub account $GITHUB_ACTOR"
for name in GITHUB_REPO_ID GITHUB_OWNER_ID GITHUB_ACTOR_ID; do
  [[ "${!name}" =~ ^[0-9]+$ ]] || fail "GitHub returned a non-numeric $name: '${!name}'"
done
# GitHub answers for a renamed repository at its new name: trust the name it reports, which the workflow_ref claim uses.
GITHUB_REPO="$REPO_NAME"
# On a personal repository the owner is the only account that can be trusted to deploy. On an organization's, the
# actor is a person in it, so the script can't tell more than that the account exists.
if [ "$OWNER_TYPE" = User ] && [ "$GITHUB_ACTOR_ID" != "$GITHUB_OWNER_ID" ]; then
  fail "$GITHUB_REPO belongs to $OWNER_LOGIN: GITHUB_ACTOR must be $OWNER_LOGIN, not $ACTOR"
fi
cat <<EOF
Google will trust GitHub tokens only from:
  repository  $GITHUB_REPO   id $GITHUB_REPO_ID
  owner       $OWNER_LOGIN   id $GITHUB_OWNER_ID ($OWNER_TYPE)
  started by  $ACTOR   id $GITHUB_ACTOR_ID
EOF
confirm "Are these right?" || fail "stopped; nothing was changed."

# Google only trusts protected refs (assertion.ref_protected below), but "protected" is whatever the rulesets say. Check
# that main can't be deleted or force-pushed and that v* tags can't be created, moved or deleted except by bypass.
RULESETS="$(curl -fsS -H 'Accept: application/vnd.github+json' "https://api.github.com/repos/$GITHUB_REPO/rulesets")" ||
  fail "couldn't read the rulesets of $GITHUB_REPO from GitHub"
python3 - "$GITHUB_REPO" "$RULESETS" <<'PY' || fail "protect main and the v* tags first (README step 2), then re-run."
import json, sys, urllib.request

repo, listed = sys.argv[1], json.loads(sys.argv[2])
needs = {
    "branch": ({"~ALL", "~DEFAULT_BRANCH", "refs/heads/main"}, {"deletion", "non_fast_forward"}),
    "tag": ({"~ALL", "refs/tags/*", "refs/tags/v*"}, {"creation", "update", "deletion"}),
}
found = {target: set() for target in needs}
for summary in listed:
    if summary.get("enforcement") != "active" or summary.get("target") not in needs:
        continue
    url = f"https://api.github.com/repos/{repo}/rulesets/{summary['id']}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})) as r:
        ruleset = json.load(r)
    refs = ruleset.get("conditions", {}).get("ref_name", {})
    patterns, rules = needs[ruleset["target"]]
    if patterns & set(refs.get("include", [])) and not refs.get("exclude"):
        found[ruleset["target"]] |= {rule["type"] for rule in ruleset.get("rules", [])} & rules
ok = True
for target, (_, rules) in needs.items():
    missing = sorted(rules - found[target])
    if missing:
        ok = False
        print(f"bootstrap.sh: no active {target} ruleset with: {', '.join(missing)}", file=sys.stderr)
sys.exit(0 if ok else 1)
PY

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
BUCKET_ROLE_ID=openbymaBucketManager
# The accounts the apps, the job and the scheduler run as (data "google_service_account" in app.tf).
APP_ACCOUNTS=(openbyma-admin openbyma-app openbyma-weekly openbyma-scheduler)
SECRET_ROLE="projects/$PROJECT_ID/roles/$SECRET_ROLE_ID"

# For this script's gcloud calls only; your gcloud configuration is left as it is.
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')" ||
  fail "can't read project $PROJECT_ID (does it exist, and are you signed in as its owner?)"
[ -n "$DRY_RUN" ] && echo "Dry run: nothing will be changed."

echo "== APIs this script and the deployer need before Terraform can enable the rest"
APIS=(serviceusage.googleapis.com cloudresourcemanager.googleapis.com iam.googleapis.com iamcredentials.googleapis.com
  sts.googleapis.com storage.googleapis.com cloudbilling.googleapis.com billingbudgets.googleapis.com
  secretmanager.googleapis.com)
ENABLED="$(gcloud services list --enabled --format='value(config.name)')"
MISSING_APIS=()
for api in "${APIS[@]}"; do grep -qx "$api" <<<"$ENABLED" || MISSING_APIS+=("$api"); done
if [ "${#MISSING_APIS[@]}" -gt 0 ]; then
  change gcloud services enable "${MISSING_APIS[@]}"
else
  echo "All enabled."
fi

BILLING="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)' 2>/dev/null || true)"
BILLING="${BILLING#billingAccounts/}"
if [ -z "$BILLING" ]; then
  if [ -n "$DRY_RUN" ] && [ "${#MISSING_APIS[@]}" -gt 0 ]; then
    echo "Couldn't read the billing account (the Cloud Billing API isn't enabled yet); a real run checks it."
  else
    fail "project $PROJECT_ID has no billing account linked. Link it in the console (Billing) first."
  fi
fi

echo "== State bucket gs://$BUCKET"
if STATE_BUCKET="$(gcloud storage buckets describe "gs://$BUCKET" --raw --format=json 2>/dev/null)"; then
  # An existing bucket is checked, not trusted: it must be this project's, and a retention policy would stop Terraform
  # from rewriting its state. Access settings and versioning are (re)applied below.
  python3 - "$STATE_BUCKET" "$NUMBER" "$REGION" <<'PY' || fail "gs://$BUCKET can't hold the Terraform state (above)."
import json, sys

bucket, number, region = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3]
if str(bucket.get("projectNumber")) != number:
    sys.exit(f"bootstrap.sh: it belongs to project number {bucket.get('projectNumber')}, not {number}")
if bucket.get("retentionPolicy"):
    sys.exit("bootstrap.sh: it has a retention policy")
if bucket.get("location", "").upper() != region.upper():
    print(f"Note: it is in {bucket.get('location')}, not {region}; that is fine for the state.")
PY
else
  change gcloud storage buckets create "gs://$BUCKET" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention
fi
change gcloud storage buckets update "gs://$BUCKET" --versioning --uniform-bucket-level-access --public-access-prevention \
  >/dev/null

echo "== Service account $SA"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 ||
  change gcloud iam service-accounts create "$SA_NAME" --display-name="Terraform deployer (GitHub Actions)"

ensure_role() { # <role id> <title> <comma-separated permissions>: a custom role in this project, kept up to date
  if gcloud iam roles describe "$1" --project="$PROJECT_ID" >/dev/null 2>&1; then
    change gcloud iam roles update "$1" --project="$PROJECT_ID" --permissions="$3" --stage=GA --quiet >/dev/null
  else
    change gcloud iam roles create "$1" --project="$PROJECT_ID" --title="$2" --permissions="$3" --stage=GA >/dev/null
  fi
}

# Buckets, not their objects: Terraform creates the snapshot bucket and grants the apps access to it, but never reads
# or writes the snapshot. The state bucket's objects come from a grant on that bucket alone (below).
ensure_role "$BUCKET_ROLE_ID" "OpenBYMA bucket manager" \
  storage.buckets.create,storage.buckets.get,storage.buckets.list,storage.buckets.update,storage.buckets.delete,storage.buckets.getIamPolicy,storage.buckets.setIamPolicy

# What infra/gcp/*.tf manages, and nothing else (no Owner/Editor). The app's service accounts are made below, not by
# Terraform, so it only looks them up (serviceAccountViewer): no role that creates accounts or changes who may use
# them, and no project-wide "act as".
for role in \
  roles/run.admin \
  "projects/$PROJECT_ID/roles/$BUCKET_ROLE_ID" \
  roles/cloudscheduler.admin \
  roles/iam.serviceAccountViewer \
  roles/artifactregistry.admin \
  roles/iap.admin \
  roles/serviceusage.serviceUsageAdmin \
  roles/browser; do
  change gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role="$role" \
    --condition=None --quiet >/dev/null
done
# Broader roles that older versions of this script granted.
for role in roles/storage.admin roles/iam.serviceAccountAdmin; do
  change gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA" --role="$role" \
    --condition=None --quiet >/dev/null 2>&1 || true
done
change gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" \
  --role=roles/storage.objectAdmin >/dev/null
# The budget alert lives on the billing account.
change gcloud billing accounts add-iam-policy-binding "$BILLING" --member="serviceAccount:$SA" \
  --role=roles/billing.costsManager >/dev/null

echo "== The app's service accounts: ${APP_ACCOUNTS[*]}"
# The deployer may deploy Cloud Run and Scheduler resources that run as these accounts, and no others.
for account in "${APP_ACCOUNTS[@]}"; do
  gcloud iam service-accounts describe "$account@$PROJECT_ID.iam.gserviceaccount.com" >/dev/null 2>&1 ||
    change gcloud iam service-accounts create "$account" --display-name="OpenBYMA $account"
  change gcloud iam service-accounts add-iam-policy-binding "$account@$PROJECT_ID.iam.gserviceaccount.com" \
    --member="serviceAccount:$SA" --role=roles/iam.serviceAccountUser --condition=None --quiet >/dev/null
done

echo "== Role $SECRET_ROLE: manage who reads a secret, without reading it"
# Terraform only looks a secret up and grants the apps access to it. roles/secretmanager.admin would also let the
# deployer read every value (the Neon connection string, the Gmail password, the Telegram token) and add new ones.
# Exactly what Terraform does with a secret: data "google_secret_manager_secret" (get) and
# google_secret_manager_secret_iam_member (getIamPolicy, setIamPolicy). Cloud Run checks that the app's own account can
# read a secret it mounts, not the deployer.
ensure_role "$SECRET_ROLE_ID" "OpenBYMA secret access manager" \
  secretmanager.secrets.get,secretmanager.secrets.getIamPolicy,secretmanager.secrets.setIamPolicy
grant_secret_iam() { # <secret>: the deployer manages who reads it; older versions of this script granted admin
  change gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$SA" --role="$SECRET_ROLE" >/dev/null
  change gcloud secrets remove-iam-policy-binding "$1" --member="serviceAccount:$SA" --role=roles/secretmanager.admin \
    >/dev/null 2>&1 || true
}

ensure_secret() { # <secret> <prompt> <required|optional> [<value prefix>...]: exists, has a value, deployer may share it
  local secret="$1" prompt="$2" need="$3" value
  shift 3
  if [ -n "$(gcloud secrets versions list "$secret" --filter=state=enabled --format='value(name)' --limit=1 2>/dev/null)" ]; then
    echo "It has a value (to change it: gcloud secrets versions add $secret --data-file=-)."
  elif [ -n "$DRY_RUN" ]; then
    echo "It has no value yet: a real run asks for it ($need)."
  else
    read -rsp "$prompt (not shown$([ "$need" = optional ] && echo "; empty to skip")): " value
    echo
    if [ -z "$value" ]; then
      [ "$need" = optional ] || fail "$secret needs a value"
      if gcloud secrets describe "$secret" >/dev/null 2>&1; then
        echo "Warning: $secret exists but has no enabled version; leave its repository variable unset until it has one."
      fi
    else
      if [ "$#" -gt 0 ]; then
        local prefix ok=
        for prefix in "$@"; do [[ "$value" == "$prefix"* ]] && ok=1; done
        [ -n "$ok" ] || fail "that doesn't look like the right value for $secret"
      fi
      gcloud secrets describe "$secret" >/dev/null 2>&1 ||
        change gcloud secrets create "$secret" --replication-policy=user-managed --locations="$REGION"
      printf '%s' "$value" | gcloud secrets versions add "$secret" --data-file=- >/dev/null
    fi
    unset value
  fi
  if gcloud secrets describe "$secret" >/dev/null 2>&1; then
    grant_secret_iam "$secret"
  fi
}

# Kept out of Terraform on purpose: the values never reach the state, a plan or GitHub. The deployer may only manage
# who reads them (it grants the apps and the weekly job access); it can't read a value itself.
echo "== App database: secret $DB_SECRET (the Neon connection string)"
ensure_secret "$DB_SECRET" "Neon connection string (postgresql://...)" required postgres:// postgresql://

echo "== Weekly summary email: secret $GMAIL_SECRET (optional)"
ensure_secret "$GMAIL_SECRET" "Gmail app password for the weekly summary" optional

echo "== Telegram alerts: secret $TELEGRAM_SECRET (optional)"
ensure_secret "$TELEGRAM_SECRET" "Telegram bot token from @BotFather" optional

echo "== Hardening: the auto-created default network and default compute service account (OpenBYMA uses neither)"
# Enabling Compute creates a "default" network in every region, with firewall rules that admit SSH, RDP and ICMP from
# anywhere, and a default service account that may hold Editor. OpenBYMA never enables Compute, so on a fresh project
# there is nothing to do. In a project where something else uses them, removing them could break it: each step asks.
COMPUTE="$(gcloud services list --enabled --filter=config.name=compute.googleapis.com --format='value(config.name)')"
if [ -n "$COMPUTE" ] && gcloud compute networks describe default >/dev/null 2>&1; then
  IN_USE="$(gcloud compute instances list --filter="networkInterfaces.network ~ /global/networks/default$" \
    --format='value(name)')"
  if [ -n "$IN_USE" ]; then
    echo "Keeping the default network: these VMs use it: $(echo "$IN_USE" | tr '\n' ' ')"
  elif [ -n "$DRY_RUN" ]; then
    echo "The default network exists and no VM uses it: a real run asks whether to delete it."
  elif confirm "Delete the default network and its firewall rules (no VM uses it)?"; then
    for rule in $(gcloud compute firewall-rules list --filter="network ~ /global/networks/default$" --format="value(name)"); do
      change gcloud compute firewall-rules delete "$rule" --quiet
    done
    change gcloud compute networks delete default --quiet
  fi
fi
DEFAULT_SA="$NUMBER-compute@developer.gserviceaccount.com"
# describe prints True for a disabled account; for an enabled one, False or nothing (the API omits a false field).
DEFAULT_SA_DISABLED="$(gcloud iam service-accounts describe "$DEFAULT_SA" --format='value(disabled)' 2>/dev/null ||
  echo missing)"
case "$DEFAULT_SA_DISABLED" in
  "" | False | false)
    if [ -n "$DRY_RUN" ]; then
      echo "The default compute account is enabled: a real run asks whether to disable it."
    elif confirm "Disable the default compute service account and drop its Editor role (breaks anything else that runs as it)?"; then
      # Not bound when the org enforces no automatic grants.
      change gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEFAULT_SA" \
        --role=roles/editor --condition=None --quiet >/dev/null 2>&1 || true
      change gcloud iam service-accounts disable "$DEFAULT_SA" --quiet
    fi
    ;;
  True | true) echo "The default compute account is already disabled." ;;
  missing) echo "There is no default compute account." ;;
  *) echo "Unexpected state of the default compute account: '$DEFAULT_SA_DISABLED'; leaving it as it is." ;;
esac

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
  change gcloud iam workload-identity-pools create "$POOL" --location=global --display-name="GitHub Actions"
if gcloud iam workload-identity-pools providers describe "$PROVIDER" --location=global \
  --workload-identity-pool="$POOL" >/dev/null 2>&1; then
  # Always rewrite it, so a provider made by an older version of this script gets the current condition.
  change gcloud iam workload-identity-pools providers update-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" --attribute-mapping="$MAPPING" --attribute-condition="$CONDITION"
else
  change gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" --display-name="GitHub" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="$MAPPING" --attribute-condition="$CONDITION"
fi
change gcloud iam service-accounts add-iam-policy-binding "$SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/attribute.repository/$GITHUB_REPO" \
  >/dev/null

if [ -n "$DRY_RUN" ]; then
  echo
  echo "Dry run done: nothing was changed. The lines marked [dry run] are what a real run would do."
  exit 0
fi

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
