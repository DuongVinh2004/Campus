#!/usr/bin/env bash
# The programs that read scanned lecture pages and turn PowerPoint into PDF (campus247-reader@.service), from Ubuntu's own archive, so
# that its security updates reach them. The fonts have the measures of Times New Roman, Arial and Calibri, so slides made with those keep
# their line breaks. Not fonts-crosextra-caladea for Cambria: it has no Vietnamese letters, and the text of such a slide could then not
# be read back from the PDF. Without the screen parts of LibreOffice.
#   sudo bash infra/cloud/install_reader.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l   # l: say which services should restart, restart none
apt-get install -y -qq --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-vie libreoffice-impress-nogui \
  fonts-liberation fonts-crosextra-carlito fonts-dejavu-core
for program in /usr/bin/pdfinfo /usr/bin/pdftoppm /usr/bin/tesseract /usr/lib/libreoffice/program/soffice.bin; do test -x "$program"; done
dpkg-query -W -f '${Package} ${Version}\n' poppler-utils tesseract-ocr tesseract-ocr-vie libreoffice-impress-nogui
