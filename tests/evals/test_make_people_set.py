"""The set written the way people ask: the checks that refuse a draft, and the shape of the stored 300 questions."""
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "evals/runners")]
SPEC = importlib.util.spec_from_file_location("make_people_set", ROOT / "evals/runners/make_people_set.py")
people = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(people)

CHUNKS = [{"chunk_id": "c0", "document_id": "d0", "doc_title": "Sổ tay sinh viên", "doc_family": "so_tay",
           "text": "Ký túc xá 1.000 giường, 5 tầng, áp dụng cho khóa K71."}]
CORPUS = people.plain("Sổ tay sinh viên " + CHUNKS[0]["text"])
CASES = [json.loads(line) for line in (people.FOLDER / "cases.jsonl").read_text(encoding="utf-8").splitlines()]


def draft(**changes):
    return {"exp": "answer", "q": "ktx nhiêu giường v ạ", "topic": "sotay", "refs": [0], "facts": ["1.000 giường"], **changes}


@pytest.mark.parametrize("changes,reason", [
    ({}, None),
    ({"facts": ["1.200 giường"]}, "not in the passage"),
    ({"facts": []}, "no fact"),
    ({"forbid": ["nhà 9 tầng"]}, None),
    ({"forbid": ["nhà 5 tầng"]}, "false figure"),
    ({"exp": "limit", "scope": "khóa K71", "asked": ["K72"]}, None),
    ({"exp": "limit", "scope": "khóa K71", "asked": ["K71"]}, "covers it"),
    ({"exp": "abstain", "refs": [], "absent": ["bể bơi"]}, None),
    ({"exp": "abstain", "refs": [], "absent": ["ký túc xá"]}, "mentions it"),
])
def test_only_what_the_source_confirms_is_kept(changes, reason):
    wrong = people.faults(draft(**changes), CHUNKS, CORPUS)
    assert (wrong == []) if reason is None else any(reason in line for line in wrong)


def test_a_question_asked_before_in_other_filler_words_is_seen():
    assert people.alike(people.subject("cho em hỏi ký túc xá có bao nhiêu giường ạ"), [people.subject("Ký túc xá trường mình mấy giường nhỉ")])
    assert not people.alike(people.subject("ký túc xá đóng cửa lúc mấy giờ"), [people.subject("Ký túc xá trường mình mấy giường nhỉ")])


def test_the_stored_set_is_300_different_questions_in_many_manners():
    assert len(CASES) == len({c["case_id"] for c in CASES}) == len({c["question"] for c in CASES}) == 300
    styles, topics = Counter(c["style"] for c in CASES), Counter(c["topic"] for c in CASES)
    assert set(styles) == {"casual", "story", "no_diacritics", "short", "follow_up"} and min(styles.values()) >= 20
    assert len(topics) == 7 and min(topics.values()) >= 30
    openings = Counter(" ".join(c["question"].lower().split()[:3]) for c in CASES)
    assert openings.most_common(1)[0][1] <= 9, openings.most_common(3)  # no common template


def test_every_expected_answer_names_its_passage_and_every_stop_names_none():
    for case in CASES:
        if case["expected"] == "answer":
            assert case["required_facts"] and {g["quote"] for g in case["gold"]} == set(case["required_facts"]), case["case_id"]
        else:
            assert case["expected"] in {"limit", "abstain", "clarify"} and not case["gold"] and not case["required_facts"], case["case_id"]
        assert bool(case.get("history")) == (case["style"] == "follow_up"), case["case_id"]
