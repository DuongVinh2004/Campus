#!/usr/bin/env bash
# Learning materials on the cloud host (owner decision 2026-12-07: on).
#   sudo bash infra/cloud/install_learning.sh [/opt/campus247] [campus247]
# Makes, once, a new learning state folder: synthetic learning accounts (credentials.json, mode 0600, never printed), a blob folder, an
# empty store in the learning tables of the runtime database (restored and migrated before this), and a config whose uploads are scanned
# by the packaged clamd. Learning explanations (AI) are allowed only on the synthetic fixture PDF made here. Then it points the
# environment file at that config. Restart the API afterwards.
set -euo pipefail
ROOT=${1:-/opt/campus247}
RUN_USER=${2:-campus247}
ENV_FILE=/etc/campus247/campus247.env
DIR_REL=infra/local/learning-cloud-20261208
DIR="$ROOT/$DIR_REL"
TENANT=huce-local-public
PY="$ROOT/.venv/bin/python"
cd "$ROOT"

if [ ! -f "$DIR/config.json" ]; then
  FIXTURE="$ROOT/infra/local/learning-cloud-fixture.pdf"
  # A one-page synthetic PDF (no real course content), the only source learning explanations may use.
  sudo -u "$RUN_USER" "$PY" - "$FIXTURE" <<'PY'
import sys
text = "Tai lieu tong hop thu nghiem Campus 24/7: khong phai hoc lieu that."
stream = f"BT /F1 12 Tf 50 750 Td ({text}) Tj ET".encode()
objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
out, offsets = bytearray(b"%PDF-1.4\n"), []
for i, body in enumerate(objs, 1):
    offsets.append(len(out)); out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
xref = len(out)
out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
open(sys.argv[1], "wb").write(out)
PY
  sudo -u "$RUN_USER" env PYTHONPATH="$ROOT/services/api/src:$ROOT/scripts" "$PY" -B scripts/learning_local_setup.py \
    --directory "$DIR_REL" --tenant "$TENANT" --synthetic-fixture "$FIXTURE" --second-student --storage postgres
  chmod 600 "$DIR/credentials.json"
  # Cloud: uploads go through the packaged clamd; the fixture hash is the only source learning explanations may use.
  sudo -u "$RUN_USER" "$PY" - "$DIR/config.json" <<'PY'
import json, sys
path = sys.argv[1]
config = json.load(open(path, encoding="utf-8"))
config.update(scanner_mode="clamd", scanner_socket="/run/clamav/clamd.ctl", scanner_max_database_age_hours=72,
              ai_synthetic_source_sha256=list(config["synthetic_fixture_sha256"]))
json.dump(config, open(path, "w", encoding="utf-8"), indent=2)
PY
fi

set_env() {
  if grep -q "^$1=" "$ENV_FILE"; then sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE"; else printf '%s=%s\n' "$1" "$2" >> "$ENV_FILE"; fi
}
grep -q '^# Learning materials' "$ENV_FILE" || printf '\n# Learning materials (infra/cloud/install_learning.sh). Comments stay on their own line.\n' >> "$ENV_FILE"
set_env CAMPUS_LEARNING_CONFIG "$DIR/config.json"
set_env CAMPUS_LEARNING_AI_ENABLED true
echo "learning config: $DIR/config.json (accounts in credentials.json, not printed)"
