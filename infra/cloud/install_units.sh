#!/usr/bin/env bash
# Put the systemd units, timers and commands of this version in place. Called by install.sh, and by deploy.py when one of them
# changed. Starts no long-running service. Run as root; idempotent.
set -euo pipefail
ROOT="${CAMPUS247_ROOT:-/opt/campus247}"
RUN_USER="${CAMPUS247_USER:-campus247}"
PROFILE="${CAMPUS247_PROFILE:-cloud}"
SKIP_SERVICES="${CAMPUS247_SKIP_SERVICES:-0}"   # 1 in a container without systemd
# The public name: given by install.sh, else read from the proxy that is already set up.
DOMAIN="${CAMPUS247_DOMAIN:-$(sed -nE 's/^([A-Za-z0-9.-]+\.[A-Za-z]+) \{$/\1/p' /etc/caddy/Caddyfile 2>/dev/null | head -n 1 || true)}"

"$ROOT/.venv/bin/python" "$ROOT/infra/cloud/render_units.py" --profile "$PROFILE" --root "$ROOT" --user "$RUN_USER" \
  --python "$ROOT/.venv/bin/python" --node /usr/local/bin/node --out /etc/systemd/system
install -d -m 0755 /etc/systemd/journald.conf.d
install -m 0644 "$ROOT/infra/cloud/journald-campus247.conf" /etc/systemd/journald.conf.d/campus247.conf
rm -f /etc/logrotate.d/campus247  # an earlier version of this kit rotated files that no service writes
install -m 0755 "$ROOT/infra/cloud/backup.sh" /usr/local/sbin/campus247-backup
install -m 0755 "$ROOT/infra/cloud/restore.sh" /usr/local/sbin/campus247-restore
install -m 0755 "$ROOT/infra/cloud/rehearse.sh" /usr/local/sbin/campus247-rehearse
if [ "$SKIP_SERVICES" != 1 ]; then
  systemctl daemon-reload
  systemctl restart systemd-journald  # reads the retention limits
  systemctl enable campus247-models campus247-gateway campus247-api campus247-worker campus247-frontend campus247-asr >/dev/null
  install -m 0644 "$ROOT/infra/cloud/campus247-backup.service" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-backup.timer" /etc/systemd/system/
  systemctl enable --now campus247-backup.timer >/dev/null
  # Model-accounting records: two or three files per inference, archived daily into one tar.gz per day (compact_ledgers.py).
  install -m 0644 "$ROOT/infra/cloud/campus247-compact.service" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-compact.timer" /etc/systemd/system/
  systemctl enable --now campus247-compact.timer >/dev/null
  install -m 0644 "$ROOT/infra/cloud/campus247-rehearsal.service" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-rehearsal.timer" /etc/systemd/system/
  systemctl enable --now campus247-rehearsal.timer >/dev/null
  # Weekly: can the copy that left the server be read back? Does nothing until off-site storage is configured.
  install -m 0644 "$ROOT/infra/cloud/campus247-offsite-check.service" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-offsite-check.timer" /etc/systemd/system/
  systemctl enable --now campus247-offsite-check.timer >/dev/null
  # Its service is rendered with the API unit above (same index and sandbox).
  install -m 0644 "$ROOT/infra/cloud/campus247-retrieval-check.timer" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable --now campus247-retrieval-check.timer >/dev/null
  # Scanned pages and PowerPoint of the learning materials: systemd starts a confined process for every file (packages: install_reader.sh).
  install -m 0644 "$ROOT/infra/cloud/campus247-reader.socket" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-reader@.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable campus247-reader.socket >/dev/null
  systemctl restart campus247-reader.socket
  # Security updates of the operating system, every night.
  command -v unattended-upgrade >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq unattended-upgrades
  install -m 0644 "$ROOT/infra/cloud/52campus247-security-updates" /etc/apt/apt.conf.d/52campus247-security-updates
  install -d /etc/systemd/system/apt-daily-upgrade.timer.d
  install -m 0644 "$ROOT/infra/cloud/campus247-upgrade.conf" /etc/systemd/system/apt-daily-upgrade.timer.d/campus247.conf
  systemctl daemon-reload
  systemctl enable apt-daily.timer apt-daily-upgrade.timer >/dev/null
  systemctl restart apt-daily-upgrade.timer
  # Watchdog outside the application, and an alert when a long-running unit fails for good.
  install -m 0644 "$ROOT/infra/cloud/campus247-watchdog.service" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-watchdog.timer" /etc/systemd/system/
  install -m 0644 "$ROOT/infra/cloud/campus247-alert@.service" /etc/systemd/system/
  for unit in campus247-api campus247-gateway campus247-models campus247-worker campus247-frontend campus247-asr; do
    install -d "/etc/systemd/system/$unit.service.d"
    install -m 0644 "$ROOT/infra/cloud/campus247-onfailure.conf" "/etc/systemd/system/$unit.service.d/onfailure.conf"
  done
  [ -f /etc/campus247/alerts.env ] || install -m 0640 -g "$RUN_USER" "$ROOT/infra/cloud/alerts.env.example" /etc/campus247/alerts.env
  { [ -z "$DOMAIN" ] || echo "CAMPUS247_DOMAIN=$DOMAIN"
    [ ! -d "$ROOT/.tooling/asr-20261126/.venv" ] || echo "CAMPUS247_WATCH_ASR=http://127.0.0.1:18083/health"; } > /etc/campus247/watchdog.env
  chmod 0644 /etc/campus247/watchdog.env
  systemctl daemon-reload
  systemctl enable --now campus247-watchdog.timer >/dev/null
fi
