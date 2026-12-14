import json, random, re, sys, time
from collections import defaultdict
from pathlib import Path
seed = int(time.time())
rng = random.Random(seed)
units = [json.loads(l) for l in Path("data/rag_v2_index/embedded-01a1f52d-872b/units.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
def body(u):
    t = u["text"].split("⟦RAG_V2_SOURCE⟧", 1)[-1]
    return re.sub(r"⟦[^⟧]*⟧", "", t).strip()
by_doc = defaultdict(list)
for u in units:
    if len(body(u)) >= 180:
        by_doc[u["document_id"]].append(u)
docs = sorted(by_doc)
picked = rng.sample(docs, 32)
out = []
for d in picked:
    u = rng.choice(by_doc[d])
    out.append({"unit_id": u["unit_id"], "title": u["doc_title"], "kind": u["kind"], "text": body(u)[:900]})
Path(sys.argv[1]).write_text(json.dumps({"seed": seed, "docs_total": len(docs), "units": out}, ensure_ascii=False, indent=1), encoding="utf-8")
print(seed, len(docs), len(units))
