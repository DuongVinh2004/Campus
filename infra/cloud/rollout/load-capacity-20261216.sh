#!/usr/bin/env bash
# Rehearsed 2026-12-16 on a fresh snapshot of the cloud server: API down 49 s, 9 441 learning rows moved, 0 tracebacks.
# Build the inputs from the repository: git diff --name-only origin/main..HEAD | grep -vE "^(tests|docs)/" > deploy-files.txt;
# git archive HEAD -o deploy-load.tar $(cat deploy-files.txt). Rollback: restore the code tar, campus247-api.service,
# the Caddyfile and the learning config.json from the backup folder the script prints, then restart the services.
# Load-plan deploy (branch feat/load-capacity-1000): code + API unit + Caddy + learning store SQLite -> PostgreSQL.
# usage: sudo bash deploy_load.sh <expected short hostname>    (inputs in /tmp: deploy-load.tar, deploy-files.txt)
set -euo pipefail
EXPECT=${1:?expected hostname}
[ "$(hostname -s)" = "$EXPECT" ] || { echo "host is $(hostname -s), expected $EXPECT"; exit 1; }
ROOT=/opt/campus247; cd "$ROOT"
STAMP=$(date +%Y%m%d-%H%M%S)
DB=campus247_knowledge_local_20261023
LC=$(grep '^CAMPUS_LEARNING_CONFIG=' /etc/campus247/campus247.env | cut -d= -f2-)
log() { echo "$(date +%T) $*"; }

# 0. Render the new API unit first and stop if any other unit would change.
rm -rf /tmp/deploy-x /tmp/units-new; mkdir -p /tmp/deploy-x; tar -xf /tmp/deploy-load.tar -C /tmp/deploy-x
sudo -u campus247 env PYTHONPATH=$ROOT/scripts $ROOT/.venv/bin/python /tmp/deploy-x/infra/cloud/render_units.py \
  --profile cloud --root $ROOT --user campus247 --node /usr/local/bin/node --out /tmp/units-new >/dev/null
for f in /tmp/units-new/*; do n=$(basename "$f")
  if [ "$n" != campus247-api.service ] && ! cmp -s "$f" "/etc/systemd/system/$n"; then echo "unexpected change in $n"; diff "/etc/systemd/system/$n" "$f" || true; exit 1; fi
done
log "units: only campus247-api.service changes"

# 1. Backups: SQLite stores (online), env, units, Caddyfile, the PostgreSQL database, the files replaced.
DATA=/var/backups/campus247-data-before-$STAMP; mkdir -m 700 "$DATA"
cp -p /etc/campus247/campus247.env "$DATA/"; cp -p /etc/systemd/system/campus247-api.service /etc/caddy/Caddyfile "$DATA/"
python3 - "$DATA" <<'PY'
import sqlite3, sys, pathlib
out = pathlib.Path(sys.argv[1]); n = 0
for p in sorted(pathlib.Path("infra/local").glob("*/*.sqlite3")):
    src = sqlite3.connect(f"file:{p}?mode=ro", uri=True); dst = sqlite3.connect(out / "_".join(p.parts))
    src.backup(dst); dst.close(); src.close(); n += 1
print(f"sqlite backups: {n}")
PY
cp -p "$LC" "$DATA/learning-config.json"
existing=$(while read -r f; do if [ -e "$f" ]; then echo "$f"; fi; done < /tmp/deploy-files.txt)
printf '%s\n' "$existing" > /tmp/deploy-existing.txt
tar -cf /var/backups/campus247-code-before-$STAMP.tar -T /tmp/deploy-existing.txt
chmod 600 "$DATA"/*
log "backups: $DATA, /var/backups/campus247-code-before-$STAMP.tar"

# 2. Code (owner and mode as the rest of the bundle), Caddyfile, API unit.
tar -xf /tmp/deploy-load.tar --no-same-owner -C "$ROOT"
log "code: $(tar -tf /tmp/deploy-load.tar | grep -vc '/$') files"
sed 's/{$CAMPUS247_DOMAIN}/campus247.duckdns.org/' infra/cloud/Caddyfile.example > /tmp/Caddyfile.new
caddy validate --config /tmp/Caddyfile.new --adapter caddyfile >/dev/null 2>&1 || { echo "caddy validate failed"; exit 1; }
install -m 0644 /tmp/Caddyfile.new /etc/caddy/Caddyfile && systemctl reload caddy
install -m 0644 /tmp/units-new/campus247-api.service /etc/systemd/system/campus247-api.service
systemctl daemon-reload
log "caddy reloaded, API unit installed"

# 3. Model server with the crash-safe accounting (chat embeds wait while it loads).
# The old server writes its records in place: one stopped mid-write leaves an empty record and the next start refuses
# the whole folder. An empty record holds nothing, so it is moved aside (kept, renamed) before the start.
systemctl stop campus247-models
find infra/local/campus-run-*/models -maxdepth 1 -name '*.json' -size 0 -print | while read -r f; do
  mv -n -- "$f" "$f.empty-at-$STAMP"; log "moved aside empty record $f"; done
systemctl start campus247-models || true
for i in $(seq 1 150); do s=$(systemctl is-active campus247-models); [ "$s" = active ] && break; sleep 2; done
[ "$(systemctl is-active campus247-models)" = active ] || { log "model server did not start; API untouched, stop here"; exit 1; }
log "models $(systemctl is-active campus247-models)"

# 4. Learning store to PostgreSQL: the API is stopped from here until it starts again.
T0=$(date +%s)
systemctl stop campus247-api
sudo -u postgres pg_dump -p 55437 -Fc $DB > "$DATA/db-before-0034.dump"; chmod 600 "$DATA/db-before-0034.dump"
log "pg_dump $(stat -c %s "$DATA/db-before-0034.dump") bytes"
run() { sudo -u campus247 env PYTHONPATH=services/api/src:scripts CAMPUS_LEARNING_CONFIG="$LC" .venv/bin/python -B "$@"; }
run scripts/knowledge_platform.py migrate --revision 0034 2>&1 | tail -1
run scripts/learning_move_to_postgres.py --config "$LC" --check > /tmp/move-check.json
python3 -c 'import json; d=json.load(open("/tmp/move-check.json")); print("check", {k: d.get(k) for k in ("ok","rows","schema","collections_without_table")})'
run scripts/learning_move_to_postgres.py --config "$LC" --apply | python3 -c 'import json,sys; d=json.load(sys.stdin); print("apply", {k: d[k] for k in ("applied","rows","seconds","schema","config_backup")})'
systemctl start campus247-api
for i in $(seq 1 90); do curl -sf -m 3 http://127.0.0.1:8015/v1/knowledge/platform/availability >/dev/null && break; sleep 2; done
log "api $(systemctl is-active campus247-api); API down $(( $(date +%s) - T0 )) s"

# 5. Checks.
sleep 10
SINCE=$(systemctl show -p ActiveEnterTimestamp --value campus247-api)
echo "leaders since start: $(journalctl -u campus247-api --since "$SINCE" --no-pager | grep -c leader_acquired)"
echo "tracebacks since start: $(journalctl -u campus247-api --since "$SINCE" --no-pager | grep -c Traceback)"
echo "learning worker: $(journalctl -u campus247-api --since "$SINCE" --no-pager | grep -c 'Learning worker unavailable') unavailable lines"
systemctl show -p Environment --value campus247-api | tr ' ' '\n' | grep -E 'OPENBLAS|OMP'
systemctl show -p Wants -p Requires --value campus247-api | tr '\n' ' '; echo
python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); print("learning storage", c["storage"], c.get("database_name"))' "$LC"
grep -n "max_requests=300" services/api/src/campus247/bootstrap/app.py | head -1
for p in / /login /chat /learning /staff; do echo "$p $(curl -s -o /dev/null -w '%{http_code}' -m 10 --resolve campus247.duckdns.org:443:127.0.0.1 https://campus247.duckdns.org$p)"; done
log "done; rollback inputs in $DATA"
