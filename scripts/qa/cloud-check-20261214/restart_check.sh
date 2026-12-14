#!/usr/bin/env bash
set -uo pipefail
systemctl restart campus247-api campus247-frontend
for i in $(seq 1 60); do
  s=$(curl -s -m 5 http://127.0.0.1:8015/health/ready | head -c 20)
  case "$s" in *ready*) echo "ready after $((i*5))s"; break;; esac
  sleep 5
done
systemctl is-active campus247-api campus247-frontend caddy campus247-models campus247-gateway
grep -E '^CAMPUS247_(FRONTEND_NAME|REMOTE_PASSWORD_LOGIN)=' /etc/campus247/campus247.env
echo "error lines: $(journalctl -u campus247-api --since '-6 min' --no-pager | grep -ciE 'error|traceback')"
echo "leaders: $(journalctl -u campus247-api --since '-6 min' --no-pager | grep -c leader_acquired)"
free -m | sed -n 2p
for p in /login /chat /knowledge/documents /staff; do
  echo "$p $(curl -s -o /dev/null -w '%{http_code}' -m 10 http://127.0.0.1:8015$p)"
done
