"""Copy the Word file for LibreOffice, with Word 2010 line breaking (compatibility mode 14).

In mode 15 LibreOffice squeezes the spaces of a justified line to fit one more word. When a line mixes bold or
monospaced text with plain text it squeezes too little, and the line passes the right margin by up to 3.5 mm.
Mode 14 leaves the word for the next line. The delivered Word file keeps mode 15.

Usage: python pdf_source.py report.docx copy.docx
"""
import re
import sys
import zipfile

SETTING = re.compile(r'<w:compatSetting [^>]*w:name="compatibilityMode"[^>]*/>')


def main(source, target):
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            if item.filename == "word/settings.xml":
                text, found = SETTING.subn(lambda m: re.sub(r'w:val="\d+"', 'w:val="14"', m.group(0)), data.decode("utf-8"))
                if found != 1:
                    raise SystemExit(f"{found} compatibilityMode settings in {source}, expected 1")
                data = text.encode("utf-8")
            new.writestr(item, data)


if __name__ == "__main__":
    main(*sys.argv[1:3])
