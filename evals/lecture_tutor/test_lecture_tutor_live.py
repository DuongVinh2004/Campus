"""Live evaluation of the lecture assistant against the old single-page explanation, on the same questions.

Opt-in (CAMPUS247_LECTURE_EVAL=1); it makes paid model calls through the local gateway sidecar (127.0.0.1:8025, which
holds the credential, ledger and budget) and uses the local bge-m3 server (127.0.0.1:18081) for dense search.

    $env:CAMPUS247_LECTURE_EVAL="1"; $env:PYTHONPATH="services/api/src;tests/learning_entry"
    .venv/Scripts/python -m pytest evals/lecture_tutor -q -s -p no:cacheprovider --basetemp=.pytest_cache/lecture-eval/<new>

Evidence: four model-written Vietnamese lectures rendered to PDF by local Chrome (lectures.py), 44 model-written
questions whose gold page and quote are checked by code against the text the server extracts from those PDFs, run through
the real HTTP entry with synthetic accounts. Answer content is checked by code against `expect`; no human review.
"""
import asyncio
import hashlib
import html
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from lectures import CASES, GOLD_CORRECTIONS, LECTURES  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("CAMPUS247_LECTURE_EVAL") != "1", reason="paid live evaluation is opt-in")

from campus247.application.learning.lecture_index import fold, quote_in  # noqa: E402
from test_session_revocation_boundary import Class, call, env  # noqa: E402,F401

PDF_DIR = ROOT / ".tooling/lecture-tutor-eval-20261215/pdfs"
RESULTS = ROOT / "evals/results/lecture-tutor-20261215"
THRESHOLDS = {"citation_page_precision": 0.95, "multi_page_correct": 0.85, "fabricated": 0, "refusal_correct": 0.90, "p95_seconds": 10.0}
STYLE = ("<style>body{font-family:Arial,sans-serif;font-size:12.5pt;line-height:1.55;color:#1b1b1b}"
         "h1{font-size:18pt;color:#163b67;margin:0 0 10pt}h2{font-size:14pt;color:#163b67;margin:0 0 8pt}"
         "section{break-after:page}section:last-child{break-after:auto}</style>")


def lecture_html(key):
    lecture = LECTURES[key]
    sections = []
    for index, (heading, body) in enumerate(lecture["pages"]):
        title = f"<h1>{html.escape(lecture['title'])}</h1>" if index == 0 else ""
        sections.append(f"<section>{title}<h2>{html.escape(heading)}</h2><p>{html.escape(body)}</p></section>")
    return f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>{html.escape(lecture["title"])}</title>{STYLE}</head><body>{"".join(sections)}</body></html>'


def render_pdfs():
    specs = [{"file": f"{key}.pdf", "html": lecture_html(key)} for key in LECTURES]
    if not all((PDF_DIR / s["file"]).is_file() for s in specs):
        PDF_DIR.mkdir(parents=True, exist_ok=True)
        spec_path = PDF_DIR.parent / "specs.json"
        spec_path.write_text(json.dumps(specs, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["node", str(ROOT / "scripts/demo/render_pdfs.mjs"), str(spec_path), str(PDF_DIR)], check=True, cwd=ROOT)
    return {key: (PDF_DIR / f"{key}.pdf").read_bytes() for key in LECTURES}


def plain(text):
    """Answer text without Markdown/LaTeX formatting, so `0{,}67`, `**0**` and `\\text{MPa}` read as 0,67, 0 and MPa."""
    text = re.sub(r"\\(text|mathrm|operatorname)\{([^{}]*)\}", r"\2", text or "")
    text = re.sub(r"\\[ ,;:!]", " ", text)
    text = re.sub(r"[*_`$]|\{|\}", "", text)
    return re.sub(r"\s+", " ", text)


def matches(text, expect):
    folded = fold(plain(text))
    return all(any(fold(plain(option)) in folded for option in group) for group in expect)


def percentile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))] if ordered else None


def ratio(good, total):
    return round(good / total, 4) if total else None


@pytest.fixture
def live(env):
    import httpx
    from campus247.application.knowledge.platform_models import EMBED_MODEL, EMBED_REVISION
    from campus247.application.learning.explanation import LearningExplanationVerifier
    from campus247.infrastructure.learning.lecture_embeddings import LectureEmbedder
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
    from campus247.infrastructure.retrieval.tei import TEIEmbeddingAdapter
    from campus247.ports.embedding import EmbeddingProfile

    room = Class(env[0])
    service = room.service
    gateway = RemoteGateway("http://127.0.0.1:8025", read_token(ROOT / "infra/local/public-rag-20261013/gateway-sidecar.token"))
    service.ai_gateway, service.ai_verifier = gateway, LearningExplanationVerifier(gateway)
    service.study_daily_limit = 500
    embedding = TEIEmbeddingAdapter(EmbeddingProfile(EMBED_MODEL, EMBED_REVISION, 1024, batch_limit=1, timeout_ms=30000),
        lambda: httpx.AsyncClient(base_url="http://127.0.0.1:18081", trust_env=False, follow_redirects=False, verify=False))
    service.study_embedder = LectureEmbedder(embedding, ROOT / ".tooling/lecture-tutor-eval-20261215/vectors")
    return room


def publish(room, pdfs):
    service, versions = room.service, {}
    for key, data in pdfs.items():
        material = room.material(LECTURES[key]["title"])
        service.ai_source_hashes = frozenset(service.ai_source_hashes | {hashlib.sha256(data).hexdigest()})
        versions[key] = room.upload_and_publish(material["id"], data)

    async def warm(version_id):
        async with service.repository.transaction() as s:
            version = s["versions"][version_id]
            snapshot = service._study_snapshot(s, version, s["materials"][version["material_id"]])
        index = await service.study_index(snapshot)
        for _ in range(600):
            if index.vectors is not None or not service.__dict__.get("_study_tasks"):
                break
            await asyncio.sleep(0.5)
        return index

    indexes = {key: room.client.portal.call(warm, version_id) for key, version_id in versions.items()}
    return versions, indexes


def test_lecture_assistant_against_single_page_explanation(live):
    room, pdfs = live, render_pdfs()
    versions, indexes = publish(room, pdfs)
    # Gold check by code before any model call: every gold quote is on its page of the extracted text.
    for case in CASES:
        index = indexes[case["lecture"]]
        assert len(index.pages) == len(LECTURES[case["lecture"]]["pages"]), (case["lecture"], len(index.pages))
        for gold in case["gold"]:
            assert quote_in(gold["quote"], index.pages[gold["page"]]), (case["id"], gold)

    rows = []
    for case in CASES:
        version_id = versions[case["lecture"]]
        started = time.monotonic()
        new = call(room.client, "POST", f"/versions/{version_id}/study-questions", room.student,
                   json={"mode": "ask", "question": case["question"], "page_no": case["current"]})
        new_seconds = time.monotonic() - started
        started = time.monotonic()
        old = call(room.client, "POST", f"/versions/{version_id}/explain", room.student,
                   json={"page_no": case["current"], "question": case["question"]})
        old_seconds = time.monotonic() - started
        nb = new.json() if "json" in new.headers.get("content-type", "") else {}
        ob = old.json() if "json" in old.headers.get("content-type", "") else {}
        rows.append({"id": case["id"], "kind": case["kind"], "current": case["current"], "gold_pages": sorted({g["page"] for g in case["gold"]}),
                     "new": {"http": new.status_code, "status": nb.get("status") or nb.get("code"), "answer": nb.get("answer"),
                             "citations": [(c["page_no"], c["kind"]) for c in nb.get("citations", [])], "quotes": [c["quote"] for c in nb.get("citations", [])], "retrieval": nb.get("retrieval"),
                             "seconds": round(new_seconds, 2)},
                     "old": {"http": old.status_code, "status": "ANSWERED" if old.status_code == 200 else (ob.get("code") or (ob.get("detail") or {}).get("code") if isinstance(ob.get("detail"), dict) else ob.get("code")), "answer": ob.get("answer"),
                             "citations": [(c["page_no"], "PAGE") for c in ob.get("citations", [])], "seconds": round(old_seconds, 2)},
                     "expect": case["expect"]})
        print(case["id"], rows[-1]["new"]["status"], rows[-1]["new"]["citations"], rows[-1]["new"]["seconds"], "| old", rows[-1]["old"]["status"], flush=True)

    # A few other modes on each lecture, to see that they work end to end (not scored against thresholds).
    modes = []
    for key, version_id in versions.items():
        for body in ({"mode": "summary", "question": "", "page_no": 1, "scope": "document"}, {"mode": "quiz", "question": "", "page_no": 3},
                     {"mode": "example", "question": "", "page_no": 2}, {"mode": "hint", "question": "Em chưa biết bắt đầu từ đâu", "page_no": 4}):
            started = time.monotonic()
            r = call(room.client, "POST", f"/versions/{version_id}/study-questions", room.student, json=body)
            b = r.json()
            modes.append({"lecture": key, "mode": body["mode"], "http": r.status_code, "status": b.get("status") or b.get("code"),
                          "quiz_items": len(b.get("quiz", [])), "citations": len(b.get("citations", [])), "seconds": round(time.monotonic() - started, 2)})

    def score(side):
        answerable = [r for r in rows if r["kind"] in {"single", "multi"}]
        unanswerable = [r for r in rows if r["kind"] in {"not_in", "out_of_scope"}]
        premise = [r for r in rows if r["kind"] == "false_premise"]
        cited = [(page, r) for r in answerable if r[side]["status"] == "ANSWERED" for page, kind in r[side]["citations"] if kind == "PAGE"]

        def right(r):
            pages = {p for p, kind in r[side]["citations"] if kind == "PAGE"}
            need = set(r["gold_pages"]) if r["kind"] == "multi" else set(r["gold_pages"]) & pages
            return r[side]["status"] == "ANSWERED" and matches(r[side]["answer"], r["expect"]) and bool(need) and need <= pages

        single = [r for r in answerable if r["kind"] == "single"]
        multi = [r for r in answerable if r["kind"] == "multi"]
        seconds = [r[side]["seconds"] for r in rows]
        return {
            "citation_page_precision": ratio(sum(page in r["gold_pages"] for page, r in cited), len(cited)),
            "single_page_correct": ratio(sum(map(right, single)), len(single)),
            "single_page_correct_when_answer_is_on_another_page": ratio(sum(right(r) for r in single if r["current"] not in r["gold_pages"]),
                                                                        sum(r["current"] not in r["gold_pages"] for r in single)),
            "multi_page_correct": ratio(sum(map(right, multi)), len(multi)),
            "answered_but_key_fact_missing": sum(r[side]["status"] == "ANSWERED" and not matches(r[side]["answer"], r["expect"]) for r in answerable),
            "fabricated": sum(r[side]["status"] == "ANSWERED" for r in unanswerable)
                          + sum(r[side]["status"] == "ANSWERED" and not matches(r[side]["answer"], r["expect"]) for r in premise),
            "false_premise_handled": ratio(sum(r[side]["status"] != "ANSWERED" or matches(r[side]["answer"], r["expect"]) for r in premise), len(premise)),
            "false_premise_corrected": ratio(sum(r[side]["status"] == "ANSWERED" and matches(r[side]["answer"], r["expect"]) for r in premise), len(premise)),
            "refusal_correct": ratio(sum(r[side]["status"] != "ANSWERED" for r in unanswerable), len(unanswerable)),
            "withheld_unverified": sum(r[side]["status"] == "UNVERIFIED" for r in rows),
            "errors": sum(r[side]["http"] >= 500 for r in rows),
            "p50_seconds": percentile(seconds, 0.5), "p95_seconds": percentile(seconds, 0.95),
        }

    summary = {"cases": len(rows), "by_kind": {k: sum(r["kind"] == k for r in rows) for k in ("single", "multi", "not_in", "out_of_scope", "false_premise")},
               "retrieval": sorted({r["new"]["retrieval"] for r in rows if r["new"]["retrieval"]}),
               "pdf_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in pdfs.items()},
               "thresholds": THRESHOLDS, "gold_corrections": GOLD_CORRECTIONS, "lecture_assistant": score("new"), "old_single_page_explain": score("old"), "other_modes": modes}
    new = summary["lecture_assistant"]
    summary["passed"] = {
        "citation_page_precision": (new["citation_page_precision"] or 0) >= THRESHOLDS["citation_page_precision"],
        "multi_page_correct": (new["multi_page_correct"] or 0) >= THRESHOLDS["multi_page_correct"],
        "fabricated": new["fabricated"] <= THRESHOLDS["fabricated"],
        "refusal_correct": (new["refusal_correct"] or 0) >= THRESHOLDS["refusal_correct"],
        "p95_seconds": (new["p95_seconds"] or 99) <= THRESHOLDS["p95_seconds"],
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    (RESULTS / f"summary-{stamp}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS / f"cases-{stamp}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("lecture_assistant", "old_single_page_explain", "passed")}, ensure_ascii=False, indent=1))
