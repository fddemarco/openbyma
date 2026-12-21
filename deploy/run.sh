#!/usr/bin/env bash
# The run job ("openbyma-run"): one load started from the admin app, in its own container,
# stopped by Google at the job's timeout. The admin app passes the arguments: "run <id>" or
# "chain". See backend/scripts/run_job.py.
set -euo pipefail
cd "$(dirname "$0")/../backend"
for name in DATABASE_URL GCS_BUCKET DATA_DIR; do
  [ -n "${!name:-}" ] || { echo "$name is not set" >&2; exit 1; }
done
exec python -m scripts.run_job "$@"
