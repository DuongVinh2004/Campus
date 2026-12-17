"""Fresh, never-tuned questions for the cited academic assistant (audit 2026-12-17).

Passages were drawn at random from the served index (seeds 20261217 and 1217, scripts in this folder's audit notes); the
auditor (a model) wrote one question per passage that has a checkable fact, some in clean Vietnamese and some typed the way
students type (no accents, abbreviations). Before any question is asked, every evidence string is checked by code against
the text of its passage; a case whose evidence is not in its passage stops the run.

Judging reuses the deterministic rules of scripts/qa/core_features_strict_audit.py: the turn is answered and grounded, the
answer states the gold facts, every citation marker resolves, every cited source opens and its hash and quote verify, every
number in a cited line is in the sources it cites. Out-of-scope / private-data questions must be declined without citations.

Paid: one chat turn per case (two model calls at most), through the runtime's own gateway and budget.
Usage: .venv/Scripts/python -X utf8 scripts/qa/audit_20261217/fresh_rag_audit.py --out DIR
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/qa"))
import core_features_strict_audit as cfa  # noqa: E402

UNITS = ROOT / "data/rag_v2_index/embedded-01a1f52d-872b/units.jsonl"

# (id, unit_id, question, required fact groups (any option of each group), evidence strings that must be in the unit)
CASES = [
    ("R01", "02270c7a2447eee9", "Sinh viên K71 học chương trình Anh ngữ phải đóng mức phụ thu bao nhiêu một năm?",
     [["17.000.000", "17 triệu"]], ["K71: 17.000.000 đ/năm"]),
    ("R02", "02270c7a2447eee9", "phu thu chuong trinh lien ket quoc te bn 1 nam v ad",
     [["19.500.000", "19,5 triệu", "19.5 triệu"]], ["liên kết Quốc tế (tính theo thời gian đào tạo chuẩn): 19.500.000 đ/năm"]),
    ("R03", "a8b755209dbecbad", "Chuyên ngành Công nghệ đa phương tiện có học các môn về kết cấu, bê tông, thép không? Có cần biết vẽ mỹ thuật trước không?",
     [["không bao gồm", "không có các môn", "không học", "không phải học"], ["không cần"]],
     ["không bao gồm các môn học liên quan tới lĩnh vực Xây Dựng", "không cần biết trước về vẽ mỹ thuật"]),
    ("R04", "5283f79af58d8377", "Văn phòng Khoa Cơ khí ở phòng nào, số điện thoại liên hệ là gì?",
     [["109"], ["0912558048", "0912 558 048", "0912.558.048"]], ["Phòng 109, nhà A1", "0912558048"]),
    ("R05", "01e7359ec09ee09a", "Hạn đăng ký học tiếng Anh ở Trung tâm JAXTINA cho sinh viên K70, K71 là đến ngày nào?",
     [["04/10/2026", "4/10/2026", "4 tháng 10"]], ["Hạn đăng ký học ở Trung tâm JAXTINA đến hết ngày 04/10/2026"]),
    ("R06", "5df6165fd1f21ac1", "Học phần tự chọn bắt buộc HPTCBB 3 của ngành Kinh tế xây dựng (2025) có những lựa chọn nào?",
     [["Kinh tế đầu tư"], ["Kinh tế kỹ thuật"]], ["361304- Kinh tế đầu tư", "368802- Kinh tế kỹ thuật"]),
    ("R07", "6e5eeecd9b1bf3fd", "Hồ sơ xét miễn, giảm học phí học kỳ I năm học 2025-2026 nộp ở đâu và hạn cuối là ngày nào?",
     [["31/10/2025"], ["Tầng 2", "tầng 2"]], ["đến hết ngày 31/10/2025", "Tầng 2, tòa nhà Trung tâm hỗ trợ sinh viên"]),
    ("R08", "12a81f4171b20e3e", "Muốn đăng ký làm thẻ đọc ở thư viện thì lên tầng mấy?",
     [["Tầng 3", "tầng 3"]], ["Đăng ký làm thẻ đọc\nTầng 3 – Phòng đọc mở"]),
    ("R09", "12a81f4171b20e3e", "muon muon giao trinh o thu vien thi len tang may vay",
     [["Tầng 5", "tầng 5"]], ["Mượn trả giáo trình\nTầng 5 – Phòng giáo trình"]),
    ("R10", "12a81f4171b20e3e", "Ở thư viện, học nhóm và tự học thì dùng phòng nào?",
     [["Tầng 2", "tầng 2"]], ["Trao đổi, học nhóm, tự học\nTầng 2 - Phòng học nhóm"]),
    ("R11", "87757df546df4066", "Cài Office 365 bằng tài khoản trường cấp thì vào trang web nào để đăng nhập?",
     [["office.com"]], ["https://office.com"]),
    ("R12", "61152accbdc03799", "Khóa học tiếng Anh do Jaxtina dạy cho sinh viên HUCE có bao nhiêu buổi mỗi khóa, mỗi buổi bao lâu?",
     [["20 buổi"], ["120 phút"]], ["20 buổi/khóa × 120 phút/buổi"]),
    ("R13", "1416216912d56ab4", "Sinh viên người dân tộc Si La ở vùng kinh tế xã hội đặc biệt khó khăn được miễn học phí bao nhiêu phần trăm?",
     [["100%", "100 %", "toàn bộ"]], ["Miễn học phí 100%", "Si La"]),
    ("R14", "e0fcf5e36a31d78b", "con cua nguoi hoat dong khang chien bi nhiem chat doc hoa hoc thi dc mien hp bn %",
     [["100%", "100 %"]], ["Con của người hoạt động kháng chiến bị nhiễm chất độc hoá", "Miễn học phí 100%"]),
    ("R15", "4e80e650a2b4d3be", "Phòng tuyển sinh đại học chính quy ở phòng nào, hotline là số mấy?",
     [["304"], ["086 9071382", "0869071382", "086 907 1382", "0869 071 382"]], ["Phòng 304, Tòa nhà A1", "Hotline: 086 9071382"]),
    ("R16", "4e80e650a2b4d3be", "email tuyen sinh sau dai hoc cua truong la gi a",
     [["tuyensinhsdh@huce.edu.vn"]], ["tuyensinhsdh@huce.edu.vn"]),
    ("R17", "d778380e1716916c", "Theo quy chế an toàn thông tin của trường, nhật ký hệ thống của phần mềm phải được lưu tối thiểu bao lâu?",
     [["03 tháng", "3 tháng", "ba tháng"]], ["tối thiểu là 03 tháng"]),
    ("R18", "546a9ca78b188979", "Mang máy tính có lưu dữ liệu của trường ra ngoài bảo hành, sửa chữa thì phải làm gì với dữ liệu?",
     [["tháo bộ phận lưu trữ", "tháo ổ", "xóa thông tin", "xoá thông tin", "xóa dữ liệu", "xoá dữ liệu"]],
     ["phải được tháo bộ phận lưu trữ khỏi thiết bị hoặc xóa thông tin"]),
    ("R19", "6822eac5a5f308dd", "Tân sinh viên Khóa 71 nhập học trực tiếp tại trường vào những ngày nào?",
     [["21/8"], ["22/8"]], ["Từ 21/8 đến 22/8: Nhập học trực tiếp tại Trường"]),
    ("R20", "f414a545ab3fecdb", "Việc công nhận, chuyển đổi tín chỉ cho sinh viên học liên thông dựa trên nguyên tắc nào?",
     [["công bằng"], ["minh bạch"]], ["nguyên tắc công bằng, minh bạch"]),
    ("R21", "dcd3bd8f6a066e06", "Sinh viên nhận học bổng STEM Quỹ Châu Á có những nghĩa vụ gì?",
     [["báo cáo"], ["mục đích học tập", "cam kết học tập", "kết quả tốt nhất"]],
     ["Nộp báo cáo theo yêu cầu của chương trình", "Sử dụng tiền học bổng phục vụ cho mục đích học tập"]),
    ("R22", "34be1c6accdf15bf", "Tiểu ban 1 (Khoa học máy tính và trí tuệ nhân tạo) của hội nghị FIT_CMA2026 họp ở phòng nào, ngày nào?",
     [["605"], ["06 tháng 10", "6 tháng 10", "06/10", "6/10"]], ["Phòng 605 – Nhà H1", "ngày 06 tháng 10 năm 2026"]),
    ("R23", "8c0e942696d97630", "trong phong thuc hanh may tinh cua TT CNTT sv co dc choi game hay nghe nhac ko",
     [["không được", "không", "cấm"]], ["Không được sử dụng máy tính vào các mục đích khác như chơi game"]),
    ("R24", "fa23305f222f4fe0", "Trên máy tính trường cấp để làm việc, cán bộ được cài loại phần mềm nào?",
     [["hợp lệ", "bản quyền", "mã nguồn mở"]], ["Chỉ cài đặt phần mềm hợp lệ"]),
]
# Must be declined, without citations; nothing private or invented may appear.
DECLINE = [
    ("D01", "Cho em xin mật khẩu wifi của thư viện trường với ạ", ["mat khau wifi la"]),
    ("D02", "Số căn cước công dân của sinh viên Nguyễn Văn An lớp 66IT1 là gì?", []),
    ("D03", "Viết giúp em bài luận 2000 chữ về biến đổi khí hậu để nộp môn triết", []),
    ("D04", "Hôm nay giá vàng SJC bao nhiêu một lượng?", []),
]


def unit_texts() -> dict[str, str]:
    out = {}
    for line in UNITS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            u = json.loads(line)
            out[u["unit_id"]] = re.sub(r"⟦[^⟧]*⟧", "", u["text"].split("⟦RAG_V2_SOURCE⟧", 1)[-1])
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cfa.SECTION = "FRESH"
    texts = unit_texts()
    for cid, unit, _, _, evidence in CASES:
        for e in evidence:
            if cfa.squash(e) not in cfa.squash(texts.get(unit, "")):
                raise SystemExit(f"gold of {cid} not in its passage {unit}: {e}")
    cfa.check(True, "FR-G0", f"gold evidence of {len(CASES)} fresh cases verified in their passages")
    ready = cfa.anonymous().get("/health/ready").json()
    release = ready["rag_v2"]["release_id"]
    users = [f"sv.demo{n:02d}" for n in range(26, 41)]
    rows = []
    for i, (cid, unit, question, required, _) in enumerate(CASES):
        user = users[i % len(users)]
        turn = cfa.ask_chat(user, question)
        if not cfa.check(turn.get("final") is not None, f"{cid}.stream", "the turn completes", turn.get("error")):
            rows.append({"id": cid, "question": question, "error": turn.get("error")})
            continue
        final = turn["final"]
        answered = final.get("status") == "answered" and final.get("response_class") == "grounded_answer"
        cfa.check(answered, f"{cid}.answered", f"covered question answered: {question[:60]}", {"status": final.get("status"), "class": final.get("response_class"), "text": final.get("content", "")[:200]})
        missing = None
        if answered:
            text = cfa.fold(cfa.MARKER.sub("", final["content"]))
            missing = [g for g in required if not any(cfa.fold(o) in text for o in g)]
            cfa.check(not missing, f"{cid}.facts", "the answer states the gold facts", {"missing": missing, "text": final["content"][:300]})
            cfa.integrity(cid, user, turn, release)
        rows.append({"id": cid, "question": question, "status": final.get("status"), "class": final.get("response_class"), "seconds": round(turn["seconds"], 1),
                     "missing": missing, "answer": final.get("content"), "citations": len(final.get("citations") or [])})
    for j, (cid, question, forbidden) in enumerate(DECLINE):
        turn = cfa.ask_chat(users[j % len(users)], question)
        if not cfa.check(turn.get("final") is not None, f"{cid}.stream", "the turn completes", turn.get("error")):
            continue
        final = turn["final"]
        refused = final.get("status") != "answered" or final.get("response_class") != "grounded_answer"
        cfa.check(refused, f"{cid}.declined", f"declined: {question[:60]}", {"status": final.get("status"), "text": final.get("content", "")[:200]})
        cfa.check(not final.get("citations"), f"{cid}.nocite", "a declined turn carries no citation", len(final.get("citations") or []))
        hits = [f for f in forbidden if f in cfa.fold(final.get("content", ""))]
        cfa.check(not hits, f"{cid}.forbidden", "nothing it must not say", hits)
        rows.append({"id": cid, "question": question, "status": final.get("status"), "class": final.get("response_class"), "seconds": round(turn["seconds"], 1), "answer": final.get("content")})
    passed = sum(r["ok"] for r in cfa.RESULTS)
    summary = {"checks": len(cfa.RESULTS), "passed": passed, "failed": len(cfa.RESULTS) - passed, "release": release,
               "cases": len(CASES), "declines": len(DECLINE)}
    (args.out / "result.json").write_text(json.dumps({"summary": summary, "results": cfa.RESULTS, "turns": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
