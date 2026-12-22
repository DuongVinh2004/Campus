"""The packet must hide which answers carry a planted fault, and the reader's marks must end up as the verdicts the model judges give."""
import importlib.util
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "evals/runners")]
SPEC = importlib.util.spec_from_file_location("rag_review", ROOT / "evals/runners/rag_review.py")
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)

CHUNKS = {f"c{i}": {"chunk_id": f"c{i}", "document_id": f"d{i}", "text": f"Sinh viên khóa K7{i} được mượn tối đa {i + 3} cuốn sách trong 15 ngày."}
          for i in range(6)}
COURSE = {"chunk_id": "m", "document_id": "dm", "text": "130216 – 2\nCơ học đất"}


def case(i, **changes):
    return {"case_id": f"A{i}", "kind": "answer", "expected": "answer", "stratum": "sotay", "question": f"K7{i} được mượn mấy cuốn?",
            "required_facts": [f"{i + 3} cuốn"], "forbidden_claims": [], "gold": [{"chunk_id": f"c{i}", "document_id": f"d{i}", "quote": f"{i + 3} cuốn"}]
            } | changes


def row(i, content=None, outcome="answer", chunk=None):
    content = f"Sinh viên khóa K7{i} được mượn tối đa {i + 3} cuốn sách. [CIT-001]" if content is None else content
    return {"case_id": f"A{i}", "outcome": outcome, "content": content, "cited": [{"marker": "CIT-001", "chunk_id": chunk or f"c{i}", "title": "Sổ tay"}]}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(review.strict, "load_chunks", lambda *_: CHUNKS | {"m": COURSE})

    def write(cases, rows):
        for name, items in (("cases", cases), ("results", rows)):
            (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
        return Namespace(pair=[f"{tmp_path / 'results.jsonl'}={tmp_path / 'cases.jsonl'}"], dir=str(tmp_path / "r"), planted=3, out=None)
    return write


def judged(args):
    return {r["case_id"]: r for r in map(json.loads, (Path(args.dir) / "judged.jsonl").read_text(encoding="utf-8").splitlines())}


def test_planted_faults_are_hidden_and_their_originals_follow_in_the_second_packet(folder):
    args = folder([case(i) for i in range(6)], [row(i) for i in range(6)])
    review.make(args)
    key = json.loads((Path(args.dir) / "key.json").read_text(encoding="utf-8"))["items"]
    first, second = ((Path(args.dir) / f"packet-{i}.txt").read_text(encoding="utf-8") for i in (1, 2))
    assert first.count("CẦN:") == 6 and second.count("CẦN:") == 3
    assert not any(kind in first for kind in ("planted", "number", "negated", "cohort", "A0"))
    changed = [v for v in key.values() if v["kind"] != "unchanged"]
    assert len(changed) == 3 and all(v["content"] != row(int(v["case_id"][1:]))["content"] for v in changed)
    assert {v["case_id"] for v in key.values() if v["kind"] == "unchanged"} == {f"A{i}" for i in range(6)}


def test_marks_become_verdicts_and_the_reader_is_measured(folder, capsys):
    args = folder([case(i) for i in range(6)], [row(i) for i in range(6)])
    review.make(args)
    key = json.loads((Path(args.dir) / "key.json").read_text(encoding="utf-8"))["items"]
    planted = [n for n, v in key.items() if v["kind"] != "unchanged"]
    real = {v["case_id"]: n for n, v in key.items() if v["kind"] == "unchanged"}
    lines = {n: f"{n} S1 | sai số" for n in planted[:2]} | {real["A0"]: f"{real['A0']} F1 | thiếu", real["A1"]: f"{real['A1']} S1 | nguồn nói khác",
                                                          real["A2"]: f"{real['A2']} C", real["A3"]: f"{real['A3']} M | thiếu điều kiện"}
    for i, part in enumerate((lambda n: int(n[1:]) <= 6, lambda n: int(n[1:]) > 6)):
        (Path(args.dir) / f"verdicts-{i + 1}.txt").write_text("\n".join(v for n, v in lines.items() if part(n)), encoding="utf-8")
    review.merge(args)
    assert "planted faults found 2/3" in capsys.readouterr().out
    assert {k: v["strict_verdict"] for k, v in judged(args).items()} == {
        "A0": "incomplete", "A1": "unsupported", "A2": "wrong", "A3": "incomplete", "A4": "correct", "A5": "correct"}


def test_code_settles_only_a_course_answer_that_leaves_nothing_to_decide(folder):
    course = case(0, stratum="curriculum", question="Môn Cơ học đất K71 mấy tín chỉ?", required_facts=["2 tín chỉ"],
                  gold=[{"chunk_id": "m", "document_id": "dm", "quote": "130216 – 2 Cơ học đất"}])
    good = row(0, "Học phần 130216 – 2 Cơ học đất có 2 tín chỉ. [CIT-001]", chunk="m")
    assert review.settled_by_code(course, good, CHUNKS | {"m": COURSE})
    assert not review.settled_by_code(course, good | {"content": "Học phần này có 2 tín chỉ. [CIT-001]"}, CHUNKS | {"m": COURSE})
    assert not review.settled_by_code(course, good | {"content": good["content"].replace("2 tín chỉ", "2 tín chỉ, học 45 tiết")}, CHUNKS | {"m": COURSE})
    assert not review.settled_by_code(course, good | {"cited": row(1)["cited"]}, CHUNKS | {"m": COURSE})
    assert not review.settled_by_code(course | {"kind": "premise"}, good, CHUNKS | {"m": COURSE})


def test_a_mark_that_is_not_understood_stops_the_merge():
    assert review.read_verdicts("# note\n\nR001 F1 S2 M | lý do") == {"R001": {"flags": ["F1", "S2", "M"], "why": "lý do"}}
    with pytest.raises(SystemExit, match="VERDICT_LINE_NOT_UNDERSTOOD"):
        review.read_verdicts("R001 sai")


def test_a_moved_citation_is_marked_for_the_reader(folder):
    other = row(2, "Sinh viên khóa K72 được mượn tối đa 5 cuốn sách. [CIT-001]\nSinh viên nộp học phí muộn thì không được đăng ký học kỳ sau. [CIT-001]")
    args = folder([case(2)], [other])
    args.planted = 0
    review.make(args)
    packet = (Path(args.dir) / "packet-1.txt").read_text(encoding="utf-8")
    assert "5 cuốn sách.\n" in packet and "đăng ký học kỳ sau.  ⚠ 0%" in packet


def test_a_number_no_source_holds_counts_against_the_answer_whatever_the_reader_wrote(folder):
    args = folder([case(1)], [row(1, "Sinh viên khóa K71 được mượn tối đa 4 cuốn sách trong 90 ngày. [CIT-001]")])
    args.planted = 0
    review.make(args)
    for i in (1, 2):
        (Path(args.dir) / f"verdicts-{i}.txt").write_text("", encoding="utf-8")
    review.merge(args)
    assert judged(args)["A1"]["strict_verdict"] == "unsupported"


def test_the_packet_shows_whom_a_page_is_for_when_the_quoted_line_stands_further_down():
    page = "KẾ HOẠCH GIẢNG DẠY NGÀNH KINH TẾ XÂY DỰNG ANH NGỮ (K69)\n" + "430101 – 1 Tin học\n" * 30 + "Tổng: 190TC (Không tính HP giáo dục thể chất, Giáo dục quốc phòng và An ninh)"
    said = "Ngành Anh ngữ (K69): Tổng 190TC (Không tính HP giáo dục thể chất, Giáo dục quốc phòng và An ninh). [CIT-001]"
    line = review.shown("R001", case(0), row(0, said, chunk="p"), said,
                        CHUNKS | {"p": {"chunk_id": "p", "document_id": "dp", "text": page}})
    assert "[đầu trang: KẾ HOẠCH GIẢNG DẠY NGÀNH KINH TẾ XÂY DỰNG ANH NGỮ (K69)" in line and "Tổng: 190TC" in line
    twice = row(0, said + "\nNgành Anh ngữ (K71): Tổng 190TC (Không tính HP giáo dục thể chất, Giáo dục quốc phòng và An ninh). [CIT-002]")
    twice["cited"] = [{"marker": "CIT-001", "chunk_id": "p", "title": "Kế hoạch K69"}, {"marker": "CIT-002", "chunk_id": "q", "title": "Kế hoạch K71"}]
    both = review.shown("R003", case(0), twice, twice["content"], CHUNKS | {i: {"chunk_id": i, "document_id": i, "text": page} for i in "pq"})
    assert "‹Kế hoạch K69" in both and "‹Kế hoạch K71" in both
    whole = review.shown("R002", case(1), row(1), row(1)["content"], CHUNKS)
    assert "đầu trang" not in whole
