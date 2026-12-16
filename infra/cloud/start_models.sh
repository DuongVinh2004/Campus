#!/usr/bin/env bash
# Start the model server with a FRESH state directory (the server refuses to reuse one, so a plain restart of the unit with a fixed
# --state path fails with "fresh owned model namespace required"). The new directory continues from the newest earlier one.
#   start_models.sh <python> [root]
set -euo pipefail
PY="${1:?python}"
ROOT="${2:-/opt/campus247}"
cd "$ROOT"
# The newest earlier directory that holds retained accounting. A start that failed before writing any (a slow cold disk on a
# fresh clone, 2026-12-16) leaves an empty directory behind; taking that one made every later start fail as well.
PREDECESSOR=""
for dir in $(ls -d "$ROOT"/infra/local/campus-run-*/models 2>/dev/null | sort -r); do
  if [ -f "$dir/resource-transition.json" ] || compgen -G "$dir/native-*-reservation.json" >/dev/null \
      || compgen -G "$dir/http-*-reservation.json" >/dev/null; then
    PREDECESSOR="$dir"
    break
  fi
done
PREDECESSOR="${PREDECESSOR:-${CAMPUS247_MODELS_PREDECESSOR:?no earlier model state found and CAMPUS247_MODELS_PREDECESSOR is not set}}"
STATE="$ROOT/infra/local/campus-run-cloud-$(date +%Y%m%d%H%M%S)/models"
mkdir -p "$(dirname "$STATE")"
exec "$PY" -B -u scripts/serve_rag_models.py --state "$STATE" --predecessor "$PREDECESSOR" --accounting-only
