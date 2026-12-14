#!/usr/bin/env bash
# Apply a code update to /opt/campus247: back up the files it replaces or removes, extract, remove deleted files, rebuild the UI.
set -euo pipefail
ROOT=/opt/campus247
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=/var/backups/campus247-code-before-$STAMP.tar
cd "$ROOT"
cat /tmp/deploy-files.txt /tmp/deploy-removed.txt | sort -u > /tmp/deploy-backup-list.txt
existing=$(while read -r f; do [ -e "$f" ] && echo "$f"; done < /tmp/deploy-backup-list.txt)
printf '%s\n' "$existing" > /tmp/deploy-backup-existing.txt
tar -cf "$BACKUP" -T /tmp/deploy-backup-existing.txt
echo "backup: $BACKUP ($(tar -tf "$BACKUP" | wc -l) files)"
tar -xf /tmp/deploy.tar --no-same-owner -C "$ROOT"
echo "extracted $(tar -tf /tmp/deploy.tar | wc -l) files"
while read -r f; do [ -n "$f" ] && [ -e "$f" ] && rm -f -- "$f" && echo "removed $f"; done < /tmp/deploy-removed.txt
CAMPUS247_ROOT=/opt/campus247 infra/cloud/build_frontend.sh 2>&1 | tail -5
grep '^CAMPUS247_FRONTEND_NAME=' /etc/campus247/campus247.env
