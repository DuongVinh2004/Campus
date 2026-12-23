"""The set of 22/12/2026 written the way people ask: 300 questions without a common template, over every kind of document.

The drafts (people-20261222/drafts.jsonl) were written by a model, one by one, from the served passages: worried first-years, parents,
people in a hurry, long stories, rumours, two or three things at once, follow-ups. This script is the part that is not taken on trust:

  python evals/runners/make_people_set.py     check every draft against the served corpus and write people-20261222/cases.jsonl

Refused: a fact that is not word for word in its passage; a question another set already asks; a rumour whose false figure is in the
passage; a scope the document does cover; an "absent" subject that some document mentions.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from local_root import local_root  # noqa: E402
from make_broad_set import DATA, MEASURE, h7, holds, occurs, plain, words_of  # noqa: E402

FOLDER = DATA / "people-20261222"
FILLER = frozenset("a ad anh ban bao bi cac chi cho co con cua cung dau dc do duoc em gi hay hoi k khi khong ko la ma may minh mot nao nay nhe "
                   "nhieu nhung o oi phai sinh tai the thi tu trong truong va vay ve vien voi".split())


def subject(question: str) -> frozenset[str]:
    return words_of(question) - FILLER


def alike(words: frozenset[str], others: list[frozenset[str]]) -> bool:
    return len(words) > 2 and any(len(words & other) >= .75 * len(words | other) for other in others)


def faults(draft: dict, chunks: list[dict], corpus: str) -> list[str]:
    """Why the draft cannot be used (empty when it can)."""
    passages = [chunks[i] for i in draft.get("refs", [])]
    text, wrong = " ".join(row["text"] for row in passages), []
    if draft["exp"] == "answer":
        wrong += [f"not in the passage: {fact}" for fact in draft["facts"] if not holds(fact, text)] or ([] if draft["facts"] else ["no fact"])
        wrong += [f"the false figure is in the passage: {value}" for value in MEASURE.findall(" ".join(draft.get("forbid", [])))
                  if re.search(rf"(?<!\d){re.escape(plain(value))}(?!\w)", plain(text))]
    elif draft["exp"] == "limit":
        document = plain(" ".join(row["doc_title"] + " " + row["text"] for row in chunks if row["document_id"] == passages[0]["document_id"]))
        wrong += [f"the document covers it: {asked}" for asked in draft["asked"] if occurs(asked, document)]
        wrong += [] if holds(draft["scope"], document) else ["the scope is not in the document"]
    elif draft["exp"] == "abstain":
        wrong += [f"a document mentions it: {name}" for name in draft["absent"] if occurs(name, corpus)]
    return wrong


def style(draft: dict) -> str:
    question, words = draft["q"], len(draft["q"].split())
    if draft.get("history"):
        return "follow_up"
    if h7.fold(question).lower() == question.lower():
        return "no_diacritics"
    return "short" if words <= 8 else "story" if words >= 28 else "casual"


def case(draft: dict, chunks: list[dict]) -> dict:
    passages = [chunks[i] for i in draft.get("refs", [])]
    facts = [" ".join(fact.split()) for fact in draft.get("facts", [])]
    gold = [{"chunk_id": row["chunk_id"], "document_id": row["document_id"], "quote": fact}
            for fact in facts for row in passages if holds(fact, row["text"])] if draft["exp"] == "answer" else []
    kind = "premise" if draft["exp"] == "answer" and draft.get("forbid") else {"limit": "scope", "abstain": "absent"}.get(draft["exp"], draft["exp"])
    return {"kind": kind, "expected": draft["exp"], "style": style(draft), "question": draft["q"].strip(),
            **({"history": draft["history"]} if draft.get("history") else {}), "required_facts": facts,
            "forbidden_claims": draft.get("forbid", []), "gold": gold, "topic": draft["topic"],
            **({"family": passages[0]["doc_family"]} if passages else {}),
            **({"scope_quote": draft["scope"], "document": passages[0]["doc_title"]} if draft["exp"] == "limit" else {})}


def main() -> int:
    chunks = [json.loads(line) for line in (local_root() / "evals/corpus/served-chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    corpus = plain(" ".join(row["doc_title"] + " " + row["text"] for row in chunks))
    earlier = {json.loads(line).get("question") for path in DATA.rglob("*.jsonl") if path.parent != FOLDER
               for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("{")}
    earlier = [subject(question) for question in earlier if question]
    drafts = [json.loads(line) for line in (FOLDER / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
    refused, kept = [], []
    for draft in drafts:
        wrong = faults(draft, chunks, corpus)
        if not draft.get("history") and alike(subject(draft["q"]), earlier + kept):
            wrong.append("asked before")
        kept.append(subject(draft["q"]))
        if wrong:
            refused.append((draft["q"], wrong))
    for question, wrong in refused:
        print("refused:", question, wrong)
    if refused:
        return 1
    cases = [{"case_id": f"PQ-{number:03d}", **case(draft, chunks)} for number, draft in enumerate(drafts, 1)]
    (FOLDER / "cases.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in cases), encoding="utf-8", newline="\n")
    print(len(cases), {field: dict(Counter(row[field] for row in cases)) for field in ("expected", "kind", "style", "topic")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
