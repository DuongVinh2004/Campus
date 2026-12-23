"""The free comparison of two indexes counts what the writer is given, and says which questions changed."""
import asyncio
import importlib.util
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from campus247.agent.nodes.rag_v2 import OTHER_YEAR_NEAR

from tests.rag_v2.test_service import UnitIndex, unit

spec = importlib.util.spec_from_file_location("rag_index_compare", Path(__file__).resolve().parents[2] / "evals/runners/rag_index_compare.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def row(case, page=True, facts=True, kind="writer", **more):
    return {"case_id": case, "question": f"câu {case}", "kind": kind, **({"page": page, "facts": facts, "bytes": 100, "sources": [case]}
                                                                          if kind == "writer" else {"text": "…"}), **more}


def test_only_single_turn_questions_with_a_checked_passage_are_measured_once(tmp_path):
    cases = [{"question": "a", "gold": [{"chunk_id": "c"}]}, {"question": "a", "gold": [{"chunk_id": "c"}]}, {"question": "b", "gold": []},
             {"question": "c", "gold": [{"chunk_id": "c"}], "history": ["trước đó"]}]
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n\n", encoding="utf-8")
    assert [case["question"] for case in compare.questions([path])] == ["a"]


def test_a_fact_is_found_whatever_the_spaces_marks_and_line_breaks():
    assert compare.squeeze("Phòng 109 - Nhà A1") in compare.squeeze("tại phòng 109\n– nhà A1, tầng 1")
    assert compare.squeeze("4 giờ/ngày") not in compare.squeeze("14 giờ một ngày")


def test_the_difference_names_every_question_that_changed():
    old = [row("1"), row("2"), row("3", page=False, facts=False), row("4"), row("only-old")]
    new = [row("1"), row("2", page=False), row("3"), row("4", kind="clarify")]
    found = compare.difference(old, new)
    assert found["questions"] == 4 and found["same_sources"] == 3
    assert found["lost_page"] == ["2", "4"] and found["gained_page"] == ["3"]
    assert found["lost_facts"] == ["4"] and found["gained_facts"] == ["3"] and found["other_kind"] == ["4"]
    assert found["new"] == {"questions": 4, "writer": 3, "page": 2, "facts": 3, "sources_mean": 1.0, "bytes_mean": 100,
                            "without_writer": {"clarify": 1}}


def test_a_question_is_given_the_rows_it_would_be_given_in_use():
    units = [replace(unit(uid=c * 16), chunk_ids=(c,)) for c in ("general", "k71", "k64", "old-year")]
    scopes = {"general": None, "k71": {"kind": "COHORT_SNAPSHOT", "cohorts": ["K71"]}, "k64": {"kind": "COHORT_SNAPSHOT", "cohorts": ["K64"]},
              "old-year": {"kind": "ACADEMIC_YEAR", "requires_academic_year": True, "academic_years": ["2020-2021"]}}

    async def only_there(*_, near):
        return reached and near == OTHER_YEAR_NEAR            # looks as far down as the running system does
    system = compare.System.__new__(compare.System)
    system.index = SimpleNamespace(index=UnitIndex(units), units={u.unit_id: u for u in units})
    system._scopes, system._extra, system._views, system.service = scopes, {}, {}, SimpleNamespace(reaches_other_year=only_there)
    system._rows = {c: {"chunk_id": c, "content_text": f"Nội dung {c}", "title": "Quy chế", "source_id": "d", "document_version_id": "v",
                        "section_path": "1", "page_start": 1} for c in scopes}

    def rows(question):
        return set(asyncio.run(system.granted(question))._rows)
    reached = False
    assert rows("K71 học phí bao nhiêu?") == {"general", "k71"} and rows("Học phí bao nhiêu?") == {"general", "k71", "k64"}
    reached = True                                          # only the notice of another year answers it
    assert rows("Học phí bao nhiêu?") == {"general", "k71", "k64", "old-year"}
    assert rows("Học phí hiện nay bao nhiêu?") == {"general", "k71", "k64"}           # asked about now: never the old year
    system._scopes = None
    assert asyncio.run(system.granted("K71?")) is system.index
