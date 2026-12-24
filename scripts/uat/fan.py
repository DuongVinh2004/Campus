"""Starts the parts of one run beside each other: python scripts/uat/fan.py <parts> <script> [arguments]. Prints what each part printed last."""
import subprocess
import sys
from pathlib import Path

parts, script, rest = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
running = [subprocess.Popen([sys.executable, "-B", "-X", "utf8", script, *rest, "--part", f"{k}/{parts}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", cwd=Path(__file__).resolve().parents[2]) for k in range(1, parts + 1)]
failed = 0
for process in running:
    text = process.communicate()[0].strip().splitlines()
    failed |= process.returncode
    print("\n".join([line for line in text if line.startswith(tuple("0123456789"))][-1:] if process.returncode == 0 else text[-12:]))
sys.exit(1 if failed else 0)
