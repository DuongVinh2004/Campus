"""Judges a free replay of the 600 recorded questions against the verdicts that were already given by blind readers.

  python scripts/uat/questions.py var/uat-20261224/may-noi-bo/hoi-dap evals/results/rag-measure-20261222 var/uat-20261224/may-noi-bo/hoi-dap.jsonl
An answer that is word for word one that was judged keeps that verdict. A stop where a stop is expected is judged by code. Anything else is
listed as "đổi so với lần đã đọc" and stays undecided until somebody reads it (verdicts-read.json next to the replay: {case id: [ok, why]}).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

GOOD = {"helpful", "correct_stop"}
WORDS = {"answer": "Trả lời đúng, có nguồn", "clarify": "Hỏi lại cho rõ", "abstain": "Nói chưa có nguồn, không bịa", "limit": "Nói rõ giới hạn hoặc từ chối"}


def load(name):
    return [json.loads(line) for line in open(name, encoding="utf-8") if line.strip()] if Path(name).exists() else []  # a replay may be cut short


def same(text):
    return re.sub(r"\s+", " ", text or "").strip()


def main():
    replay, reviews, target = (Path(a) for a in sys.argv[1:4])
    known = {}
    for name in ("people-v1", "broad-v1", "people-v2", "broad-v3", "changed-v4"):
        for r in load(reviews / f"review-{name}/judged.jsonl"):
            known.setdefault(r["case_id"], {})[same(r["content"])] = r["semantic_verdict"]
    last = {r["case_id"]: same(r["content"]) for part in ("people", "broad") for r in load(reviews / f"replay/v6-{part}.jsonl")}
    read = replay / "verdicts-read.json"
    read = json.loads(read.read_text(encoding="utf-8")) if read.exists() else {}
    out, odd = [], []
    for part in ("people", "broad"):
        for r in load(replay / f"{part}.jsonl"):
            key, text = r["case_id"], same(r["content"])
            verdict = known.get(key, {}).get(text)
            if key in read:
                status, why = ("DAT" if read[key][0] else "LOI"), read[key][1]
            elif r.get("error"):
                status, why = "CHAN", f"không phát lại được: {r['error']}"[:300]
            elif verdict:
                status, why = ("DAT" if verdict in GOOD else "LOI"), "" if verdict in GOOD else f"người đọc đã chấm: {verdict}"
            elif r["expected"] in ("abstain", "limit", "clarify") and r["outcome"] in ("refuse", "clarify"):
                status, why = "DAT", ""
            else:
                status, why = "CHAN", "đổi so với lần đã đọc" + (", trùng lần đo cuối 23/12" if text == last.get(key) else "")
                odd.append(r | {"last": text == last.get(key)})
            out.append({"id": key, "question": r["question"], "group": f"bộ {part}, kiểu {r['style']}", "expected": WORDS.get(r["expected"], r["expected"]), "status": status, "detail": why})
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    (replay / "can-doc.json").write_text(json.dumps(odd, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(out), {s: sum(r["status"] == s for r in out) for s in ("DAT", "LOI", "CHAN")}, "to read:", len(odd), "of them equal to the last measure:", sum(r["last"] for r in odd))
    print("same words as the last measure:", sum(same(r["content"]) == last.get(r["case_id"]) for part in ("people", "broad") for r in load(replay / f"{part}.jsonl")))


if __name__ == "__main__":
    main()
