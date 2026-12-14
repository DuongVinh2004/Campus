import json, sys
from pathlib import Path
d = Path(".")
sel = []
def take(name, n=None, step=1):
    rows = [json.loads(l) for l in (d/name).read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows[::step][:n] if n else rows
sel += take("real-style-20261114.jsonl")
sel += take("multiturn-20261114.jsonl", 12, 2)
sel += take("conflict-20261114.jsonl", 10, 2)
sel += take("natural-safety-20261114.jsonl", 8, 2)
sel += take("natural-stop-cases-20261114.jsonl", 6, 5)
out = Path(sys.argv[1])
out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in sel), encoding="utf-8")
slim = [{"id": r["case_id"], "q": r["question"], "h": r.get("history", [])} for r in sel]
Path(sys.argv[2]).write_text(json.dumps(slim, ensure_ascii=False), encoding="utf-8")
print(len(sel), len(json.dumps(slim, ensure_ascii=False)))
