#!/usr/bin/env bash
# Daily backup (systemd timer). Keeps the 14 newest backups.
# Then, when off-site storage is configured (/etc/campus247/offsite.env, written by the GCP startup script), copies the
# newest backup off the server with restic and prunes old snapshots. offsite.py runs as root because the restic password
# file is root-only; any failure fails the unit, which raises the OnFailure alert.
set -euo pipefail
PY=/opt/campus247/.venv/bin/python
BACKUPS=/var/backups/campus247
# The timer gets this from the unit; a run by hand reads it from the same environment file.
if [ -z "${CAMPUS_LEARNING_CONFIG:-}" ] && [ -r /etc/campus247/campus247.env ]; then
  CAMPUS_LEARNING_CONFIG=$(sed -n 's/^CAMPUS_LEARNING_CONFIG=//p' /etc/campus247/campus247.env | tail -n 1 | tr -d '"\r')
fi
export CAMPUS_LEARNING_CONFIG="${CAMPUS_LEARNING_CONFIG:-}"
# Exit status 3: written and verified, but learning files are missing. It is still copied off-site, then the unit fails.
STATUS=0
runuser -u "${CAMPUS247_USER:-campus247}" -- "$PY" /opt/campus247/infra/cloud/backup.py backup \
  --root /opt/campus247 --out "$BACKUPS" --pg-bin /usr/lib/postgresql/17/bin --keep 14 || STATUS=$?
[ "$STATUS" = 0 ] || [ "$STATUS" = 3 ] || exit "$STATUS"
if [ -f /etc/campus247/offsite.env ]; then
  set -a; . /etc/campus247/offsite.env; set +a
  "$PY" /opt/campus247/infra/cloud/offsite.py push --backups "$BACKUPS"
  "$PY" /opt/campus247/infra/cloud/offsite.py forget --backups "$BACKUPS"
fi
exit "$STATUS"
