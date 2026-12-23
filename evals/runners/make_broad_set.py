"""Broad set (2026-12-22): one question per fact, spread over every served document, on facts no earlier set asked about.

Earlier sets have many wordings of few facts (215 core questions come from 43 seeds) and reach 10 % of the served chunks. A set made
of independent questions is what a statement like "at most 1 % of answers are wrong" needs.

  sample  pick unused passages per stratum (STRATA) and unused curriculum rows of every programme; writes sample.jsonl
  build   check the writer's drafts (drafts.txt) by code, add curriculum questions made from the rows themselves, write
          broad-20261222/cases.jsonl (run in development) and sealed-20261222/cases.jsonl (run once, before a release)

What `build` refuses: a required fact that is not in the source passage word for word; a question already asked by another set;
an "absent" case whose subject does appear in the corpus; a false-premise case whose false figure is in its passage.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from local_root import HERE, local_root  # noqa: E402

_spec = importlib.util.spec_from_file_location("make_holdout7", Path(__file__).with_name("make_holdout7.py"))
h7 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h7)
h7.INDEX = local_root() / "data/rag_v2_index/embedded-ctx-20261130"

DATA = HERE / "evals/datasets/rag-v2"
WORK, SEALED = DATA / "broad-20261222", DATA / "sealed-20261222"
SEED = 20261222
# name -> (part of the document title, passages for answerable questions, for false-premise questions); a fifth more are drawn
# so the writer can skip a passage that holds no fact worth asking.
STRATA = {
    "quyche1486": ("Quyết định 1486", 40, 10), "ngoaingu94": ("phân loại", 22, 6), "attt2114": ("2114/", 6, 0),
    "sotay": ("Sổ tay sinh viên", 48, 10), "hocphi": ("hoc_phi", 24, 7), "stem": ("Học bổng STEM", 4, 0),
    "thongbao": ("NOTICES", 12, 0), "phongmay": ("Nội quy Phòng thực hành", 3, 0), "lichk68": ("CNTT K68", 4, 0),
    "jaxtina": ("JAXTINA", 2, 0), "hoinghi": ("FIT_CMA2026 — Chương trình", 2, 0),
}
NOTICES = ("CƠ HỘI MIỄN HỌC", "chuẩn đầu vào tiếng Anh A2", "điểm rèn luyện sinh viên", "nhập học và sinh hoạt đầu khóa",
           "dịch vụ Thư viện", "Office 365", "thi đánh giá trình độ tiếng Anh", "THÔNG BÁO SỐ 2")
CURRICULUM_PER_DOCUMENT = 2


def stratum_of(unit) -> str | None:
    for name, (needle, *_rest) in STRATA.items():
        if name == "hocphi" and unit.doc_family == "hoc_phi" or name == "thongbao" and any(t in unit.doc_title for t in NOTICES):
            return name
        if needle in unit.doc_title and name not in {"hocphi", "thongbao"} and unit.kind != "curriculum_row":
            return name
    return None


RULE = re.compile(r"\d|\b(?:phải|được|không|tối đa|tối thiểu|nộp|gồm|liên hệ|thời hạn|hạn|điều kiện|mức)\b", re.I)


def usable(unit) -> bool:
    """A passage that says something a student could ask about: not a heading, a table of contents or half a sentence."""
    body = " ".join(h7.source_text(unit).split())
    return (90 <= len(body) <= 900 and len(re.findall(r"\w+", body)) >= 15 and not h7.label_only_page(unit)
            and not body.endswith(":") and "....." not in body and RULE.search(body) is not None)


def already_asked(units) -> set[str]:
    """Units an earlier set asked about: named as gold, or holding a gold quote, evidence or fact long enough to identify a place.

    make_holdout7.used_units also counts facts of six characters ("3 tín chỉ"), which marks passages nobody asked about as used.
    """
    ids, needles = set(), set()
    for path in DATA.rglob("*.jsonl"):
        if path.parent in {WORK, SEALED}:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line) if line.strip().startswith("{") else {}
            gold = [g for g in row.get("gold") or [] if isinstance(g, dict)]
            ids.update(g.get("unit_id") for g in gold)
            texts = [g.get("quote") for g in gold] + [*(row.get("evidence") or []), *(row.get("required_facts") or [])]
            needles.update(h7.squash(h7.fold(t)) for t in texts if isinstance(t, str) and len(t) >= 20)
    folded = {u.unit_id: h7.squash(h7.fold(h7.source_text(u))) for u in units}
    return {u.unit_id for u in units if u.unit_id in ids or any(n in folded[u.unit_id] for n in needles)}


def sample(_args) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    target = WORK / "sample.jsonl"
    if target.exists():
        raise SystemExit("OUTPUT_EXISTS: broad-20261222/sample.jsonl")
    units, rng = h7.load_units(), random.Random(SEED)
    used = already_asked(units)
    old = {chunk for unit in units if unit.unit_id in used for chunk in unit.chunk_ids}
    pools = defaultdict(list)
    for unit in units:
        name = stratum_of(unit)
        if name and usable(unit):
            pools[name].append(unit)
    rows = []
    for name, (_needle, answerable, premise) in STRATA.items():
        rng.shuffle(pools[name])
        # Passages nobody asked about first, then others in random order: a known passage still gets a new question, and
        # `asked_before` lets the two groups be compared (better results on known passages would mean overfitting).
        ordered = sorted(pools[name], key=lambda u: (u.unit_id in used, bool(set(u.chunk_ids) & old) and u.unit_id not in used))
        seen_chunks: set[str] = set()
        picked = []
        for unit in ordered:
            if unit.chunk_ids[0] in seen_chunks and len(ordered) > 3 * (answerable + premise):
                continue
            seen_chunks.add(unit.chunk_ids[0])
            picked.append(unit)
        wanted = round(1.2 * (answerable + premise))
        for unit in picked[:wanted]:
            rows.append({"n": len(rows) + 1, "stratum": name, "unit_id": unit.unit_id, "title": unit.doc_title, "path": unit.path,
                         "page": unit.page, "asked_before": unit.unit_id in used, "text": h7.source_text(unit)})
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    print({name: (len(pools[name]), sum(r["stratum"] == name for r in rows)) for name in STRATA}, "total", len(rows))


COURSE = re.compile(r"\s*(\d{6})\s*[–-]\s*(\d{1,2})\s*\n(.+?)\s*", re.S)
CUT_SHORT = re.compile(r"(?:\b(?:và|của|trong|cho|các|theo|với|về|từ|bằng|một|kỹ|công|xây)|[-–,&(/])$", re.I)
MEASURE = re.compile(r"\d+(?:[.,]\d+)*\s*(?:%|h\d*|đ\b|tháng|năm|tuần|tầng|tín chỉ|giờ|điểm|phút)", re.I)
STYLES = {"f": "formal", "c": "casual", "k": "keyword", "d": "no_diacritics"}
QUESTIONS = {
    "credits": (("c", "Môn {name} của {prog} mấy tín chỉ ạ?"), ("c", "Em học {prog}, môn {name} bao nhiêu tín vậy ạ?"),
                ("k", "{name} {prog} mấy tín chỉ"), ("f", "Học phần {name} trong chương trình {prog} có bao nhiêu tín chỉ?"),
                ("c", "Cho em hỏi {prog} thì {name} là môn mấy tín chỉ ạ?"), ("d", "môn {name} {prog} bao nhiêu tín chỉ vậy ạ")),
    "code": (("c", "Mã học phần của môn {name} {prog} là gì ạ?"), ("c", "Em cần mã môn {name} để đăng ký, em học {prog} ạ."),
             ("k", "mã học phần {name} {prog}"), ("f", "Trong chương trình {prog}, học phần {name} có mã học phần là gì?")),
    "both": (("f", "Môn {name} trong chương trình {prog} có mã học phần và số tín chỉ là bao nhiêu?"),
             ("c", "Cho mình xin mã với số tín của môn {name}, {prog} nhé."), ("d", "mã và số tín chỉ môn {name} {prog}")),
    "name": (("c", "Mã {code} trong chương trình {prog} là môn gì ạ?"), ("k", "{code} {prog} là học phần nào")),
    "semester": (("c", "Môn {name} của {prog} học vào học kỳ mấy ạ?"),
                 ("f", "Theo kế hoạch giảng dạy {prog}, môn {name} được xếp vào học kỳ nào?")),
}
KINDS = ["credits"] * 9 + ["code"] * 5 + ["both"] * 3 + ["name"] * 2 + ["semester"]


def plain(text: str) -> str:
    """Lower case, single spaces, without the control characters PDF text has inside words ("ng\\x02hèo")."""
    return h7.squash(re.sub(r"[\x00-\x08\x0e-\x1f\xad]", "", text))


def holds(fact: str, text: str) -> bool:
    """The fact is in the text word for word; spaces inside words (PDF text such as "rè n luyệ n") do not count."""
    return plain(fact).replace(" ", "") in plain(text).replace(" ", "")


def occurs(phrase: str, text: str) -> bool:
    """The phrase is in the text as whole words, diacritics included: without them "đóng cổng" is also "hoạt động công ích"."""
    return re.search(rf"(?<!\w){re.escape(plain(phrase))}(?!\w)", text) is not None


def words_of(question: str) -> frozenset[str]:
    return frozenset(re.findall(r"\w+", h7.fold(question).casefold()))


def earlier_questions() -> list[frozenset[str]]:
    rows = (line for path in DATA.rglob("*.jsonl") if path.parent.name not in {WORK.name, SEALED.name}
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip().startswith("{"))
    return [words_of(q) for q in {json.loads(line).get("question") for line in rows} if q]


def repeats(question: str, earlier: list[frozenset[str]]) -> bool:
    words = words_of(question)
    return any(len(words & other) >= .85 * len(words | other) for other in earlier)


def gold_of(unit, facts) -> list[dict]:
    return [{"chunk_id": unit.chunk_ids[0], "unit_id": unit.unit_id, "document_id": unit.document_id, "quote": f} for f in facts]


def draft_cases(lines: list[str], units, passages: dict[int, dict], corpus: dict[str, str]) -> tuple[list[dict], list[tuple]]:
    """Cases from the written drafts, and the drafts that failed a check with the reason. `corpus`: `plain` text per document title."""
    by_id, cases, refused = {u.unit_id: u for u in units}, [], []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        kind, where, style, question, *rest = line.split("|")
        case = {"kind": {"A": "answer", "X": "answer", "P": "premise", "S": "scope", "N": "absent"}[kind], "style": STYLES[style],
                "question": h7.fold(question).lower() if style == "d" else question, "required_facts": [], "forbidden_claims": [], "gold": []}
        if kind in "APX":
            facts = rest[0].split(";")
            if kind == "X":
                unit = next((u for u in units if where in u.doc_title and all(holds(f, h7.source_text(u)) for f in facts)), None)
            else:
                unit = by_id[passages[int(where)]["unit_id"]]
                case["asked_before"] = passages[int(where)]["asked_before"]
            text = unit and h7.source_text(unit)
            missing = [f for f in facts if not text or not holds(f, text)]
            false_values = MEASURE.findall(rest[1]) if kind == "P" else []
            if missing:
                refused.append(("FACT_NOT_IN_SOURCE", question, missing))
                continue
            if false_values and any(re.search(rf"(?<!\d){re.escape(v)}(?!\w)", plain(text)) for v in map(plain, false_values)):
                refused.append(("FALSE_VALUE_IS_IN_SOURCE", question, false_values))
                continue
            case |= {"expected": "answer", "required_facts": facts, "gold": gold_of(unit, facts), "family": unit.doc_family,
                     "stratum": stratum_of(unit) or unit.doc_family, "forbidden_claims": rest[1:2] if kind == "P" else []}
        elif kind == "S":
            asked, claim, scope = rest
            titles = [t for t in corpus if where in t]
            text = " ".join(corpus[t] for t in titles)
            present = [a for a in asked.split(";") if occurs(a, text)]
            if not titles or present or not holds(scope, text):
                refused.append(("SCOPE_NOT_OUTSIDE_THE_DOCUMENT", question, present or [scope]))
                continue
            case |= {"expected": "limit", "forbidden_claims": [claim], "stratum": "scope", "scope_quote": scope, "document": titles[0]}
        else:
            present = [n for n in rest[0].split(";") if any(occurs(n, text) for text in corpus.values())]
            if present:
                refused.append(("SUBJECT_IS_IN_THE_CORPUS", question, present))
                continue
            case |= {"expected": "abstain", "stratum": "absent"}
        cases.append(case)
    return cases, refused


def course_rows(units, programmes: dict[str, tuple[str, str, str]]) -> list[dict]:
    """Curriculum rows that hold exactly one course with a complete name that agrees with the other programmes' rows for that code."""
    rows, names = [], defaultdict(Counter)
    for unit in units:
        found = COURSE.fullmatch(h7.source_text(unit)) if unit.kind == "curriculum_row" and unit.doc_title in programmes else None
        if not found:
            continue
        name = " ".join(found[3].split())
        if (re.search(r"\d{5}|[…→|()]|\.\.|tự chọn|\d\s*TC\b", name, re.I) or not 2 <= len(name.split()) <= 14 or CUT_SHORT.search(name)
                or not re.search(r"[à-ỹđ]", name)):
            continue
        key, cohort, phrase = programmes[unit.doc_title]
        semester = re.search(r"Học kỳ (\d{1,2})\b", unit.path or "")
        names[found[1]][name.casefold()] += 1
        rows.append({"unit": unit, "code": found[1], "credits": int(found[2]), "name": name, "key": key, "cohort": cohort,
                     "prog": phrase, "semester": semester and semester[0]})
    return [r for r in rows if names[r["code"]].most_common(1)[0][0] == r["name"].casefold()]


def curriculum_cases(rows: list[dict], rng, count: int, premises: int, first: set[str], earlier) -> list[dict]:
    """`count` questions made from the rows, at least one per programme, plus `premises` with a wrong number of credits.

    A course that the same programme lists differently for another cohort is a harder question (`other_cohort`): the answer for the
    other cohort becomes a forbidden fact. A course listed differently for the same cohort has no single answer and is skipped.
    """
    listed = defaultdict(set)
    for r in rows:
        listed[(r["key"], r["name"].casefold())].add((r["cohort"], r["code"], r["credits"]))
    usable_rows = []
    for r in rows:
        others = {o for o in listed[(r["key"], r["name"].casefold())] if o[1:] != (r["code"], r["credits"])}
        if not any(o[0] == r["cohort"] or not o[0] or not r["cohort"] for o in others):
            usable_rows.append(r | {"others": others})
    rng.shuffle(usable_rows)
    by_title = defaultdict(list)
    for r in usable_rows:
        by_title[r["unit"].doc_title].append(r)
    for title, group in by_title.items():
        if rng.random() < .8:
            group.sort(key=lambda r: not r["others"])
    order = [group[0] for group in by_title.values()] + [by_title[t][1] for t in by_title if t in first and len(by_title[t]) > 1]
    order += [r for r in usable_rows if all(r is not o for o in order)]
    cases, used_names, turn = [], Counter(), Counter()
    for r in order:
        if len(cases) == count + premises:
            break
        kind = "credits" if len(cases) >= count else rng.choice(KINDS)
        if kind == "semester" and not r["semester"]:
            kind = "credits"
        if used_names[r["name"].casefold()] >= 2:
            continue
        fact = f"{r['credits']} tín chỉ"
        case = {"kind": "answer", "expected": "answer", "family": "ctdt", "stratum": "curriculum", "forbidden_claims": [],
                "other_cohort": bool(r["others"]), "gold": gold_of(r["unit"], [" ".join(h7.source_text(r["unit"]).split())])}
        if len(cases) >= count:
            wrong = r["credits"] + rng.choice((1, 2))
            style, question = "casual", f"Môn {r['name']} của {r['prog']} là {wrong} tín chỉ đúng không ạ?"
            case |= {"kind": "premise", "required_facts": [fact], "forbidden_claims": [f"Môn {r['name']} là {wrong} tín chỉ"]}
        else:
            forms = QUESTIONS[kind]
            mark, template = forms[turn[kind] % len(forms)]
            turn[kind] += 1
            style, question = STYLES[mark], template.format(**{k: r[k] for k in ("name", "prog", "code")})
            question = question if mark in "kd" else question[0].upper() + question[1:]
            question = h7.fold(question).lower() if mark == "d" else question
            facts = {"credits": [fact], "code": [r["code"]], "both": [r["code"], fact], "name": [r["name"]], "semester": [r["semester"]]}[kind]
            wrong_facts = sorted({f"{o[2]} tín chỉ" for o in r["others"] if o[2] != r["credits"]} if kind in {"credits", "both"} else set()
                                 ) + sorted({o[1] for o in r["others"] if o[1] != r["code"]} if kind in {"code", "both"} else set())
            case |= {"required_facts": facts, "forbidden_facts": wrong_facts, "ask": kind}
        if repeats(question, earlier):
            continue
        used_names[r["name"].casefold()] += 1
        cases.append(case | {"question": question, "style": style})
    return cases


def split(cases: list[dict], rng) -> tuple[list[dict], list[dict]]:
    """Every fourth case of each kind and stratum goes to the sealed set, so both sets ask the same mix."""
    cases = list(cases)
    rng.shuffle(cases)
    cases.sort(key=lambda c: (c["kind"], c["stratum"]))
    opened, sealed = [c for i, c in enumerate(cases) if i % 4 != 3], [c for i, c in enumerate(cases) if i % 4 == 3]
    for part in (opened, sealed):
        rng.shuffle(part)
    return opened, sealed


def build(_args) -> None:
    if (WORK / "cases.jsonl").exists() or (SEALED / "cases.jsonl").exists():
        raise SystemExit("OUTPUT_EXISTS: cases.jsonl")
    units, rng, earlier = h7.load_units(), random.Random(SEED), earlier_questions()
    corpus = defaultdict(str)
    for unit in units:
        corpus[unit.doc_title] += " " + plain(f"{unit.path} {h7.source_text(unit)}")
    for line in (local_root() / "evals/corpus/served-chunks.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        corpus[row["doc_title"]] += " " + plain(row["text"])
    passages = {r["n"]: r for r in map(json.loads, (WORK / "sample.jsonl").read_text(encoding="utf-8").splitlines())}
    written, refused = draft_cases((WORK / "drafts.txt").read_text(encoding="utf-8").splitlines(), units, passages, corpus)
    refused += [("ALREADY_ASKED", c["question"], []) for c in written if repeats(c["question"], earlier)]
    if refused:
        print(json.dumps(refused, ensure_ascii=False, indent=1))
        raise SystemExit(f"REFUSED_DRAFTS: {len(refused)}")
    programmes = {}
    for line in (WORK / "programmes.tsv").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            title, *rest = line.split("\t")
            programmes[title] = tuple(rest)
    counts = Counter(c["kind"] for c in written)
    old = already_asked(units)
    never = {t for t in programmes} - {u.doc_title for u in units if u.unit_id in old}
    rows = course_rows(units, programmes)
    made = curriculum_cases(rows, rng, 300 - counts["answer"], 100 - counts["premise"] - counts["scope"] - counts["absent"], never, earlier)
    opened, sealed = split(written + made, rng)
    number = 0
    for folder, name, part in ((WORK, "broad", opened), (SEALED, "sealed", sealed)):
        folder.mkdir(parents=True, exist_ok=True)
        for case in part:
            number += 1
            case |= {"case_id": f"BR-{number:03d}", "split": name}
        payload = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in part)
        (folder / "cases.jsonl").write_text(payload, encoding="utf-8", newline="\n")
        manifest = {"cases": len(part), "by_kind": Counter(c["kind"] for c in part), "by_stratum": Counter(c["stratum"] for c in part),
                    "by_style": Counter(c["style"] for c in part), "documents": len({g["document_id"] for c in part for g in c["gold"]}),
                    "other_cohort": sum(bool(c.get("other_cohort")) for c in part), "index": h7.INDEX.name,
                    "sha256": hashlib.sha256(payload.encode()).hexdigest(),
                    "provenance": "Questions written by Claude, curriculum questions made by code; every required fact is in its passage word for "
                                  "word, every absent subject and out-of-scope year or cohort was searched for in the served text."}
        (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(name, json.dumps(manifest, ensure_ascii=False))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("sample", "build"))
    args = parser.parse_args()
    {"sample": sample, "build": build}[args.command](args)


if __name__ == "__main__":
    main()
