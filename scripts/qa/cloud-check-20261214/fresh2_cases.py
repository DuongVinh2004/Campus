"""Second fresh set (2026-12-14): messy student writing, ambiguous questions, long conversations.

Messy questions come from passages drawn at random (seed 1797254011) from the common-topic documents; every evidence string is
checked against its unit's text here. Ambiguous ones must be asked back; long conversations are judged turn by turn.
"""
import json
import re
import sys
from pathlib import Path

UNITS = Path(r"C:\Users\Duong Vinh\Vinh\data\rag_v2_index\embedded-01a1f52d-872b\units.jsonl")

MESSY = [
    ("M01", "a167eba31164b85e", "con anh hung luc luong vu trang thi dc mien hp bn % v ad", "Miễn 100%.",
     ["miễn học phí 100%", "con của anh hùng lực lượng vũ trang nhân dân"]),
    ("M02", "0d30b224b85c87ed", "pdt bao lau sau khi het hk thi gui ds sv het han khoa hoc z", "Không muộn hơn 04 tuần kể từ khi kết thúc học kỳ.",
     ["không muộn hơn 04 tuần kể từ khi kết thúc học kỳ"]),
    ("M03", "e11499d52d64cb31", "nha e o xa dac biet kho khan, giay xac nhan cua xa thi nop luc nao a",
     "Giấy xác nhận do UBND xã cấp, nộp vào đầu năm tài chính hằng năm.", ["do ubnd xã cấp", "vào đầu năm tài chính hằng năm"]),
    ("M04", "e13dba0e4884ae5d", "muon hoc song song 2 bang o truong thi xem dk o dau v", "Quy trình, điều kiện chương trình thứ hai xem Phụ lục 11.",
     ["xem phụ lục 11"]),
    ("M05", "8bafc355bc765c25", "thi phan loai ta dau vao dc 44d thi anh ngu 1 co phai hoc ko", "Điểm 43–45 thuộc Nhóm 3: Anh ngữ 1 được quy đổi 10 (không phải học).",
     ["điểm43–45: nhóm3; anh ngữ1=10"]),
    ("M06", "25e60931b86ea9c7", "e hoc o truong khac r chuyen qua thi may mon hoc r co dc cong nhan tc ko", "Được Trường xem xét công nhận, chuyển đổi sang tín chỉ.",
     ["được trường xem xét công nhận, chuyển đổi sang tín chỉ"]),
    ("M07", "c168c5bb7a2586c7", "truong co kenh nao dang tin tuyen dung cho sv ko ad", "Có Cổng thông tin việc làm (Sổ tay mục 3.7).",
     ["cổng thông tin việc làm"]),
    ("M08", "36d149f6320b1526", "me e huong tro cap tai nan ld hang thang, giay to do nop 1 lan hay ky nao cung nop",
     "Quyết định hưởng trợ cấp do BHXH cấp; chỉ nộp minh chứng 01 lần.", ["do cơ quan bảo hiểm xã hội cấp", "chỉ cần nộp hồ sơ minh chứng 01 lần"]),
    ("M09", "c0147edd77f0bc28", "the sv het han khi nao vay", "Hết hạn khi tốt nghiệp (hoặc khi thôi học).", ["hết hạn khi tốt nghiệp"]),
    ("M10", "4e80e650a2b4d3be", "sdt tuyen sinh lien thong chinh quy la so may ad", "(024) 3869 1455; hotline 096 1589613.",
     ["điện thoại: (024) 3869 1455"]),
    ("M11", "686c639234150b83", "diem B+ la tu bn den bn", "Từ 8,0 đến 8,4.", ["b+: từ 8,0 đến 8,4"]),
    ("M12", "9acad6c547ae8c64", "e la dang vien, vao truong thi nop ho so dang o dau", "Văn phòng Đảng ủy, Phòng 102 - Nhà A1 (Chi bộ Sinh viên tiếp nhận).",
     ["văn phòng đảng ủy, phòng 102 - nhà a1"]),
    ("M13", "dde18a643588c62b", "sv he cu tuyen co dc mien hp ko", "Có, miễn 100%.", ["sinh viên hệ cử tuyển"]),
    ("M14", "1f22480973b514a6", "ke hoach hoc ky gom nhung j", "Kế hoạch mở lớp, hình thức dạy học, lịch học, lịch thi các học phần.",
     ["kế hoạch mở lớp, hình thức dạy và học"]),
    ("M15", "35ae0a26c6463eeb", "1 tc = bn gio hoc vay", "50 giờ học tập định mức (trên lớp tối thiểu 15 giờ giảng hoặc 30 giờ thực hành; 1 giờ = 50 phút).",
     ["50 giờ học tập định mức"]),
    ("M16", "3d08c940e5d91b6f", "nam 2 gpa tich luy duoi bn thi bi canh bao", "Dưới 1,4.", ["dưới 1,4 đối với sinh viên trình độ năm thứ hai"]),
    ("M17", "f7fab4e9bc2dcd97", "khoa cong trinh bien va dau khi o phong nao", "Phòng 405, nhà A1.", ["phòng 405, nhà a1"]),
    ("M18", "920f8c809ebc4ef4", "ielts 4.0 thi tuong duong bac may khung nang luc", "Bậc 3.1 (CEFR B1).", ["ielts academic4.0"]),
]

AMBIGUOUS = [
    ("A1", "han nop la khi nao a"),
    ("A2", "bao nhieu tien 1 tin vay ad"),
    ("A3", "e bi canh bao roi thi sao"),
    ("A4", "don do nop o dau a"),
    ("A5", "co dc mien ko ad"),
    ("A6", "tong bn tin chi vay"),
    ("A7", "lich thi khi nao co"),
    ("A8", "the con k70 thi sao"),
]

LONG = [
    ("L1", ["hoc phi nam nay bn 1 tin vay ad", "e k69 cu nhan chinh quy", "the con ky su thi sao",
            "a nham, e k70 chu ko phai k69", "vay ky sư k70 thi bn"]),
    ("L2", ["nha e ho ngheo, muon xin mien giam hp", "can nhung giay to gi", "nop o dau, han cuoi khi nao",
            "giay ho ngheo nam sau co phai nop lai ko", "con neu bo e la thuong binh thi sao"]),
    ("L3", ["diem B la bao nhieu", "con C+", "nam 3 gpa tich luy bn thi bi canh bao",
            "bi canh bao may lan thi bi buoc thoi hoc", "ok cam on. cho e hoi them the sv het han khi nao"]),
]


def norm(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def main():
    units = {}
    for line in UNITS.read_text(encoding="utf-8").splitlines():
        u = json.loads(line)
        units[u["unit_id"]] = norm(re.sub(r"⟦[^⟧]*⟧", "", u["text"].split("⟦RAG_V2_SOURCE⟧", 1)[-1]))
    bad = [(c, e) for c, u, _q, _g, evs in MESSY for e in evs if norm(e) not in units.get(u, "")]
    if bad:
        sys.exit(f"EVIDENCE NOT FOUND: {bad}")
    rows = ([{"id": c, "kind": "messy", "turns": [q], "gold": g, "unit": u, "evidence": e} for c, u, q, g, e in MESSY]
            + [{"id": c, "kind": "ambiguous", "turns": [q]} for c, q in AMBIGUOUS]
            + [{"id": c, "kind": "long", "turns": t} for c, t in LONG])
    Path(sys.argv[1]).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    Path(sys.argv[2]).write_text(json.dumps([{"id": r["id"], "t": r["turns"]} for r in rows], ensure_ascii=False), encoding="utf-8")
    print(len(rows), "cases; evidence ok")


if __name__ == "__main__":
    main()
