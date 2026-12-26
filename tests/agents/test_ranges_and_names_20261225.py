"""Ranges of days ("từ … đến …"), the week after next, a school year that is named, and names that marks tell apart.

Found by the acceptance round of 24/12/2026: a range was answered for its first day only, and "có những" was read as "cô Nhung".
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from campus247.application.agents.my_schedule import MySchedule, school_year_of
from campus247.application.agents.time_phrases import find, plain
from campus247.application.agents.timetable import TimetableAnswers

FRI = date(2026, 12, 25)
MON = date(2026, 12, 21)


@pytest.mark.parametrize("today, text, start, end", [
    (FRI, "lịch thi của em từ 05/01 đến 10/01", date(2027, 1, 5), date(2027, 1, 10)),
    (FRI, "lich thi tu 5 den 10/1", date(2027, 1, 5), date(2027, 1, 10)),
    (FRI, "từ ngày 5 đến ngày 10 tháng 1", date(2027, 1, 5), date(2027, 1, 10)),
    (FRI, "05/01-10/01 em thi gì", date(2027, 1, 5), date(2027, 1, 10)),
    (FRI, "từ 28/12 tới hết 05/01", date(2026, 12, 28), date(2027, 1, 5)),
    (FRI, "từ mai đến thứ 3 em học gì", date(2026, 12, 26), date(2026, 12, 29)),
    (FRI, "từ nay đến cuối tuần", FRI, date(2026, 12, 27)),
    (MON, "thứ 2 đến thứ 4 tuần sau em học gì", date(2026, 12, 28), date(2026, 12, 30)),
    (MON, "từ thứ 2 tuần này đến thứ 3 tuần sau", MON, date(2026, 12, 29)),
    (MON, "từ thứ 2 đến thứ 6 em học gì", MON, date(2026, 12, 25)),
    (date(2026, 12, 26), "từ thứ 2 đến thứ 6 em học gì", date(2026, 12, 28), date(2027, 1, 1)),   # that week is over
    (MON, "tuần sau từ thứ 2 đến thứ 4 em học gì", date(2026, 12, 28), date(2026, 12, 30)),      # the week named first
    (MON, "tuần trước từ thứ 2 đến thứ 6", date(2026, 12, 14), date(2026, 12, 18)),
    (FRI, "tuần này từ thứ 2 đến thứ 3 em học gì", MON, date(2026, 12, 22)),
    (FRI, "từ thứ 6 đến thứ 2 em học gì", FRI, date(2026, 12, 28)),
    (FRI, "từ thứ 6 đến thứ 2 tuần sau em học gì", FRI, date(2026, 12, 28)),
    (MON, "thứ 5-6 em học gì", date(2026, 12, 24), date(2026, 12, 25)),
    (FRI, "từ giờ đến hết tháng em thi gì", FRI, date(2026, 12, 31)),
    (FRI, "từ nay đến hết tuần", FRI, date(2026, 12, 27)),
    (FRI, "tuần sau nữa em học gì", date(2027, 1, 4), date(2027, 1, 10)),
    (FRI, "thứ 3 tuần sau nữa em học gì", date(2027, 1, 5), date(2027, 1, 5)),
    (FRI, "2 tuần tới em học gì", FRI, date(2027, 1, 8)),
    (FRI, "hôm nay và ngày mai em học gì", FRI, date(2026, 12, 26)),
    (FRI, "hôm nay, ngày mai và ngày kia em học gì", FRI, date(2026, 12, 27)),
    (FRI, "ngày mai và ngày kia em học gì", date(2026, 12, 26), date(2026, 12, 27)),
    (FRI, "Lịch của em tuần này và tuần sau", MON, date(2027, 1, 3)),
    (FRI, "tuần này, tuần sau em học gì", MON, date(2027, 1, 3)),
    (FRI, "tuần sau với tuần sau nữa em học gì", date(2026, 12, 28), date(2027, 1, 10)),
    (FRI, "tháng này và tháng sau em thi gì", date(2026, 12, 1), date(2027, 1, 31)),
    (FRI, "cuối tuần này em có lịch không", date(2026, 12, 26), date(2026, 12, 27)),
    (FRI, "cuối tuần sau em có lịch không", date(2027, 1, 2), date(2027, 1, 3)),
])
def test_a_range_covers_every_day_from_its_first_to_its_last(today, text, start, end):
    period, _ = find(plain(text), today)
    assert (period.start, period.end) == (start, end)


@pytest.mark.parametrize("text", ["từ nay đến hết học kỳ em thi gì", "từ 30/2 đến 5/3", "từ 10/01 đến 05/01/2027", "từ tháng 1 đến tháng 3 em thi gì",
                                  "từ mai đến 30 em học gì"])
def test_a_range_code_cannot_read_is_left_whole_and_not_answered_for_its_first_day(text):
    assert find(plain(text), FRI) == (None, plain(text))


@pytest.mark.parametrize("text, day", [
    ("mai đến 5 giờ em còn lớp không", date(2026, 12, 26)), ("hôm nay đến 4 giờ chiều em còn tiết nào không", FRI),
    ("thứ 6 đến 5h em còn học không", FRI), ("thứ 2 em học từ 7h đến mấy giờ", date(2026, 12, 28)), ("từ 7h đến 9h thứ 2 em học gì", date(2026, 12, 28)),
    ("thứ 5 đến 2 tiết đầu em học gì", date(2026, 12, 31)), ("từ thư viện đến phòng H3-201 thứ 2", date(2026, 12, 28)),
])
def test_an_hour_or_a_count_after_den_is_not_a_day_of_the_month(text, day):
    period, _ = find(plain(text), FRI)
    assert (period.kind, period.start, period.end) == ("DAY", day, day)


@pytest.mark.parametrize("text", ["mai em đến trường lúc mấy giờ", "thứ 2 em phải tới lớp nào", "sáng mai tới lớp nào"])
def test_going_somewhere_is_not_a_range(text):
    assert find(plain(text), FRI)[0].kind == "DAY"


def test_weekdays_of_a_term_and_a_named_school_year():
    period, _ = find(plain("Học kỳ 2 từ thứ 2 đến thứ 6 em học những môn gì"), FRI)
    assert (period.kind, period.term, period.weekdays) == ("TERM", "HK2", (0, 1, 2, 3, 4))
    period, _ = find(plain("học kỳ 1 năm học 2027-2028 em học gì"), FRI)
    assert (period.term, period.school_year) == ("HK1", 2027)


def test_another_school_years_term_is_never_shown_instead_of_the_one_asked_for():
    def term(code, starts, ends, kind="MAIN"):
        return SimpleNamespace(code=code, starts_on=starts, ends_on=ends, status="PUBLISHED", kind=kind)
    first, second = term("HK1", date(2026, 9, 7), date(2027, 1, 10)), term("HK2", date(2027, 1, 18), date(2027, 6, 20))
    mine = MySchedule(None, now=lambda: datetime(2026, 12, 25, tzinfo=timezone.utc))
    snapshot = SimpleNamespace(terms=[first, second])
    assert [school_year_of(t) for t in (first, second)] == [2026, 2026]
    assert mine._term(snapshot, "HK1", 2026) is first and mine._term(snapshot, "HK2", 2026) is second
    assert mine._term(snapshot, "HK1", 2027) is None and mine._term(snapshot, "HK1") is first


# ------------------------------------------------------------------------------------------------ names
LECTURERS = ("TS. Đỗ Hồng Nhung", "ThS. Trần Quang Huy", "TS. Phạm Thu Hoà")
COURSES = {"IT1": "Học máy", "IT2": "Cơ sở dữ liệu"}


class Store:
    def query(self, sql, args=()):
        return [{"name": "Khoa học máy tính"}, {"name": "Hệ thống thông tin"}] if "trn_curricula" in sql else []


@pytest.fixture
def world():
    sections = [SimpleNamespace(lecturer_name=n, course_code=c, section_code=f"{c}-A") for n, c in zip(LECTURERS, ("IT1", "IT2", "IT2"))]
    snapshot = SimpleNamespace(sections=sections, courses={c: SimpleNamespace(name=n) for c, n in COURSES.items()})
    return TimetableAnswers(SimpleNamespace(store=Store())), snapshot


def lecturers(world, question):
    answers, snapshot = world
    return answers._lecturers(snapshot, plain(question), question)


@pytest.mark.parametrize("question", [
    "Học phần IT3080 có những lớp nào?", "hoc phan IT3080 co nhung lop nao", "Khoa có những cuộc thi nào?", "Có hoà nhập với lớp nào không?",
])
def test_ordinary_words_are_not_a_lecturer(world, question):
    assert lecturers(world, question) == []


@pytest.mark.parametrize("question, name", [
    ("Cô Nhung dạy lớp nào?", LECTURERS[0]), ("co nhung day lop nao", LECTURERS[0]), ("lịch dạy của cô Nhung", LECTURERS[0]),
    ("thầy Huy dạy môn nào", LECTURERS[1]), ("thay giao huy day mon nao", LECTURERS[1]), ("giảng viên Trần Quang Huy dạy lớp nào", LECTURERS[1]),
    ("thay Huy tuan nay day gi", LECTURERS[1]), ("thay huy hom nay day o dau", LECTURERS[1]), ("co hoa thu 2 day lop nao", LECTURERS[2]),
    ("cô Hòa dạy lớp nào", LECTURERS[2]),       # "Hoà" and "Hòa" are one name
])
def test_a_lecturer_is_found_with_or_without_marks(world, question, name):
    assert lecturers(world, question) == [name]


def test_a_course_inside_the_name_of_a_programme_is_not_asked_about(world):
    answers, snapshot = world

    def courses(question):
        return answers._courses(snapshot, plain(question), set(), question)
    assert courses("Ngành Khoa học máy tính có lớp nào học buổi tối không?") == []
    assert courses("Học máy có lớp nào?") == ["IT1"]
    assert courses("Ngành Khoa học máy tính học môn Học máy ở lớp nào?") == ["IT1"]


@pytest.mark.parametrize("question, points", [
    ("học phần này có đồ án không", True), ("có đồ án không", False), ("co do an khong", False), ("cô đó dạy lớp nào", True),
    ("thầy ấy dạy lớp nào", True), ("lớp đó học phòng nào", True), ("lop do hoc phong nao", True),
    ("đợt đăng ký cho các lớp ấy diễn ra khi nào", False),      # more than one thing
])
def test_a_pointer_is_a_pointer_only_as_typed(world, question, points):
    answers, snapshot = world
    answers._last_named = lambda snapshot, kind, history: (kind, "x")
    assert (answers._pointed(snapshot, question, [object()]) is not None) is points


def test_two_days_that_do_not_touch_leave_out_the_one_between():
    period, rest = find(plain("hôm nay và ngày kia em học gì"), FRI)
    assert (period.start, period.end, period.weekdays) == (FRI, date(2026, 12, 27), (4, 6)) and "hôm nay và ngày kia" in period.label and rest == "em hoc gi"


@pytest.mark.parametrize("text", ["cô Mai và thầy Nam dạy môn gì", "bạn Mai với bạn Kia"])
def test_a_person_called_mai_is_not_tomorrow(text):
    assert find(plain(text), FRI)[0] is None
