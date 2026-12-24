"""Does the code that answers timetable questions take questions about rules and programmes for its own?

  python scripts/uat/taken_over.py infra/local/knowledge-platform-20261023/campus-ops.sqlite3 var/uat/may-noi-bo/nham-viec.jsonl
Every question of the RAG sets goes through TimetableAnswers in this process, on the local timetable opened read-only: no model is called.
The RAG runtime (evals/replay/runtime.py) measures with this code switched off, so its numbers cannot show such a mistake.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))
from campus247.application.agents.my_schedule import MySchedule  # noqa: E402
from campus247.application.agents.timetable import TimetableAnswers  # noqa: E402
from campus247.application.training.reads import ConnectionStore  # noqa: E402

BEFORE = {"câu hỏi đầu tiên của cuộc trò chuyện": (),
          "hỏi ngay sau câu về lịch của mình": ("Lịch học của em tuần sau", "**Lịch của bạn — tuần sau**"),
          "hỏi ngay sau câu về một học phần": ("Học phần IT3180 có lớp nào?", "**Học phần IT3180 (Học máy)** có 2 lớp: IT3180-66IT1, phòng H3-302, TS. Phạm Thu Hà")}


def questions():
    found = {}
    for name in sorted((ROOT / "evals/datasets/rag-v2").rglob("*.jsonl")):
        if "draft" in name.name or "sample" in name.name:
            continue
        for line in name.read_text(encoding="utf-8").splitlines():
            row = json.loads(line) if line.startswith("{") else {}
            if isinstance(row.get("question"), str):
                found.setdefault(row["question"], row)
    return list(found)


def main():
    con = sqlite3.connect(f"file:{Path(sys.argv[1]).resolve().as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    store = ConnectionStore(con)
    answers = TimetableAnswers(SimpleNamespace(store=store, allows=lambda *_: True))
    answers.mine = MySchedule(None, now=answers._now)
    answers.mine._answer = lambda *_: ("MINE", "", {}, [])  # only whether it answers matters here, not the person's rows
    code = store.one("SELECT student_code FROM trn_enrolments WHERE status = 'ACTIVE' LIMIT 1")["student_code"]
    student = SimpleNamespace(roles=["STUDENT"], student_code=code, subject_id="uat", user_id="uat")
    asked, out = questions(), []
    for n, (when, turns) in enumerate(BEFORE.items(), 1):
        history = [SimpleNamespace(role=role, content=text) for role, text in zip(("user", "assistant"), turns, strict=False)]
        wrong = [(answer.kind, q) for q in asked if (answer := answers.answer(student, q, history)) is not None and answer.kind in ("COURSE", "SECTION", "ROOM", "LECTURER")]
        out.append({"id": f"NHAMVIEC-{n}", "question": f"{len(asked)} câu hỏi quy chế và chương trình đào tạo, {when}", "group": "bộ câu hỏi RAG",
                    "expected": "Không câu nào bị trả lời bằng thời khóa biểu", "status": "LOI" if wrong else "DAT",
                    "detail": f"{len(wrong)} câu bị trả lời bằng thời khóa biểu: " + "; ".join(f"[{kind}] {q}" for kind, q in wrong) if wrong else ""})
        print(when, len(asked), "wrong:", len(wrong))
    Path(sys.argv[2]).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")


if __name__ == "__main__":
    main()
