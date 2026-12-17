"""Open the thesis .docx in LibreOffice, refresh every index (contents, figures, tables), export a PDF.

Run with LibreOffice's own Python:  <LO>/program/python.exe lo_render.py in.docx out.pdf [toc.json]
toc.json (optional) receives the refreshed index lines with their page numbers, used to check the page budget.
"""
import json
import os
import subprocess
import sys
import time

import uno
from com.sun.star.beans import PropertyValue

LO = os.path.dirname(sys.executable)
SOFFICE = os.path.join(LO, "soffice.exe")
PIPE = "thesis_render_pipe"


def prop(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def main(src, out, toc_out=None):
    # A profile path with spaces breaks -env:UserInstallation, so keep it under the tools folder.
    profile = uno.systemPathToFileUrl(os.environ.get("THESIS_LO_PROFILE", "E:\\thesis-tools\\lo-profile-uno"))
    proc = subprocess.Popen([SOFFICE, "--headless", "--invisible", "--norestore", "--nologo",
                             f"-env:UserInstallation={profile}", f"--accept=pipe,name={PIPE};urp;"])
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        for _ in range(120):
            try:
                ctx = resolver.resolve(f"uno:pipe,name={PIPE};urp;StarOffice.ComponentContext")
                break
            except Exception:  # noqa: BLE001 - office still starting
                time.sleep(0.5)
        else:
            raise SystemExit("LibreOffice did not start")
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        url = uno.systemPathToFileUrl(os.path.abspath(src))
        doc = desktop.loadComponentFromURL(url, "_blank", 0, (prop("Hidden", True),))
        indexes = doc.getDocumentIndexes()
        for _ in range(2):  # second pass: page numbers settle after the indexes themselves take space
            for i in range(indexes.getCount()):
                indexes.getByIndex(i).update()
            doc.refresh()
        if toc_out:
            dump = []
            for i in range(indexes.getCount()):
                idx = indexes.getByIndex(i)
                dump.append({"title": idx.Title, "lines": idx.getAnchor().getString().split("\n")})
            with open(toc_out, "w", encoding="utf-8") as f:
                json.dump(dump, f, ensure_ascii=False, indent=1)
        doc.storeToURL(uno.systemPathToFileUrl(os.path.abspath(out)), (prop("FilterName", "writer_pdf_Export"),))
        doc.close(True)
    finally:
        try:
            desktop.terminate()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1)
        proc.kill()


if __name__ == "__main__":
    main(*sys.argv[1:])
