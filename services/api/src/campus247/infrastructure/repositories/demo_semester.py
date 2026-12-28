"""The simulated school year 2026-2027 (HK1 and HK2): the one catalog every local feature reads.

Courses, class sections, the lecturer of each section, the weekly timetable of each term, exams and rooms are defined
here and nowhere else. The timetable (schedule page, room occupancy), the learning area (one class section = one
learning offering with the same lecturer and students), the accounts (students, lecturers) and the demo seeds all come
from this module, so what one page shows agrees with the others. The same classes (cohorts) study both terms; each
term has its own courses. Everything is invented for demos and tests: it is not HUCE data. Generation is deterministic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from functools import cache

BATCH = "DEMO-2026HK1-01"
ICT = timezone(timedelta(hours=7))
# HK1, the first term. These names keep meaning HK1: the learning area holds HK1's offerings (seed_demo_learning.py).
SEMESTER_START = date(2026, 9, 7)  # Monday of week 1
WEEKS = 15
TERM_NAME = "Học kỳ 1 năm học 2026–2027"
TERM_START, TERM_END = date(2026, 9, 7), date(2027, 1, 24)

PERIODS = {1: (time(7, 0), time(9, 25)), 2: (time(9, 35), time(11, 55)),
           3: (time(13, 0), time(15, 25)), 4: (time(15, 35), time(17, 55))}

FACULTIES = {
    "CNTT": "Khoa Công nghệ thông tin",
    "XD": "Khoa Xây dựng Dân dụng và Công nghiệp",
    "KT": "Khoa Kiến trúc và Quy hoạch",
    "KX": "Khoa Kinh tế và Quản lý xây dựng",
}

# Faculty code -> the field its simulated programme is named after; the programme has the code of its faculty.
FIELDS = {"CNTT": "Công nghệ thông tin", "XD": "Kỹ thuật xây dựng", "KT": "Kiến trúc", "KX": "Kinh tế xây dựng"}

# Course code -> (name, credits)
COURSES = {
    "IT3090": ("Cơ sở dữ liệu", 3), "IT3080": ("Mạng máy tính", 3), "IT3120": ("Trí tuệ nhân tạo", 3),
    "IT3150": ("Kỹ thuật phần mềm", 3), "MI2020": ("Xác suất thống kê", 3), "EN2010": ("Tiếng Anh chuyên ngành", 2),
    "XD3010": ("Sức bền vật liệu", 3), "XD3020": ("Cơ học kết cấu", 3), "XD3030": ("Kết cấu bê tông cốt thép", 3),
    "XD3040": ("Vật liệu xây dựng", 2), "KT3010": ("Lịch sử kiến trúc", 2), "KT3020": ("Cấu tạo kiến trúc", 3),
    "KT3030": ("Đồ án kiến trúc nhà ở", 4), "KT3040": ("Vẽ ghi kiến trúc", 2), "MI2010": ("Hình học họa hình", 2),
    "KX3010": ("Kinh tế xây dựng", 3), "KX3020": ("Dự toán công trình", 3), "KX3030": ("Quản lý dự án xây dựng", 3),
    "KX3040": ("Pháp luật xây dựng", 2),
    # HK2
    "IT3160": ("Hệ điều hành", 3), "IT3170": ("Phát triển ứng dụng web", 3), "IT3180": ("Học máy", 3),
    "IT3190": ("An toàn thông tin", 3), "MI2030": ("Toán rời rạc", 3), "EN2020": ("Tiếng Anh chuyên ngành 2", 2),
    "XD3050": ("Cơ học đất", 3), "XD3060": ("Nền và móng", 3), "XD3070": ("Kết cấu thép", 3),
    "XD3080": ("Kỹ thuật thi công", 3), "MI2040": ("Phương pháp tính", 2),
    "KT3050": ("Kiến trúc công trình công cộng", 3), "KT3060": ("Đồ án kiến trúc công cộng", 4),
    "KT3070": ("Quy hoạch đô thị", 3), "KT3080": ("Vật lý kiến trúc", 2), "KT3090": ("Mỹ thuật kiến trúc", 2),
    "KX3050": ("Kinh tế đầu tư xây dựng", 3), "KX3060": ("Đấu thầu xây dựng", 3), "KX3070": ("Định mức kỹ thuật xây dựng", 2),
    "KX3080": ("Kế toán doanh nghiệp xây dựng", 3),
}

# Lecturers (schedule + learning). key -> (display name, faculty)
LECTURERS = {
    "gv01": ("TS. Lê Minh Châu", "CNTT"), "gv02": ("ThS. Trần Quang Huy", "CNTT"), "gv03": ("TS. Phạm Thu Hà", "CNTT"),
    "gv04": ("PGS.TS. Nguyễn Văn Khải", "XD"), "gv05": ("TS. Hoàng Thị Lan", "KT"), "gv06": ("TS. Vũ Đức Thành", "KX"),
}
OTHER_INSTRUCTORS = {
    "IT3150": "ThS. Đỗ Anh Tuấn", "MI2020": "TS. Vũ Hồng Nhung", "EN2010": "ThS. Ngô Lan Phương",
    "XD3020": "TS. Bùi Văn Tiến", "XD3040": "ThS. Đinh Thị Hương", "KT3010": "PGS.TS. Lương Minh Đức",
    "KT3030": "ThS. KTS. Mai Thanh Tùng", "KT3040": "ThS. KTS. Phan Ngọc Ánh", "MI2010": "ThS. Lại Thị Thu",
    "KX3010": "TS. Đào Quang Vinh", "KX3020": "ThS. Tạ Thị Mai", "KX3040": "ThS. Kiều Văn Sơn",
    # HK2: the same people teach other courses, so the term needs no new lecturer account
    "IT3170": "ThS. Đỗ Anh Tuấn", "MI2030": "TS. Vũ Hồng Nhung", "EN2020": "ThS. Ngô Lan Phương",
    "XD3050": "TS. Bùi Văn Tiến", "XD3080": "ThS. Đinh Thị Hương", "MI2040": "ThS. Lại Thị Thu",
    "KT3060": "ThS. KTS. Mai Thanh Tùng", "KT3070": "PGS.TS. Lương Minh Đức", "KT3090": "ThS. KTS. Phan Ngọc Ánh",
    "KX3050": "TS. Đào Quang Vinh", "KX3070": "ThS. Tạ Thị Mai", "KX3080": "ThS. Kiều Văn Sơn",
}
COURSE_LECTURER = {"IT3090": "gv01", "IT3080": "gv02", "IT3120": "gv03", "XD3010": "gv04", "XD3030": "gv04",
                   "KT3020": "gv05", "KX3030": "gv06",
                   "IT3190": "gv01", "IT3160": "gv02", "IT3180": "gv03", "XD3060": "gv04", "XD3070": "gv04",
                   "KT3050": "gv05", "KT3080": "gv05", "KX3060": "gv06"}


def instructor(code: str) -> str:
    return LECTURERS[COURSE_LECTURER[code]][0] if code in COURSE_LECTURER else OTHER_INSTRUCTORS[code]


# Class -> weekly slots (weekday 0=Mon, period, course, room). Rooms do not clash across classes.
CLASSES = {
    "66IT1": ("CNTT", [(0, 1, "IT3080", "H3-301"), (1, 1, "IT3090", "H3-204"), (1, 3, "MI2020", "A2-402"),
                       (2, 1, "IT3090", "L2-01"), (2, 3, "IT3120", "H3-301"), (3, 1, "IT3150", "H5-102"),
                       (4, 2, "EN2010", "A1-205")]),
    "66IT2": ("CNTT", [(0, 2, "IT3090", "H3-204"), (1, 2, "IT3080", "H3-301"), (2, 2, "IT3090", "L2-02"),
                       (3, 3, "MI2020", "A2-402"), (3, 2, "IT3150", "H5-103"), (4, 1, "EN2010", "A1-206"),
                       (4, 3, "IT3120", "H3-302")]),
    "66XD1": ("XD", [(0, 1, "XD3010", "H1-301"), (0, 3, "XD3030", "H6-201"), (1, 1, "XD3020", "H6-202"),
                     (2, 2, "MI2020", "A2-401"), (3, 1, "XD3040", "TN-01"), (3, 3, "XD3010", "H6-203"),
                     (4, 2, "EN2010", "A1-204")]),
    "66XD2": ("XD", [(0, 2, "XD3020", "H6-201"), (1, 3, "XD3010", "H1-301"), (2, 1, "MI2020", "A2-403"),
                     (2, 3, "XD3030", "H6-202"), (3, 2, "XD3040", "TN-01"), (4, 1, "EN2010", "A1-203"),
                     (4, 3, "XD3010", "H6-203")]),
    "66KT1": ("KT", [(0, 1, "KT3020", "H4-301"), (0, 3, "KT3030", "XK-01"), (1, 1, "KT3010", "H4-302"),
                     (2, 1, "MI2010", "H4-303"), (2, 3, "KT3030", "XK-01"), (3, 2, "KT3040", "XK-02"),
                     (4, 2, "EN2010", "A1-202")]),
    "66KT2": ("KT", [(0, 2, "KT3010", "H4-302"), (1, 2, "KT3020", "H4-301"), (1, 3, "KT3030", "XK-02"),
                     (2, 2, "MI2010", "H4-303"), (3, 3, "KT3040", "XK-01"), (4, 1, "EN2010", "A1-201"),
                     (4, 3, "KT3030", "XK-02")]),
    "66KX1": ("KX", [(0, 1, "KX3010", "H5-101"), (1, 1, "KX3020", "L2-03"), (1, 3, "KX3030", "H5-102"),
                     (2, 2, "MI2020", "A2-402"), (3, 1, "KX3040", "H5-103"), (3, 3, "KX3030", "H5-101"),
                     (4, 2, "EN2010", "A1-203")]),
    "66KX2": ("KX", [(0, 2, "KX3020", "L2-03"), (1, 2, "KX3010", "H5-101"), (2, 1, "KX3030", "H5-102"),
                     (2, 3, "MI2020", "A2-401"), (3, 2, "KX3040", "H5-201"), (4, 1, "EN2010", "A1-202"),
                     (4, 3, "KX3030", "H5-101")]),
}
STUDENTS_PER_CLASS = 5

# HK2: class -> weekly slots (weekday 0=Mon, period, course, room); the faculty of a class is the one in CLASSES.
CLASSES_HK2 = {
    "66IT1": [(0, 1, "IT3160", "H3-301"), (0, 3, "MI2030", "A2-402"), (1, 1, "IT3170", "L2-01"), (2, 2, "IT3180", "H3-302"),
              (3, 1, "IT3190", "H3-204"), (3, 3, "IT3170", "H3-301"), (4, 2, "EN2020", "A1-205")],
    "66IT2": [(0, 2, "IT3160", "H3-301"), (1, 3, "MI2030", "A2-402"), (1, 2, "IT3170", "L2-02"), (2, 1, "IT3190", "H3-204"),
              (2, 3, "IT3180", "H3-302"), (4, 3, "IT3170", "H3-301"), (4, 1, "EN2020", "A1-206")],
    "66XD1": [(0, 1, "XD3060", "H6-201"), (0, 3, "XD3050", "H1-301"), (1, 2, "MI2040", "A2-401"), (2, 1, "XD3070", "H6-202"),
              (2, 3, "XD3050", "TN-03"), (3, 2, "XD3080", "H6-203"), (4, 2, "EN2020", "A1-204")],
    "66XD2": [(0, 2, "XD3060", "H6-201"), (1, 1, "XD3050", "H1-301"), (1, 3, "XD3070", "H6-202"), (2, 2, "MI2040", "A2-403"),
              (3, 1, "XD3050", "TN-03"), (3, 3, "XD3080", "H6-203"), (4, 1, "EN2020", "A1-203")],
    "66KT1": [(0, 1, "KT3050", "H4-301"), (0, 3, "KT3060", "XK-01"), (1, 1, "KT3070", "H4-302"), (2, 2, "KT3080", "H4-303"),
              (2, 3, "KT3060", "XK-01"), (3, 2, "KT3090", "XK-02"), (4, 2, "EN2020", "A1-202")],
    "66KT2": [(0, 2, "KT3050", "H4-301"), (1, 2, "KT3070", "H4-302"), (1, 3, "KT3060", "XK-02"), (2, 1, "KT3080", "H4-303"),
              (3, 3, "KT3090", "XK-01"), (4, 1, "EN2020", "A1-201"), (4, 3, "KT3060", "XK-02")],
    "66KX1": [(0, 1, "KX3050", "H5-101"), (1, 1, "KX3060", "H5-102"), (1, 3, "KX3070", "L2-03"), (2, 1, "MI2040", "A2-402"),
              (3, 1, "KX3080", "H5-103"), (3, 3, "KX3060", "H5-101"), (4, 2, "EN2020", "A1-203")],
    "66KX2": [(0, 2, "KX3060", "H5-102"), (1, 2, "KX3050", "H5-101"), (2, 1, "KX3070", "L2-03"), (2, 3, "MI2040", "A2-401"),
              (3, 2, "KX3080", "H5-201"), (4, 1, "EN2020", "A1-202"), (4, 3, "KX3060", "H5-101")],
}


@dataclass(frozen=True, eq=False)  # compared by identity, so that a term can be a cache key
class Term:
    """One term of the school year: the weekly slots of every class for `weeks` teaching weeks from `start` (a Monday),
    then the exam weeks up to `end`, the term's last day. A course belongs to one term; its exams are in EXAMS. No lesson
    takes place on `days_off`, the public holidays of config/ops/business-calendar.json inside the term (a unit test
    keeps the two equal); every lesson of a day in `notes` carries that note."""
    code: str
    name: str
    start: date
    weeks: int
    end: date
    slots: dict[str, list[tuple[int, int, str, str]]]
    days_off: dict[date, str] = field(default_factory=dict)
    notes: dict[date, str] = field(default_factory=dict)

    @property
    def last_teaching_day(self) -> date:
        return self.start + timedelta(weeks=self.weeks) - timedelta(days=1)

    def courses(self) -> set[str]:
        return {code for slots in self.slots.values() for _, _, code, _ in slots}


HK1 = Term("HK1", TERM_NAME, SEMESTER_START, WEEKS, TERM_END, {c: slots for c, (_, slots) in CLASSES.items()},
           days_off={date(2027, 1, 1): "Tết Dương lịch"},
           notes={date(2026, 11, 20): "Nghỉ học bù ngày lễ, lịch học bù do giảng viên thông báo."})
# HK2 starts on the first Monday after HK1 ends (24/01/2027) and after Tết (04-10/02/2027 in the business calendar).
HK2 = Term("HK2", "Học kỳ 2 năm học 2026–2027", date(2027, 2, 15), 15, date(2027, 6, 27), CLASSES_HK2,
           days_off={date(2027, 4, 16): "Giỗ Tổ Hùng Vương", date(2027, 4, 30): "Ngày Chiến thắng",
                     date(2027, 5, 1): "Ngày Quốc tế Lao động", date(2027, 5, 3): "Nghỉ bù Ngày Quốc tế Lao động"})
TERMS = (HK1, HK2)

# Exams: course -> (midterm date or None, final date). The sitting, room and note are chosen in timetable().
EXAMS = {
    "IT3090": (date(2026, 10, 24), date(2027, 1, 5)), "IT3080": (date(2026, 10, 17), date(2027, 1, 9)),
    "IT3120": (None, date(2027, 1, 7)), "IT3150": (None, date(2027, 1, 12)), "MI2020": (date(2026, 10, 31), date(2027, 1, 6)),
    "EN2010": (None, date(2027, 1, 14)), "XD3010": (date(2026, 10, 22), date(2027, 1, 8)), "XD3020": (None, date(2027, 1, 11)),
    "XD3030": (date(2026, 10, 29), date(2027, 1, 13)), "XD3040": (None, date(2027, 1, 15)), "KT3010": (None, date(2027, 1, 7)),
    "KT3020": (date(2026, 10, 23), date(2027, 1, 12)), "KT3030": (None, date(2027, 1, 16)), "KT3040": (None, date(2027, 1, 9)),
    "MI2010": (None, date(2027, 1, 5)), "KX3010": (None, date(2027, 1, 8)), "KX3020": (date(2026, 10, 28), date(2027, 1, 11)),
    "KX3030": (date(2026, 10, 21), date(2027, 1, 13)), "KX3040": (None, date(2027, 1, 14)),
    # HK2: midterms in weeks 8-9 (around 16/04, a day off), finals 07-19/06/2027 after a week of revision
    "IT3160": (date(2027, 4, 8), date(2027, 6, 8)), "IT3170": (None, date(2027, 6, 10)), "IT3180": (None, date(2027, 6, 14)),
    "IT3190": (date(2027, 4, 13), date(2027, 6, 16)), "MI2030": (date(2027, 4, 10), date(2027, 6, 9)),
    "EN2020": (None, date(2027, 6, 18)), "XD3050": (date(2027, 4, 7), date(2027, 6, 7)), "XD3060": (date(2027, 4, 14), date(2027, 6, 11)),
    "XD3070": (None, date(2027, 6, 15)), "XD3080": (None, date(2027, 6, 17)), "MI2040": (date(2027, 4, 9), date(2027, 6, 12)),
    "KT3050": (date(2027, 4, 12), date(2027, 6, 8)), "KT3060": (None, date(2027, 6, 19)), "KT3070": (None, date(2027, 6, 10)),
    "KT3080": (None, date(2027, 6, 14)), "KT3090": (None, date(2027, 6, 16)), "KX3050": (date(2027, 4, 15), date(2027, 6, 9)),
    "KX3060": (date(2027, 4, 6), date(2027, 6, 11)), "KX3070": (None, date(2027, 6, 15)), "KX3080": (date(2027, 4, 17), date(2027, 6, 17)),
}
EXAM_ROOMS = ["H3-204", "H3-301", "A2-402", "H6-201", "H4-301", "H5-101", "A2-401"]
EXAM_NOTES = ["Có mặt trước giờ thi 15 phút, mang theo thẻ sinh viên.", "Thi viết, không dùng tài liệu.",
              "Được dùng một tờ tài liệu A4 viết tay.", "Mang máy tính cầm tay không có chức năng lưu trữ văn bản."]

# Extra rooms on top of the 34 already seeded by campus_ops_seed.
EXTRA_ROOMS = (
    [(f"H4-{n}", f"Phòng {n} - Giảng đường H4", "Giảng đường H4", n // 100, 60, "lecture", ["WIFI", "MAY_CHIEU", "DIEU_HOA"])
     for n in (201, 202, 301, 302, 303)]
    + [(f"H6-{n}", f"Phòng {n} - Giảng đường H6", "Giảng đường H6", n // 100, 90, "lecture", ["WIFI", "MAY_CHIEU", "MICRO", "DIEU_HOA"])
       for n in (201, 202, 203, 301, 302)]
    + [(f"H5-{n}", f"Phòng {n} - Giảng đường H5", "Giảng đường H5", 2, 45, "lecture", ["WIFI", "MAY_CHIEU"]) for n in (201, 202)]
    + [("TN-01", "Phòng thí nghiệm Vật liệu xây dựng", "Trung tâm thí nghiệm", 1, 30, "lab", ["MAY_THI_NGHIEM", "DIEU_HOA"]),
       ("TN-02", "Phòng thí nghiệm Kết cấu", "Trung tâm thí nghiệm", 1, 30, "lab", ["MAY_THI_NGHIEM"]),
       ("TN-03", "Phòng thí nghiệm Cơ học đất", "Trung tâm thí nghiệm", 2, 25, "lab", ["MAY_THI_NGHIEM", "DIEU_HOA"]),
       ("XK-01", "Xưởng đồ án Kiến trúc 01", "Nhà xưởng Kiến trúc", 1, 40, "studio", ["BAN_VE", "WIFI", "DIEU_HOA"]),
       ("XK-02", "Xưởng đồ án Kiến trúc 02", "Nhà xưởng Kiến trúc", 1, 40, "studio", ["BAN_VE", "WIFI"]),
       ("XK-03", "Xưởng mô hình Kiến trúc", "Nhà xưởng Kiến trúc", 2, 20, "studio", ["MAY_CAT_LASER", "WIFI"], "MAINTENANCE"),
       ("L2-05", "Phòng máy tính L2-05", "Nhà thực hành L2", 2, 40, "lab", ["MAY_TINH", "WIFI", "MAY_CHIEU", "DIEU_HOA"]),
       ("L2-06", "Phòng máy tính L2-06", "Nhà thực hành L2", 2, 40, "lab", ["MAY_TINH", "WIFI", "MAY_CHIEU", "DIEU_HOA"]),
       ("TV-04", "Phòng học nhóm Thư viện 04", "Thư viện", 3, 8, "study", ["WIFI", "BANG_TRANG"]),
       ("TV-05", "Phòng học nhóm Thư viện 05", "Thư viện", 3, 8, "study", ["WIFI", "BANG_TRANG", "MAN_HINH"]),
       ("TV-06", "Phòng đọc yên tĩnh Thư viện", "Thư viện", 3, 30, "study", ["WIFI"]),
       ("A1-M03", "Phòng họp nhóm A1-M03", "Nhà A1", 1, 12, "meeting", ["WIFI", "MAN_HINH", "DIEU_HOA"]),
       ("A1-M04", "Phòng họp nhóm A1-M04", "Nhà A1", 1, 16, "meeting", ["WIFI", "MAN_HINH", "DIEU_HOA"]),
       ("CLB-01", "Phòng sinh hoạt câu lạc bộ 01", "Nhà sinh viên", 1, 30, "meeting", ["WIFI", "LOA"]),
       ("CLB-02", "Phòng sinh hoạt câu lạc bộ 02", "Nhà sinh viên", 1, 30, "meeting", ["WIFI", "LOA", "MAY_CHIEU"]),
       ("HT-A2", "Hội trường A2", "Nhà A2", 1, 250, "hall", ["MAY_CHIEU", "MICRO", "SAN_KHAU", "DIEU_HOA"])]
)

# A course taught to several classes at the same hour needs one lecturer per section; these sections are not taught by
# the course's default lecturer (instructor() above). check_instructor_clashes() proves nobody teaches two rooms at once.
SECTION_INSTRUCTORS = {
    ("MI2020", "66IT1"): "TS. Phạm Thu Hà", ("MI2020", "66KX1"): "TS. Phạm Thu Hà",
    ("EN2010", "66XD1"): "ThS. Nguyễn Thu Trang", ("EN2010", "66XD2"): "ThS. Nguyễn Thu Trang",
    ("EN2010", "66KT1"): "ThS. Hoàng Minh Anh", ("EN2010", "66KT2"): "ThS. Hoàng Minh Anh",
    ("EN2010", "66KX1"): "ThS. Trịnh Hải Yến", ("EN2010", "66KX2"): "ThS. Trịnh Hải Yến",
    ("EN2020", "66XD1"): "ThS. Nguyễn Thu Trang", ("EN2020", "66XD2"): "ThS. Nguyễn Thu Trang",
    ("EN2020", "66KT1"): "ThS. Hoàng Minh Anh", ("EN2020", "66KT2"): "ThS. Hoàng Minh Anh",
    ("EN2020", "66KX1"): "ThS. Trịnh Hải Yến", ("EN2020", "66KX2"): "ThS. Trịnh Hải Yến",
}


def section_instructor(code: str, class_code: str) -> str:
    """The lecturer of one class section: the same name the timetable, the learning area and the accounts use."""
    return SECTION_INSTRUCTORS.get((code, class_code)) or instructor(code)


def sections(term: Term | None = None) -> list[tuple[str, str, str]]:
    """Every class section of one term, or of every term in order (HK1 first): (class, course, lecturer), stable order."""
    seen: list = []
    for current in (term,) if term else TERMS:
        for class_code, slots in current.slots.items():
            for _, _, code, _ in slots:
                if (class_code, code) not in {(c, k) for c, k, _ in seen}:
                    seen.append((class_code, code, section_instructor(code, class_code)))
    return seen


def instructors() -> list[dict]:
    """One account per lecturer of the school year. The six named lecturers keep their usernames gv.demo01-06 (their
    learning data already exists); the others follow in order of first section, HK1 before HK2, so a later term only
    appends accounts and never renames one. Faculty = faculty of the first class."""
    named = {name: key for key, (name, _) in LECTURERS.items()}
    order = [LECTURERS[key][0] for key in LECTURERS]
    for class_code, code, name in sections():
        if name not in order:
            order.append(name)
    first_class: dict = {}
    for class_code, code, name in sections():
        first_class.setdefault(name, class_code)
    people = []
    for n, name in enumerate(order, start=1):
        faculty = LECTURERS[named[name]][1] if name in named else CLASSES[first_class[name]][0]
        people.append({"username": f"gv.demo{n:02d}", "display_name": name, "faculty": faculty,
                       "staff_code": f"SIM-GV-{n:03d}"})
    return people


def lecturer_timetable(name: str) -> list[dict]:
    """The classes one lecturer teaches, from the same rows the students get (exams are the students' own)."""
    rows = []
    for class_code in CLASSES:
        for row in timetable(class_code):
            if row["kind"] == "CLASS" and row["instructor"] == name:
                rows.append({**row, "course_name": f"{row['course_name']} — lớp {class_code}"})
    return sorted(rows, key=lambda r: r["starts_at"])


def check_instructor_clashes() -> None:
    """In every term, nobody teaches two sections at the same hour; raises with the first clash found."""
    for term in TERMS:
        seen: dict = {}
        for class_code, slots in term.slots.items():
            for weekday, period, code, room in slots:
                key = (section_instructor(code, class_code), weekday, period)
                if key in seen and seen[key] != (code, room):
                    raise ValueError(f"{term.code} lecturer clash {key}: {seen[key]} and {(code, class_code, room)}")
                seen[key] = (code, room)


def check_room_clashes() -> None:
    """In every term, no room holds two classes at the same hour, nor an exam beside a lesson or another course's exam;
    raises with the first clash found. Classes sitting the same exam may share its room."""
    for term in TERMS:
        seen: dict = {}
        for class_code, slots in term.slots.items():
            for weekday, period, _, room in slots:
                key = (weekday, period, room)
                if key in seen:
                    raise ValueError(f"{term.code} room clash {key}: {seen[key]} and {class_code}")
                seen[key] = class_code
        rows = [row for class_code in term.slots for row in timetable(class_code, term)]
        for exam in (row for row in rows if row["kind"] == "EXAM"):
            clash = next((row for row in rows if row["location"] == exam["location"] and _clash(row, exam)), None)
            if clash:
                raise ValueError(f"{term.code} exam room clash in {exam['location']}: {exam['course_name']} and {clash['course_name']}")


def utc(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=ICT).astimezone(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def term_of(day: date) -> Term | None:
    """The term whose span (first teaching day to last day) holds this date, if any."""
    return next((term for term in TERMS if term.start <= day <= term.end), None)


def timetable(class_code: str, term: Term | None = None) -> list[dict]:
    """One class's ops_schedule rows (without owner) for one term, or for every term in order: the weekly lessons of
    the teaching weeks except days off, then each course's midterm and final exams."""
    if term is None:
        return [row for current in TERMS for row in timetable(class_code, current)]
    rooms = _exam_rooms(term)
    return [row | {"location": rooms[class_code, row["course_name"]]} if row["kind"] == "EXAM" else row for row in _class_rows(term, class_code)]


def _class_rows(term: Term, class_code: str) -> list[dict]:
    """The rows of timetable(), each exam still in the first room it would take."""
    slots = term.slots[class_code]
    rows = []
    for week in range(term.weeks):
        for weekday, period, code, room in slots:
            day = term.start + timedelta(weeks=week, days=weekday)
            if day in term.days_off:
                continue
            start, end = PERIODS[period]
            rows.append({"kind": "CLASS", "course_code": code, "course_name": COURSES[code][0],
                         "starts_at": iso(utc(day, start)), "ends_at": iso(utc(day, end)), "location": room,
                         "instructor": section_instructor(code, class_code), "note": term.notes.get(day, "")})
    courses = sorted({code for _, _, code, _ in slots})
    for n, code in enumerate(courses):
        midterm, final = EXAMS[code]
        room = EXAM_ROOMS[(n + len(class_code)) % len(EXAM_ROOMS)]
        preferred = time(7, 30) if n % 2 == 0 else time(13, 30)
        for day, label in ((midterm, "Thi giữa kỳ"), (final, "Thi cuối kỳ")):
            if day is None:
                continue
            # An exam never sits on top of the class's own lessons or another exam that day (the 2026-12-15 audit found
            # 43 clashes such as an exam at 07:30 during a 07:00-09:25 class): take the first free sitting.
            start, end = _free_sitting(rows, day, preferred)
            rows.append({"kind": "EXAM", "course_code": code, "course_name": f"{label} — {COURSES[code][0]}",
                         "starts_at": iso(utc(day, start)), "ends_at": iso(utc(day, end)),
                         "location": room, "instructor": section_instructor(code, class_code),
                         "note": EXAM_NOTES[(n + day.day) % len(EXAM_NOTES)]})
    return rows


def _clash(one: dict, other: dict) -> bool:
    """At the same time and not the same exam: two different events that cannot share a room."""
    return (one["starts_at"] < other["ends_at"] and other["starts_at"] < one["ends_at"]
            and (one["kind"], one["course_name"]) != (other["kind"], other["course_name"]))


@cache
def _exam_rooms(term: Term) -> dict[tuple[str, str], str]:
    """(class, exam) -> room. An exam whose first room holds a lesson of any class or another course's exam at that time takes
    the next free one (the 2026-12-22 review found six such pairs); every other exam stays where it was."""
    rows = {class_code: _class_rows(term, class_code) for class_code in term.slots}
    held = [row for own in rows.values() for row in own if row["kind"] == "CLASS"]
    rooms = {}
    for class_code, own in rows.items():
        for exam in (row for row in own if row["kind"] == "EXAM"):
            first = EXAM_ROOMS.index(exam["location"])
            busy = {row["location"] for row in held if _clash(row, exam)}
            room = next((r for r in EXAM_ROOMS[first:] + EXAM_ROOMS[:first] if r not in busy), None)
            if room is None:
                raise ValueError(f"no free exam room for {exam['course_name']} of {class_code}")
            rooms[class_code, exam["course_name"]] = room
            held.append(exam | {"location": room})
    return rooms


EXAM_SITTINGS = (time(7, 30), time(9, 45), time(13, 30), time(15, 45), time(18, 0))


def _free_sitting(rows: list[dict], day: date, preferred: time) -> tuple[time, time]:
    taken = [(datetime.fromisoformat(r["starts_at"]), datetime.fromisoformat(r["ends_at"])) for r in rows
             if datetime.fromisoformat(r["starts_at"]).astimezone(ICT).date() == day]
    order = [preferred] + [s for s in EXAM_SITTINGS if s != preferred]
    for start in order:
        begin = utc(day, start)
        finish = begin + timedelta(minutes=90)
        if all(not (begin < e and s < finish) for s, e in taken):
            return start, finish.astimezone(ICT).time()
    raise ValueError(f"no free exam sitting on {day}")
