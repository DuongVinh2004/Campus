"""F5 acceptance §3.1: 50 natural requests per procedure, labelled with the procedure and the field values they state.

The requests are built from phrase lists written from the playbooks' titles and fields (what a student would type),
not from the recogniser's vocabulary. Every gold value is checked by code to be a substring of its sentence.
Measures: recognition (procedure_id == gold), wrong fills (filled value != gold, over all filled values) and
complete fills (gold values filled correctly, over all gold values). No model is called.

    python -B evals/runners/procedure_gold_eval.py --set a --out evals/results/procedures-gold-20261128
    python -B evals/runners/procedure_gold_eval.py --set b --out evals/results/procedures-gold-20261128-b
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))

SEED = 20261128
OPENERS = ["", "Em chào thầy cô, ", "Cho em hỏi, ", "Dạ, ", "Mình là sinh viên năm 3, ", "Thầy ơi, ", "Em muốn nhờ trợ lý: "]

CERTIFICATE = {
    "cores": ["em cần xin giấy xác nhận sinh viên", "em muốn làm giấy xác nhận đang học", "cho em xin giấy xác nhận là sinh viên đang học tại trường",
              "em cần giấy xác nhận sinh viên đang học", "làm sao để xin giấy xác nhận sinh viên"],
    "purposes": [("để vay vốn ngân hàng", "Vay vốn"), ("để xin visa đi Nhật", "Xin visa"), ("để hoãn nghĩa vụ quân sự", "Hoãn nghĩa vụ quân sự"),
                 ("để nộp hồ sơ cơ quan nơi bố em làm", "Hồ sơ cơ quan"), ("", None)],
    "copies": [("", None), (", lấy 2 bản", 2), (", cần 3 bản", 3)],
}
APPEAL = {
    "cores": ["em muốn phúc khảo bài thi môn {code}", "em xin phúc khảo kết quả học phần {code}", "cho em đề nghị chấm lại bài thi kết thúc học phần {code}",
              "điểm thi học phần {code} của em thấp bất thường, em muốn phúc khảo", "em cần làm đơn phúc khảo môn {code}"],
    "codes": ["CS2045", "MA1012", "KT3301", "XD2210", "TH4402", "VL1101", "QT2208", "IT3080", "CT2050", "NN1203"],
    "semesters": [("", None), (" học kỳ 1 năm 2026-2027", "học kỳ 1 năm 2026-2027"), (" kỳ 2", None)],
}
LEAVE = {
    "cores": ["em muốn xin nghỉ học tạm thời", "em xin nghỉ học tạm thời và bảo lưu kết quả đã học", "em muốn bảo lưu kết quả học tập để nghỉ học",
              "cho em hỏi thủ tục nghỉ học tạm thời", "em cần xin nghỉ học tạm thời một thời gian"],
    "reasons": ["vì phải đi nghĩa vụ quân sự", "vì lý do sức khỏe", "vì gia đình có việc riêng", "để đi thi đấu quốc tế", ""],
    "durations": [("", None), (" trong 1 học kỳ", None), (" khoảng 2 học kỳ", None)],
}

# Set B, written before any change to the recogniser (2026-11-28), with other wording, other codes, some text without
# diacritics, and the leave duration as a gold field. Used as the held-out check for that change.
SEED_B = 20261129
OPENERS_B = ["", "Xin chào, ", "Anh chị cho em hỏi ", "Em là K68, ", "Hello, ", "Phiền trợ lý giúp em: ", "Chào bạn, "]
CERTIFICATE_B = {
    "cores": ["trường cấp giấy chứng nhận đang là sinh viên ở đâu", "em cần một tờ xác nhận sinh viên", "em muon xin giay xac nhan sinh vien",
              "làm thủ tục xác nhận sinh viên đang học thế nào", "nhờ trường xác nhận giúp em là sinh viên đang theo học"],
    "purposes": [("để làm hồ sơ vay vốn sinh viên", "Vay vốn"), ("cho hồ sơ xin visa du học", "Xin visa"), ("nộp cho địa phương để hoãn nghĩa vụ quân sự", "Hoãn nghĩa vụ quân sự"),
                 ("để bổ sung hồ sơ cơ quan của mẹ", "Hồ sơ cơ quan"), ("", None)],
    "copies": [("", None), (", in giúp em 4 bản", 4), (" (1 bản)", 1)],
}
APPEAL_B = {
    "cores": ["bài cuối kỳ môn {code} em nghĩ bị chấm sai, em muốn chấm lại", "xin phuc khao mon {code}", "em không đồng ý với điểm thi {code}, muốn phúc khảo",
              "nộp đơn phúc khảo cho học phần {code} ở đâu", "em đề nghị chấm lại bài thi học phần {code}"],
    "codes": ["GT1103", "KC3010", "DT2207", "HH1050", "CK2301", "MT3105", "TC2002", "KS4015", "XH1001", "AV2033"],
    "semesters": [("", None), (", học kỳ 2 năm 2025-2026", "học kỳ 2 năm 2025-2026"), (" vừa rồi", None)],
}
LEAVE_B = {
    "cores": ["em muốn tạm dừng học một thời gian", "cho em bảo lưu kết quả học tập", "em muon nghi hoc tam thoi",
              "thủ tục xin nghỉ học tạm thời gồm những gì", "em định nghỉ học tạm thời rồi quay lại học tiếp"],
    "reasons": ["vì được gọi nhập ngũ", "vì phải điều trị bệnh dài ngày", "vì hoàn cảnh gia đình khó khăn", "để tham dự giải đấu quốc tế", ""],
    "durations": [("", None), (", nghỉ 1 học kỳ", 1), (", xin nghỉ 2 học kỳ", 2)],
}
# Set C, written after the change as a stress check: wording chosen to differ from the playbook phrases.
SEED_C = 20261130
OPENERS_C = ["", "Cho mình hỏi, ", "Em năm 2, ", "Ad ơi, ", "Mong nhà trường hỗ trợ: ", "Bạn ơi, ", "Dạ cho em hỏi "]
CERTIFICATE_C = {
    "cores": ["em cần giấy chứng minh mình là sinh viên của trường", "xin cấp giấy xác nhận học tập", "em cần tờ giấy trường đóng dấu xác nhận em đang đi học",
              "làm giấy xác nhận sinh viên mất bao lâu", "em muốn xin bản xác nhận sinh viên"],
    "purposes": [("để làm thủ tục vay vốn", "Vay vốn"), ("vì em đang xin visa", "Xin visa"), ("để làm đơn hoãn nghĩa vụ quân sự", "Hoãn nghĩa vụ quân sự"),
                 ("theo yêu cầu hồ sơ cơ quan", "Hồ sơ cơ quan"), ("", None)],
    "copies": [("", None), (", em cần 2 bản", 2), (", 5 bản ạ", 5)],
}
APPEAL_C = {
    "cores": ["em muốn khiếu nại kết quả thi môn {code}", "điểm môn {code} sai rồi, em xin xem lại bài", "em xin chấm lại môn {code}",
              "thủ tục phúc khảo điểm học phần {code} thế nào", "em nghĩ bài thi {code} của em bị cộng điểm nhầm, muốn phúc khảo"],
    "codes": ["CS3101", "MA2003", "KT1204", "XD4402", "TH2210", "VL2001", "QT1105", "IT4080", "CT3050", "NN2203"],
    "semesters": [("", None), (" (học kỳ 1 năm học 2026-2027)", "học kỳ 1 năm học 2026-2027"), (" kỳ này", None)],
}
LEAVE_C = {
    "cores": ["em muốn xin dừng học một kỳ", "em xin tạm nghỉ để đi làm", "em muốn bảo lưu", "cho em hỏi về việc nghỉ học tạm thời",
              "em phải nghỉ học tạm thời"],
    "reasons": ["vì đi nghĩa vụ", "vì ốm", "vì lý do riêng", "vì đi thi đấu ở nước ngoài", ""],
    "durations": [("", None), (", nghỉ 1 kỳ", 1), (", em định nghỉ 3 học kỳ", 3)],
}
SETS = {"c": (SEED_C, OPENERS_C, CERTIFICATE_C, APPEAL_C, LEAVE_C), "a": (SEED, OPENERS, CERTIFICATE, APPEAL, LEAVE), "b": (SEED_B, OPENERS_B, CERTIFICATE_B, APPEAL_B, LEAVE_B)}


def fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def build_cases(name: str = "a") -> list[dict]:
    seed, OPENERS, CERTIFICATE, APPEAL, LEAVE = SETS[name]  # noqa: N806 -- the set's phrase lists
    rng = random.Random(seed)
    cases: list[dict] = []

    def add(pid: str, combos: list[tuple[str, dict]]):
        rng.shuffle(combos)
        for sentence, gold in combos[:50]:
            for key, value in gold.items():
                assert fold(str(value)) in fold(sentence), (sentence, key, value)  # gold values are in the sentence
            cases.append({"id": f"{pid}-{len([c for c in cases if c['procedure'] == pid]) + 1:02d}", "procedure": pid, "text": sentence, "fields": gold})

    combos = []
    for opener, core, (purpose_text, purpose), (copy_text, copies) in itertools.product(OPENERS, CERTIFICATE["cores"], CERTIFICATE["purposes"], CERTIFICATE["copies"]):
        gold = {k: v for k, v in (("purpose", purpose), ("copies", copies)) if v is not None}
        combos.append(((opener + core + (" " + purpose_text if purpose_text else "") + copy_text + ".").strip(), gold))
    add("student-certificate", combos)

    combos = []
    for opener, core, code, (sem_text, sem) in itertools.product(OPENERS, APPEAL["cores"], APPEAL["codes"], APPEAL["semesters"]):
        gold = {"course_code": code, **({"semester": sem} if sem else {})}
        combos.append(((opener + core.format(code=code) + sem_text + ".").strip(), gold))
    add("grade-appeal", combos)

    combos = []
    for opener, core, reason, (dur_text, duration) in itertools.product(OPENERS, LEAVE["cores"], LEAVE["reasons"], LEAVE["durations"]):
        gold = {"duration_semesters": duration} if duration is not None and name in ("b", "c") else {}
        combos.append(((opener + core + (" " + reason if reason else "") + dur_text + ".").strip(), gold))
    add("leave-of-absence", combos)
    return cases


def run(out: Path, name: str = "a") -> dict:
    from campus247.application.campus_ops.service import SERVICE_KINDS, CampusOpsService
    from campus247.application.procedures.service import ProcedureService
    from campus247.domain.procedures import load_procedures
    from campus247.infrastructure.knowledge.rag_v2_units import RagV2Units
    from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
    from campus247.ports.identity import IdentityContext, IdentityRole

    units = RagV2Units(ROOT / "data" / "rag_v2_index")
    procs = load_procedures(ROOT / "config" / "procedures", service_kinds=set(SERVICE_KINDS), unit_text=units.text)
    now = datetime.now(timezone.utc)
    student = IdentityContext(subject_id="01900000-0000-7000-8000-000000000001", external_subject="x", issuer="local", roles=(IdentityRole.STUDENT,),
                              display_name="x", auth_time=now, expires_at=now + timedelta(hours=1), student_code="S1")
    cases = build_cases(name)
    rows, per = [], {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        store = CampusOpsStore(Path(tmp) / "ops.sqlite3")
        store.seed()
        svc = ProcedureService(store, CampusOpsService(store), procs, signing_key="eval")
        for case in cases:
            got = svc.from_text(student, case["text"])
            filled = {e["field"]: e["value"] for e in got["extracted"]}
            wrong = [k for k, v in filled.items() if fold(str(case["fields"].get(k, "\0"))) != fold(str(v))]
            complete = [k for k, v in case["fields"].items() if k in filled and fold(str(filled[k])) == fold(str(v))]
            row = {**case, "got_procedure": got["procedure_id"], "filled": filled, "wrong": wrong, "complete": complete}
            rows.append(row)
            s = per.setdefault(case["procedure"], {"cases": 0, "recognised": 0, "filled": 0, "wrong": 0, "gold_values": 0, "complete": 0})
            s["cases"] += 1
            s["recognised"] += int(got["procedure_id"] == case["procedure"])
            s["filled"] += len(filled)
            s["wrong"] += len(wrong)
            s["gold_values"] += len(case["fields"])
            s["complete"] += len(complete)
        store.close()  # Windows does not delete a folder that holds an open file
    total = {k: sum(s[k] for s in per.values()) for k in ("cases", "recognised", "filled", "wrong", "gold_values", "complete")}
    report = {"set": name, "seed": SETS[name][0], "per_procedure": per, "total": total,
              "recognition": round(total["recognised"] / total["cases"], 4),
              "wrong_fill_rate": round(total["wrong"] / total["filled"], 4) if total["filled"] else 0.0,
              "complete_fill_rate": round(total["complete"] / total["gold_values"], 4) if total["gold_values"] else None,
              "thresholds": {"recognition": ">= 0.95", "wrong_fill_rate": "<= 0.01", "complete_fill_rate": ">= 0.85"}}
    (out / "cases.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--set", choices=sorted(SETS), default="a")
    args = parser.parse_args()
    target = (ROOT / args.out).resolve()
    if ROOT not in target.parents:
        raise SystemExit("--out must stay inside the repository")
    target.mkdir(parents=True, exist_ok=True)
    print(json.dumps(run(target, args.set), ensure_ascii=False, indent=2))
