"""The broad set is only worth its cost if a wrong expected answer cannot get in: these are the checks that refuse a draft."""
import importlib.util
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "evals/runners")]
SPEC = importlib.util.spec_from_file_location("make_broad_set", ROOT / "evals/runners/make_broad_set.py")
broad = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(broad)


def unit(unit_id, text, title="Sổ tay sinh viên", kind="page", path="", family="so_tay"):
    return broad.h7.Unit(unit_id=unit_id, chunk_ids=(f"c-{unit_id}",), document_id=f"d-{title}", version_id="v", doc_title=title, doc_family=family,
                         kind=kind, path=path, page=1, text=text, scope=broad.h7.Scope())


HANDBOOK = unit("u1", "Nhà H1: 6 tầng. Ký túc xá 1.000 giường. Học bổng ưu tiên ngườ i có điể m rè n luyệ n cao hơn, hộ ng\x02hèo.")
PASSAGES = {1: {"unit_id": "u1", "asked_before": False}}
CORPUS = {"Sổ tay sinh viên": broad.plain(HANDBOOK.text + " hoạt động công ích của khóa K71")}


def check(line):
    return broad.draft_cases([line], [HANDBOOK], PASSAGES, CORPUS)


@pytest.mark.parametrize("line", [
    "A|1|c|Ký túc xá có bao nhiêu giường?|1.000 giường",
    "A|1|c|Bằng điểm thì ưu tiên ai?|điểm rèn luyện cao hơn",      # PDF text with spaces inside words
    "A|1|c|Hộ nghèo có được ưu tiên không?|hộ nghèo",               # PDF text with a control character inside a word
    "P|1|c|Nhà H1 có 9 tầng đúng không?|Nhà H1: 6 tầng|Nhà H1 có 9 tầng",
    "S|Sổ tay|c|K72 thì sao?|K72|K72 được như K71|khóa K71",
    "N|-|c|Ký túc xá đóng cổng lúc mấy giờ?|đóng cổng",             # without diacritics this is also "hoạt động công ích"
    "X|Sổ tay|c|Nhà H1 mấy tầng?|Nhà H1: 6 tầng",
])
def test_a_draft_the_source_confirms_is_kept(line):
    cases, refused = check(line)
    assert len(cases) == 1 and not refused


@pytest.mark.parametrize("line,reason", [
    ("A|1|c|Ký túc xá có bao nhiêu giường?|1.200 giường", "FACT_NOT_IN_SOURCE"),
    ("P|1|c|Nhà H1 có 6 tầng đúng không?|1.000 giường|Nhà H1 có 6 tầng", "FALSE_VALUE_IS_IN_SOURCE"),
    ("S|Sổ tay|c|K71 thì sao?|K71|K71 được như K70|khóa K71", "SCOPE_NOT_OUTSIDE_THE_DOCUMENT"),
    ("N|-|c|Có hoạt động công ích không?|công ích", "SUBJECT_IS_IN_THE_CORPUS"),
    ("X|Sổ tay|c|Nhà H1 mấy tầng?|Nhà H1: 7 tầng", "FACT_NOT_IN_SOURCE"),
])
def test_a_draft_the_source_does_not_confirm_is_refused(line, reason):
    cases, refused = check(line)
    assert not cases and refused[0][0] == reason


def test_a_question_an_earlier_set_asked_is_a_repeat():
    earlier = [broad.words_of("Ký túc xá có bao nhiêu giường ạ?")]
    assert broad.repeats("ky tuc xa co bao nhieu giuong a", earlier)
    assert not broad.repeats("Nhà H1 có mấy tầng ạ?", earlier)


def course(unit_id, text, title):
    return unit(unit_id, text, title=title, kind="curriculum_row", family="ctdt")


PROGRAMMES = {"A70": ("a", "K70", "ngành A K70"), "A71": ("a", "K71", "ngành A K71"), "A71b": ("a", "K71", "ngành A K71")}


def test_a_course_with_two_answers_for_one_cohort_is_never_asked():
    units = [course("1", "100001 – 2\nCơ học đất", "A71"), course("2", "100002 – 3\nCơ học đất", "A71b"),
             course("3", "100003 – 2\nCơ học đá", "A71")]
    cases = broad.curriculum_cases(broad.course_rows(units, PROGRAMMES), random.Random(1), 5, 0, set(), [])
    assert [c["gold"][0]["unit_id"] for c in cases] == ["3"]


def test_the_value_of_the_other_cohort_is_a_forbidden_fact():
    units = [course("1", "100001 – 2\nCơ học đất", "A70"), course("2", "100001 – 3\nCơ học đất", "A71")]
    for seed in range(12):
        for case in broad.curriculum_cases(broad.course_rows(units, PROGRAMMES), random.Random(seed), 2, 0, set(), []):
            assert case["other_cohort"]
            if case["ask"] in {"credits", "both"}:
                asked, other = (2, 3) if "k70" in case["question"].casefold() else (3, 2)
                assert f"{asked} tín chỉ" in case["required_facts"] and case["forbidden_facts"] == [f"{other} tín chỉ"]


@pytest.mark.parametrize("text", ["100001 – 2\nCơ học đất và", "100001 – 2\nCơ học đất\n100002 – 2\nCơ học đá",
                                  "100001 – 2\nCơ học đất Tự chọn 1: 2TC", "100001 – 2\nĐất"])
def test_a_row_with_a_cut_or_mixed_name_is_not_used(text):
    assert broad.course_rows([course("1", text, "A71")], PROGRAMMES) == []


def test_a_name_that_disagrees_with_the_other_programmes_is_not_used():
    units = [course("1", "100001 – 2\nCơ học đất", "A70"), course("2", "100001 – 2\nCơ học đất", "A71"),
             course("3", "100001 – 2\nNền móng công trình", "A71b")]
    assert {r["unit"].unit_id for r in broad.course_rows(units, PROGRAMMES)} == {"1", "2"}


def test_the_sealed_set_is_a_quarter_with_the_same_mix():
    cases = [{"kind": k, "stratum": s, "question": f"{k}{s}{i}"} for k, s in (("answer", "x"), ("answer", "y"), ("absent", "absent"))
             for i in range(40)]
    opened, sealed = broad.split(cases, random.Random(3))
    assert len(opened) == 90 and len(sealed) == 30
    assert not {c["question"] for c in opened} & {c["question"] for c in sealed}
    assert {(k, s): sum((c["kind"], c["stratum"]) == (k, s) for c in sealed) for k, s in (("answer", "x"), ("absent", "absent"))
            } == {("answer", "x"): 10, ("absent", "absent"): 10}
