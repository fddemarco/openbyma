#!/usr/bin/env bash
# Optional clean-up of a new Google Cloud project, separate from bootstrap.sh: OpenBYMA needs neither of these and
# works the same with or without them. Run it in Cloud Shell, as the project's owner:
#
#   PROJECT_ID=<project-id> <repo>/infra/gcp/harden-project.sh [--dry-run]
#
# It removes, asking before each:
#   - the "default" network and its firewall rules, which admit SSH, RDP and ICMP from anywhere (kept if a VM uses it);
#   - the default compute service account's Editor role, and disables that account.
# Enabling the Compute API creates both. OpenBYMA never enables it, so on a fresh project there is nothing to do.
# --dry-run only reports what it finds and what it would do.
set -euo pipefail

usage() {
  sed -n '/^#   PROJECT_ID=/p' "$0" | sed 's/^#   //' >&2
}
fail() { echo "harden-project.sh: $*" >&2; exit 1; }
confirm() { local answer; read -rp "$1 [y/N] " answer; [[ "$answer" =~ ^[Yy]$ ]]; }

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

# For this script's gcloud calls only; your gcloud configuration is left as it is.
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')" ||
  fail "can't read project $PROJECT_ID (does it exist, and are you signed in as its owner?)"
[ -n "$DRY_RUN" ] && echo "Dry run: nothing will be changed."

COMPUTE="$(gcloud services list --enabled --filter=config.name=compute.googleapis.com --format='value(config.name)')"
if [ -z "$COMPUTE" ]; then
  echo "The Compute API is off: there is no default network or default compute account. Nothing to do."
  exit 0
fi

echo "== The default network"
if gcloud compute networks describe default >/dev/null 2>&1; then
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
else
  echo "There is none."
fi

echo "== The default compute service account"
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
