#!/usr/bin/env bash
# Build the Word file and the PDF in ../build. Usage: bash tools/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."
NODE_PATH="E:\\thesis-tools\\node_modules" node tools/build_docx.cjs | tail -1
name=$(ls -t build/*_Baocao_*.docx | head -1)
python -X utf8 tools/pdf_source.py "$name" build/_pdf_source.docx
/e/thesis-tools/LibreOffice/program/python.exe tools/lo_render.py build/_pdf_source.docx "${name%.docx}.pdf" build/toc.json
rm build/_pdf_source.docx
cp "${name%.docx}.pdf" build/BaoCao.pdf
python -X utf8 tools/check_pdf.py "$name" build/BaoCao.pdf
python -X utf8 tools/check_margins.py build/BaoCao.pdf
