"""Groups what did not pass: python scripts/uat/triage.py <folder> [status]. One line per operation, code and reason."""
import collections
import glob
import json
import re
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import catalog  # noqa: E402

cases = {c["id"]: c for c in catalog.generated()}
wanted = sys.argv[2] if len(sys.argv) > 2 else "LOI"
rows = [json.loads(line) for f in glob.glob(sys.argv[1] + "/generated-*.jsonl") for line in open(f, encoding="utf-8")]
print(len(rows), "of", len(cases), dict(collections.Counter(r["status"] for r in rows)), "answers that broke:", sum(r["code"] >= 500 and r["status"] == "LOI" for r in rows))
groups = collections.defaultdict(list)
for row in rows:
    if row["status"] == wanted:
        do = cases[row["id"]]["do"]
        code = re.search(r'"code":"([A-Z_0-9]+)"', row["detail"])
        groups[(cases[row["id"]]["kind"], do.get("want") or do.get("how"), row["code"], code.group(1) if code else row["detail"][:60])].append((do["method"] + " " + do["path"], cases[row["id"]]["role"], cases[row["id"]]["data"]))
for key, items in sorted(groups.items(), key=lambda pair: str(pair[0])):
    print(key, len(items), collections.Counter((where, role) if key[0] == "QUYEN" else (where, data[:48]) for where, role, data in items).most_common(int(sys.argv[3]) if len(sys.argv) > 3 else 9))
