#!/usr/bin/env bash
# The weekly load, run by the "openbyma-weekly" Cloud Run job (Cloud Scheduler on Saturdays, or
# the app's Recover button with SOURCES / RECOVER_FROM / RECOVER_TO overrides). Restores the
# warehouse from the GCS snapshot, loads BYMA and Yahoo, rebuilds dbt and the indicators, and
# publishes the snapshot again. Runs are recorded in Neon (DATABASE_URL), so the app shows
# them. Whatever loaded is published even if a step fails; the job then exits non-zero. On regular
# runs it then checks everyone's alerts and sends each user their weekly summary (if
# GMAIL_APP_PASSWORD is set), to where each user asked on the Settings page.
set -uo pipefail
cd "$(dirname "$0")/../backend"

SOURCES="${SOURCES:-both}"
RECOVER_FROM="${RECOVER_FROM:-}"
RECOVER_TO="${RECOVER_TO:-}"
for name in DATABASE_URL GCS_BUCKET DATA_DIR; do
  [ -n "${!name:-}" ] || { echo "$name is not set" >&2; exit 1; }
done

recovery=()
[ -n "$RECOVER_FROM" ] && recovery+=(--recover-from "$RECOVER_FROM")
[ -n "$RECOVER_TO" ] && recovery+=(--recover-to "$RECOVER_TO")

set -e
python -m scripts.load_byma seed
python -m scripts.sync_data pull
set +e

failed=()
step() { # <name> <command...>
  local name="$1"
  shift
  echo "== $name"
  "$@" || failed+=("$name")
}
[ "$SOURCES" != yahoo ] && step byma python -m scripts.load_byma candles "${recovery[@]}"
[ "$SOURCES" != byma ] && step yahoo python -m scripts.load_byma yahoo "${recovery[@]}"
step cedears python -m scripts.load_byma cedears-sync
step dbt dbt build --project-dir ../transform --profiles-dir ../transform \
  --vars "{duckdb_path: '$DATA_DIR/warehouse.duckdb'}"
step indicators python -m scripts.load_byma indicators

set -e
python -m scripts.sync_data push --message "Weekly update ${CLOUD_RUN_EXECUTION:-manual}"
set +e
if [ -z "$RECOVER_FROM" ]; then
  step alerts python -m scripts.users alerts --send
  [ -n "${GMAIL_APP_PASSWORD:-}" ] && step summary python -m scripts.users summary --send
fi
if [ "${#failed[@]}" -gt 0 ]; then
  echo "Failed: ${failed[*]}. A failed load is marked failed in the app; the data that loaded was published." >&2
  exit 1
fi
