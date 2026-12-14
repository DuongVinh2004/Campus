"""F5 side check: on the RAG eval questions (informational, not requests), how often the chat would show the procedure
card, with the old choice (word overlap) and the new one (playbook phrases only). Lists every question that still gets a card.

    python -B evals/runners/procedure_card_rate.py > evals/results/procedures-card-rate-20261128/report.txt
"""
import glob, json, re, sys, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))
from campus247.application.campus_ops.service import SERVICE_KINDS
from campus247.domain.procedures import load_procedures, recognise, _fold
procs = load_procedures(ROOT / "config/procedures", service_kinds=set(SERVICE_KINDS))
qs = set()
for path in glob.glob(str(ROOT / "evals/datasets/rag-v2/**/*.jsonl"), recursive=True):
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        for k in ("question", "query", "text", "prompt"):
            if isinstance(r.get(k), str):
                qs.add(r[k]); break
def old(text):
    words = set(re.findall(r"[a-z0-9]{3,}", _fold(text)))
    sc = sorted([(len(words & set(re.findall(r"[a-z0-9]{3,}", _fold(p.title + " " + p.description)))), p.id) for p in procs.values()], key=lambda t: (-t[0], t[1]))
    sc = [s for s in sc if s[0]]
    return sc[0][1] if sc and (len(sc) == 1 or sc[0][0] > sc[1][0] * 2) else None
def new(text):
    sc = recognise(procs, text)
    if sc:
        return sc[0][1].id if len(sc) == 1 or sc[0][0] > sc[1][0] else None
    return None
o = collections.Counter(old(q) for q in qs); n = collections.Counter(new(q) for q in qs)
print(len(qs), "questions; old:", dict(o), "new:", dict(n))
for q in sorted(qs):
    if new(q):
        print("NEW", new(q), "|", q[:100])
