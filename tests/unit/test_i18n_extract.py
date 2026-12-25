"""scripts/i18n/extract.py finds every Vietnamese string of a component, also one with the letter n or an escaped quote."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/i18n/extract.py"


def test_strings_are_found_whole(tmp_path):
    page = tmp_path / "Screen.tsx"
    page.write_text('const a = "Quy chế chuyển ngành";\nconst b = "Bấm \\"Gửi\\" để nộp";\nconst c = "https://x.vn/đ";\n<label id="ly-do">Lý do khóa</label>\n',
                    encoding="utf-8")
    out = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), str(page)], capture_output=True, check=True, timeout=60).stdout
    assert {text for _, text in json.loads(out)["literals"]} == {"Quy chế chuyển ngành", 'Bấm \\"Gửi\\" để nộp', "https://x.vn/đ", "Lý do khóa"}
