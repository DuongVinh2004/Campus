#!/usr/bin/env bash
# Build the Word file and the PDF in ../build. Usage: bash tools/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."
NODE_PATH="E:\\thesis-tools\\node_modules" node tools/build_docx.cjs | tail -1
name=$(ls -t build/*_Baocao_*.docx | head -1)
/e/thesis-tools/LibreOffice/program/python.exe tools/lo_render.py "$name" "${name%.docx}.pdf" build/toc.json
cp "${name%.docx}.pdf" build/BaoCao.pdf
python -X utf8 tools/check_pdf.py "$name" build/BaoCao.pdf
