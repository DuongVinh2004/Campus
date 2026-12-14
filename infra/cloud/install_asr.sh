#!/usr/bin/env bash
# Voice questions (input.voice) on the cloud host: the speech-recognition venv and the pinned faster-whisper small model.
#   sudo bash infra/cloud/install_asr.sh [/opt/campus247] [campus247]
# Idempotent: an existing venv is re-synced to infra/cloud/asr-requirements.lock.txt, a model file whose SHA-256 already matches is kept.
set -euo pipefail
ROOT=${1:-/opt/campus247}
RUN_USER=${2:-campus247}
TOOL="$ROOT/.tooling/asr-20261126"
MODEL="$TOOL/models/faster-whisper-small"
REV=536b0662742c02347bc0e980a01041f333bce120   # Systran/faster-whisper-small, MIT; model.bin pinned in scripts/serve_asr.py
MODEL_SHA=3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671

install -d -o "$RUN_USER" -g "$RUN_USER" "$TOOL" "$TOOL/models" "$MODEL"
if [ ! -x "$TOOL/.venv/bin/python" ]; then
  UV_PYTHON_INSTALL_DIR=/opt/uv-python /opt/uv/bin/uv venv -q --python 3.12 "$TOOL/.venv"
fi
UV_PYTHON_INSTALL_DIR=/opt/uv-python VIRTUAL_ENV="$TOOL/.venv" /opt/uv/bin/uv pip install -q -r "$ROOT/infra/cloud/asr-requirements.lock.txt"

for f in config.json tokenizer.json vocabulary.txt model.bin; do
  if [ "$f" = model.bin ] && [ -f "$MODEL/$f" ] && echo "$MODEL_SHA  $MODEL/$f" | sha256sum -c --status; then continue; fi
  if [ "$f" != model.bin ] && [ -s "$MODEL/$f" ]; then continue; fi
  curl -fsSL --retry 3 -o "$MODEL/$f.part" "https://huggingface.co/Systran/faster-whisper-small/resolve/$REV/$f"
  mv "$MODEL/$f.part" "$MODEL/$f"
done
echo "$MODEL_SHA  $MODEL/model.bin" | sha256sum -c --quiet
chown -R "$RUN_USER:$RUN_USER" "$TOOL"
echo "asr ready: $("$TOOL/.venv/bin/python" -c 'import faster_whisper; print("faster-whisper", faster_whisper.__version__)')"
