"""The free comparison of two indexes counts what the writer is given, and says which questions changed."""
import importlib.util
import json
from pathlib import Path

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
