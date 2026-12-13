#!/usr/bin/env bash
# One-time setup of the Google sign-in client that IAP uses in front of the web app. Needed when your Google account is
# outside the project's organization (a personal Gmail, for example); without it IAP answers "You don't have access"
# even to the accounts in USER_ACCESS. Run it in Cloud Shell after the first deploy (the web app must exist):
#
#   PROJECT_ID=<project-id> REGION=us-east1 openbyma/infra/gcp/iap-oauth.sh
#
# Google offers no command or API to create the consent screen or an OAuth client for an External app, so the script
# links to the two console pages, waits for you, and does the rest. The client secret is read without echoing, never
# appears on a command line or in your shell history, and is only written to a private temp file that is deleted
# right after use. Safe to re-run, for example after rotating the secret.
set -euo pipefail

fail() { echo "iap-oauth.sh: $*" >&2; echo "usage: PROJECT_ID=<project-id> REGION=<region> $0" >&2; exit 1; }
# PROJECT_ID: the Google Cloud project. REGION: where the web app runs (= GCP_REGION in GitHub). No defaults.
[ "$#" -eq 0 ] || fail "takes no arguments; pass PROJECT_ID and REGION as variables."
MISSING=()
for name in PROJECT_ID REGION; do [ -n "${!name:-}" ] || MISSING+=("$name"); done
[ "${#MISSING[@]}" -eq 0 ] || fail "missing required variable(s): ${MISSING[*]}"
SERVICES=(openbyma openbyma-admin) # the user app and the admin app in app.tf; fixed, not inputs
iap_flags() { echo --project="$PROJECT_ID" --resource-type=cloud-run --region="$REGION" --service="$1"; }

for SERVICE in "${SERVICES[@]}"; do
  gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --format='value(name)' >/dev/null ||
    { echo "Cloud Run service $SERVICE not found in $REGION. Deploy first (publish a release), then run this."; exit 1; }
done

cat <<EOF

== 1. Consent screen (skip if you already set it up)
Open https://console.cloud.google.com/auth/overview?project=$PROJECT_ID and click Get started:
  - App name: OpenBYMA; support email and developer contact: your email.
  - Audience: External. Either leave it in Testing and add every person in USER_ACCESS and ADMIN_ACCESS as a test
    user, or (needed for group: and domain: entries) press Publish app: IAP asks only for name and email, which need
    no review by Google, and IAP still decides who gets in.

== 2. OAuth client
Open https://console.cloud.google.com/auth/clients/create?project=$PROJECT_ID
  - Application type: Web application; name: IAP openbyma. Create it, then copy its client ID and secret.
EOF

while :; do
  read -rp $'\nClient ID (ends in .apps.googleusercontent.com): ' CLIENT_ID
  [[ "$CLIENT_ID" == *.apps.googleusercontent.com ]] && break
  echo "That doesn't look like a client ID."
done

cat <<EOF

== 3. Redirect URI
Edit the client you just made, add this under Authorized redirect URIs, and Save:

  https://iap.googleapis.com/v1/oauth/clientIds/$CLIENT_ID:handleRedirect

EOF
read -rp 'Press Enter once it is saved. '

read -rsp $'\nClient secret (not shown): ' CLIENT_SECRET
echo
[ -n "$CLIENT_SECRET" ] || { echo "No secret given."; exit 1; }

umask 077
SETTINGS="$(mktemp)"
trap 'rm -f "$SETTINGS"' EXIT
printf 'accessSettings:\n  oauthSettings:\n    clientId: %s\n    clientSecret: %s\n' "$CLIENT_ID" "$CLIENT_SECRET" >"$SETTINGS"
unset CLIENT_SECRET

for SERVICE in "${SERVICES[@]}"; do
  echo "== 4. Applying it to IAP on $SERVICE"
  # shellcheck disable=SC2046 # the flags are words without spaces
  gcloud iap settings set "$SETTINGS" $(iap_flags "$SERVICE") >/dev/null
  # shellcheck disable=SC2046
  SET_ID="$(gcloud iap settings get $(iap_flags "$SERVICE") --format='value(accessSettings.oauthSettings.clientId)')"
  if [ "$SET_ID" != "$CLIENT_ID" ]; then
    echo "IAP on $SERVICE reports client ID '$SET_ID', not $CLIENT_ID. Check the output above for an error."
    exit 1
  fi
done
rm -f "$SETTINGS"
echo "Done. IAP now signs people in with $CLIENT_ID on both apps."
echo "Open each app in a private window: sign in with an allowed account and it loads (allow a couple of minutes)."
