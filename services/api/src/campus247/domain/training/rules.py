"""The training office's checks (plan §4). Pure functions over plain data; each returns a list of findings.

Every finding names its clause. QĐ 1486 = Quy chế đào tạo trình độ đại học HUCE (06/11/2023); ST = Sổ tay sinh viên
2026–2027. A check with no regulation behind it (physical clashes, capacity) says "—". A preview shows every finding;
a BLOCK finding prevents confirmation. The demo import runs the same checks in report mode (it records, never blocks).

PREREQUISITE_MISSING and PRIOR_MISSING need study results, which come in phase 7: without a grades provider they find
nothing, by design, and say so in their docstrings.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Protocol

from campus247.domain.training.model import (
    BLOCK,
    CLASS_HOUR_MINUTES,
    ICT,
    LIST,
    WARN,
    Course,
    Exam,
    Finding,
    Meeting,
    Occupancy,
    Period,
    Room,
    Round,
    Section,
    Session,
    Term,
    Year,
)

NO_BASIS = "—"
# code -> (default level, clause). The level of SECTION_UNASSIGNED and CREDITS_BELOW_MIN depends on the stage.
RULES: dict[str, tuple[str, str]] = {
    "TERM_WEEKS_TOO_FEW": (BLOCK, "QĐ 1486 Điều 6.2"),
    "TWO_MAIN_TERMS": (BLOCK, "QĐ 1486 Điều 6.2"),
    "SUMMER_TERM_NEEDS_DECISION": (BLOCK, "QĐ 1486 Điều 6.2"),
    "YEAR_PLAN_LATE": (WARN, "QĐ 1486 Điều 6.5"),
    "TIMETABLE_LATE": (WARN, "QĐ 1486 Điều 6.6; ST 2026–2027 (ĐKMH đóng 4 tuần trước học kỳ)"),
    "NOT_SPREAD": (WARN, "QĐ 1486 Điều 6.4"),
    "MEETING_OUTSIDE_TERM": (BLOCK, "QĐ 1486 Điều 6.2"),
    "OUTSIDE_TEACHING_HOURS": (WARN, "QĐ 1486 Điều 4.1b"),
    "CONCENTRATED_LOAD": (BLOCK, "QĐ 1486 Điều 6.4; Điều 3.2a (1 giờ trên lớp = 50 phút)"),
    "SPECIAL_NEEDS_DECISION": (BLOCK, "QĐ 1486 Điều 6.4"),
    "ONLINE_SHARE": (WARN, "QĐ 1486 Điều 8.2b"),
    "ROOM_CLASH": (BLOCK, NO_BASIS),
    "ROOM_TOO_SMALL": (BLOCK, NO_BASIS),
    "ROOM_KIND": (BLOCK, NO_BASIS),
    "ON_DAY_OFF": (BLOCK, NO_BASIS),
    "LECTURER_CLASH": (BLOCK, NO_BASIS),
    "LECTURER_OUTSIDE_DEPARTMENT": (BLOCK, "QĐ 1486 Điều 8.3"),
    "SECTION_UNASSIGNED": (WARN, "QĐ 1486 Điều 8.3; ST tr. 26"),
    "SECTION_FULL": (BLOCK, NO_BASIS),
    "SECTION_NOT_OFFERED": (BLOCK, NO_BASIS),
    "STUDENT_CLASH": (BLOCK, NO_BASIS),
    "DUPLICATE_COURSE": (BLOCK, "QĐ 1486 Điều 7.2"),
    "CREDITS_ABOVE_MAX": (BLOCK, "QĐ 1486 Điều 7.3b"),
    "CREDITS_BELOW_MIN": (WARN, "QĐ 1486 Điều 7.3a"),
    "NOT_REGISTERED": (LIST, "QĐ 1486 Điều 19.5"),
    "TUITION_HOLD": (BLOCK, "QĐ 1486 Điều 19.4"),
    "ROUND_CLOSED": (BLOCK, "QĐ 1486 Điều 7.1; ST tr. 27"),
    "COREQUISITE_MISSING": (BLOCK, "QĐ 1486 Điều 3.2b"),
    "COREQUISITE_DROP": (BLOCK, "QĐ 1486 Điều 3.2b"),
    "PREREQUISITE_MISSING": (BLOCK, "QĐ 1486 Điều 3.2b"),
    "PREREQUISITE_PENDING": (WARN, "QĐ 1486 Điều 3.2b"),
    "PRIOR_MISSING": (BLOCK, "QĐ 1486 Điều 3.2b"),
    "FINAL_OUTSIDE_EXAM_WEEKS": (BLOCK, "QĐ 1486 Điều 6.2"),
    "MIDTERM_OUTSIDE_TERM": (BLOCK, "QĐ 1486 Điều 6.2"),
    "EXAM_STUDENT_CLASH": (BLOCK, NO_BASIS),
    "EXAM_SEATS": (BLOCK, NO_BASIS),
    "CLASS_UNKNOWN": (WARN, NO_BASIS),
    "DEPARTMENT_NAME_TAKEN": (WARN, NO_BASIS),
    "PROGRAM_UNKNOWN": (WARN, NO_BASIS),
    "CURRICULUM_IN_USE": (WARN, NO_BASIS),
    "EXAM_CLASS_CLASH": (WARN, NO_BASIS),
    "ROOM_OUT_OF_SERVICE": (WARN, NO_BASIS),
    "CLASS_GRADED": (BLOCK, NO_BASIS),
    "CLASS_RECORDED": (WARN, NO_BASIS),
}
ROUND_LABELS = {"ENROL": "đăng ký học phần", "WISH_COLLECT": "lấy nguyện vọng", "WISH_ENROL": "đăng ký lớp nguyện vọng",
                "WITHDRAW": "rút bớt học phần"}


TEACHING_FROM, TEACHING_TO = time(6, 30), time(20, 30)  # Điều 4.1b
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")


def year_text(code: str) -> str:
    """2027-2028 as people write it, with an en dash; the code itself keeps its hyphen."""
    return code.replace("-", "–")


def finding(code: str, message: str, ref: str = "", level: str | None = None) -> Finding:
    default, basis = RULES[code]
    return Finding(code, level or default, message, basis, ref)


def _local(moment: datetime) -> str:
    return moment.astimezone(ICT).strftime("%H:%M %d/%m/%Y")


def credits_text(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


# ---------------------------------------------------------------------------------------------------- year and terms
def term_weeks(term: Term) -> list[Finding]:
    """Điều 6.2: a main term has at least 15 teaching weeks and 3 exam weeks; the summer term at least 5 and 1."""
    need = (15, 3) if term.kind == "MAIN" else (5, 1)
    if term.teaching_weeks >= need[0] and term.exam_weeks >= need[1]:
        return []
    kind = "Học kỳ chính" if term.kind == "MAIN" else "Học kỳ phụ"
    return [finding("TERM_WEEKS_TOO_FEW", f"{kind} {term.code} có {term.teaching_weeks} tuần học và {term.exam_weeks} tuần thi; "
                    f"cần ít nhất {need[0]} tuần thực học và {need[1]} tuần thi.", term.id)]


def two_main_terms(year: Year, terms: Iterable[Term]) -> list[Finding]:
    """Điều 6.2: a school year has two main terms."""
    count = sum(1 for t in terms if t.year_id == year.id and t.kind == "MAIN")
    if count == 2:
        return []
    return [finding("TWO_MAIN_TERMS", f"Năm học {year_text(year.code)} có {count} học kỳ chính; quy chế quy định một năm học có 02 học kỳ chính.",
                    year.id)]


def summer_term_decision(terms: Iterable[Term], decided_term_ids: Collection[str]) -> list[Finding]:
    """Điều 6.2: the summer term exists only by the Rector's decision."""
    return [finding("SUMMER_TERM_NEEDS_DECISION", f"{t.name or 'Học kỳ phụ'} chưa có quyết định tổ chức của Hiệu trưởng.", t.id)
            for t in terms if t.kind == "SUMMER" and t.id not in decided_term_ids]


def year_plan_late(year: Year) -> list[Finding]:
    """Điều 6.5: the year plan goes to the Rector's board at least 6 weeks before the year starts. A plan with no
    recorded submission (an imported one) is not judged."""
    if year.submitted_at is None:
        return []
    deadline = year.starts_on - timedelta(weeks=6)
    if year.submitted_at.astimezone(ICT).date() <= deadline:
        return []
    return [finding("YEAR_PLAN_LATE", f"Kế hoạch năm học {year_text(year.code)} trình ngày {year.submitted_at.astimezone(ICT):%d/%m/%Y}, "
                    f"muộn hơn hạn {deadline:%d/%m/%Y} (tối thiểu 06 tuần trước ngày bắt đầu năm học).", year.id)]


def timetable_late(term: Term, enrol_opened_at: datetime | None = None) -> list[Finding]:
    """Điều 6.6: the term timetable is ready at least 4 weeks before the term; it must also be out before course
    registration opens (students choose sections from it, ST tr. 26)."""
    if term.published_at is None:
        return []
    published = term.published_at.astimezone(ICT)
    deadline = term.starts_on - timedelta(weeks=4)
    problems = []
    if published.date() > deadline:
        problems.append(f"muộn hơn hạn {deadline:%d/%m/%Y} (ít nhất 04 tuần trước học kỳ)")
    if enrol_opened_at is not None and term.published_at > enrol_opened_at:
        problems.append(f"sau khi đã mở đăng ký học phần lúc {_local(enrol_opened_at)}")
    if not problems:
        return []
    return [finding("TIMETABLE_LATE", f"Thời khóa biểu {term.code} công bố ngày {published:%d/%m/%Y}, " + " và ".join(problems) + ".",
                    term.id)]


# ------------------------------------------------------------------------------------------------- section schedule
def _meeting_hours(meeting: Meeting, periods: Mapping[int, Period]) -> float:
    minutes = sum(periods[n].minutes for n in range(meeting.period_from, meeting.period_to + 1))
    return minutes / CLASS_HOUR_MINUTES


def weeks_text(weeks: Iterable[int]) -> str:
    """[1, 2, 3, 5, 7, 8] -> "1–3, 5, 7–8"."""
    ordered = sorted(set(weeks))
    parts, start = [], None
    for i, week in enumerate(ordered):
        if start is None:
            start = week
        if i + 1 == len(ordered) or ordered[i + 1] != week + 1:
            parts.append(str(start) if start == week else f"{start}–{week}")
            start = None
    return ", ".join(parts)


def not_spread(section: Section, meetings: Sequence[Meeting], term: Term, periods: Mapping[int, Period],
               days_off: Mapping[date, str]) -> list[Finding]:
    """Điều 6.4 câu 2: a normal (not concentrated) section is laid out evenly over the weeks of the term. Every teaching
    week must carry the same planned hours; a week a meeting skips because its day is a day off still counts as planned,
    and a session outside the teaching weeks breaks the layout."""
    if section.concentrated:
        return []
    if not meetings:
        return [finding("NOT_SPREAD", f"Lớp {section.section_code} chưa xếp buổi học nào.", section.id)]
    weekly: dict[int, float] = {}
    outside: set[int] = set()
    for week in term.teaching_week_numbers:
        weekly[week] = 0.0
    for m in meetings:
        hours = _meeting_hours(m, periods)
        for week in term.teaching_week_numbers:
            if week in m.weeks or term.day(week, m.weekday) in days_off:
                weekly[week] += hours
        outside |= {w for w in m.weeks if w not in term.teaching_week_numbers}
    values = set(weekly.values())
    if not outside and len(values) == 1 and 0.0 not in values:
        return []
    parts = []
    empty = [w for w, h in weekly.items() if h == 0]
    if empty:
        parts.append("không có buổi ở tuần " + weeks_text(empty))
    if len(values - {0.0}) > 1:
        parts.append("số giờ mỗi tuần không đều (" + ", ".join(credits_text(v) for v in sorted(values - {0.0})) + " giờ)")
    if outside:
        parts.append("có buổi ngoài các tuần học (tuần " + weeks_text(outside) + ")")
    return [finding("NOT_SPREAD", f"Lớp {section.section_code} không học tập trung nhưng lịch không trải đều trong học kỳ: "
                    + "; ".join(parts) + ".", section.id)]


def meeting_outside_term(section: Section, meetings: Iterable[Meeting], term: Term) -> list[Finding]:
    """Điều 6.2: a class meets within its term, concentrated or not. The exam weeks are not refused here: a layout that
    uses them is what ``not_spread`` warns about."""
    weeks = range(term.first_week, term.first_week + term.teaching_weeks + term.exam_weeks)
    outside = {w for m in meetings for w in m.weeks if w not in weeks}
    if not outside:
        return []
    return [finding("MEETING_OUTSIDE_TERM", f"Lớp {section.section_code} có buổi ở tuần {weeks_text(outside)}, ngoài {term.code} "
                    f"(tuần {weeks[0]}–{weeks[-1]}).", section.id)]


def outside_teaching_hours(section: Section, sessions: Iterable[Session]) -> list[Finding]:
    """Điều 4.1b: classes run from 6:30 to 20:30, Monday to Saturday; special activities follow rules of their own, so this
    warns and does not refuse. The last period of the handbook's table ends at 20:55 and is warned about too."""
    slots = {(s.day.weekday(), s.starts_at.astimezone(ICT).time(), s.ends_at.astimezone(ICT).time()) for s in sessions}
    outside = sorted(x for x in slots if x[0] == 6 or x[1] < TEACHING_FROM or x[2] > TEACHING_TO)
    if not outside:
        return []
    listed = "; ".join(f"{WEEKDAYS[day]} {start:%H:%M}–{end:%H:%M}" for day, start, end in outside)
    return [finding("OUTSIDE_TEACHING_HOURS", f"Lớp {section.section_code} có buổi ngoài khung giờ giảng dạy 6:30–20:30, thứ Hai đến thứ Bảy: "
                    f"{listed}.", section.id)]


def concentrated_load(section: Section, sessions: Iterable[Session]) -> list[Finding]:
    """Điều 6.4 câu 3: a concentrated section has at most 15 class hours a week and 4 a day. Hours are the real length
    of the periods counted in 50-minute class hours (Điều 3.2a), so a 40-minute period is 0.8 hour."""
    if not section.concentrated:
        return []
    by_week: dict[int, float] = defaultdict(float)
    by_day: dict[date, float] = defaultdict(float)
    for s in sessions:
        by_week[s.week] += s.class_hours
        by_day[s.day] += s.class_hours
    out = [finding("CONCENTRATED_LOAD", f"Lớp tập trung {section.section_code} có {credits_text(h)} giờ ở tuần {w}, vượt 15 giờ/tuần.", section.id)
           for w, h in sorted(by_week.items()) if h > 15 + 1e-9]
    out += [finding("CONCENTRATED_LOAD", f"Lớp tập trung {section.section_code} có {credits_text(h)} giờ ngày {d:%d/%m/%Y}, vượt 4 giờ/ngày.",
                    section.id) for d, h in sorted(by_day.items()) if h > 4 + 1e-9]
    return out


def special_needs_decision(section: Section, course: Course, meetings: Iterable[Meeting], decided: bool) -> list[Finding]:
    """Điều 6.4 câu 4: practical or laboratory sessions, or a special course, scheduled as a concentrated section need
    the Rector's decision on the schedule."""
    if not section.concentrated or decided:
        return []
    kinds = sorted({m.kind for m in meetings if m.kind in ("TH", "TN")})
    if not kinds and not course.special:
        return []
    words = {"TH": "thực hành", "TN": "thí nghiệm"}
    what = "là học phần đặc thù" if not kinds else "có buổi " + ", ".join(words[kind] for kind in kinds)
    return [finding("SPECIAL_NEEDS_DECISION", f"Lớp {section.section_code} học tập trung và {what} nhưng chưa có quyết định lịch học của "
                    "Hiệu trưởng. Đề nghị Ban Giám hiệu ra quyết định cho lớp này trước.", section.id)]


def online_share(program_code: str, total_credits: float, online_credits: float) -> list[Finding]:
    """Điều 8.2b: at most 30% of a programme's total volume is taught in online classes, counted cumulatively over the
    programme (not per term)."""
    if total_credits <= 0 or online_credits <= 0.3 * total_credits + 1e-9:
        return []
    share = online_credits / total_credits * 100
    return [finding("ONLINE_SHARE", f"Chương trình {program_code} có {credits_text(online_credits)}/{credits_text(total_credits)} tín chỉ học trực tuyến "
                    f"({credits_text(share)}%), vượt mức tối đa 30% tổng khối lượng.", program_code)]


# ------------------------------------------------------------------------------------------------- rooms and people
def _overlaps(items: Iterable[Occupancy]) -> list[tuple[Occupancy, Occupancy]]:
    """Pairs of items on the same key whose spans overlap, except two parts of one joint activity."""
    by_key: dict[str, list[Occupancy]] = defaultdict(list)
    for item in items:
        by_key[item.key].append(item)
    pairs = []
    for group in by_key.values():
        group.sort(key=lambda o: (o.starts_at, o.ends_at, o.ref))
        active: list[Occupancy] = []
        for item in group:
            active = [a for a in active if a.ends_at > item.starts_at]
            for a in active:
                if a.ref != item.ref and not (a.joint and a.joint == item.joint):
                    pairs.append((a, item))
            active.append(item)
    return pairs


def room_clashes(occupancies: Iterable[Occupancy]) -> list[Finding]:
    """Two sessions, exams or bookings in one room at once (key = room code). Callers pass the same holders _busy()
    counts: bookings CONFIRMED or PENDING and CLASS/EXAM rows of ops_schedule."""
    return [finding("ROOM_CLASH", f"Phòng {a.key} trùng giờ: {a.label or a.ref} ({_local(a.starts_at)}) và {b.label or b.ref} "
                    f"({_local(b.starts_at)}).", f"{a.ref}|{b.ref}") for a, b in _overlaps(occupancies)]


def room_too_small(section: Section, room: Room) -> list[Finding]:
    if room.capacity >= section.capacity:
        return []
    return [finding("ROOM_TOO_SMALL", f"Phòng {room.code} có {room.capacity} chỗ, ít hơn sĩ số tối đa {section.capacity} của lớp "
                    f"{section.section_code}.", section.id)]


def joint_lesson_seats(lessons: Iterable[tuple[Section, Session]], rooms: Mapping[str, Room]) -> list[Finding]:
    """Sections of one course taught together in one room at the same hour: their limits add up and the room must hold them all.
    One finding per weekly hour, for the fullest week."""
    together: dict[tuple[str, datetime], dict[str, Section]] = defaultdict(dict)
    for section, session in lessons:
        together[session.room_code, session.starts_at][section.id] = section
    worst: dict[tuple[str, int, str], tuple[int, list[Section]]] = {}
    for (code, starts_at), sections in sorted(together.items()):
        total = sum(s.capacity for s in sections.values())
        if len(sections) < 2 or code not in rooms or total <= rooms[code].capacity:
            continue
        local = starts_at.astimezone(ICT)
        slot = (code, local.weekday(), f"{local:%H:%M}")
        if total > worst.get(slot, (0, []))[0]:
            worst[slot] = (total, sorted(sections.values(), key=lambda s: s.section_code))
    return [replace(finding("ROOM_TOO_SMALL", f"Phòng {code} có {rooms[code].capacity} chỗ, ít hơn tổng sĩ số tối đa {total} của các lớp học chung "
                            f"{WEEKDAYS[weekday]} lúc {clock}: {', '.join(s.section_code for s in sections)}.", "|".join(s.id for s in sections)),
                    load=(f"lesson:{code}:{weekday}:{clock}", total)) for (code, weekday, clock), (total, sections) in worst.items()]


def room_out_of_service(section: Section, room: Room) -> list[Finding]:
    """A room taken out of use after the plan was made. A warning: the repair may be over before the lessons start, and
    choosing such a room for a new lesson or exam is refused where the room is chosen."""
    if room.status == "ACTIVE":
        return []
    return [finding("ROOM_OUT_OF_SERVICE", f"Phòng {room.code} đang tạm ngừng sử dụng mà lớp {section.section_code} vẫn có lịch ở đó; "
                    "hãy đổi phòng nếu phòng chưa dùng lại được.", f"{section.id}@{room.code}")]


def room_kind(meeting: Meeting, room: Room) -> list[Finding]:
    if meeting.kind != "TN" or room.kind == "lab":
        return []
    return [finding("ROOM_KIND", f"Buổi thí nghiệm xếp ở phòng {room.code}, không phải phòng thí nghiệm.", meeting.id)]


def on_day_off(sessions: Iterable[Session], days_off: Mapping[date, str]) -> list[Finding]:
    return [finding("ON_DAY_OFF", f"Buổi học ngày {s.day:%d/%m/%Y} rơi vào ngày nghỉ ({days_off[s.day]}); bỏ tuần {s.week} khỏi "
                    "danh sách tuần của buổi này.", s.meeting_key) for s in sessions if s.day in days_off]


def lecturer_clashes(occupancies: Iterable[Occupancy], names: Mapping[str, str] | None = None) -> list[Finding]:
    """Key = lecturer (their account; two people may share a name), ``names`` what the message calls them. The same
    lecturer teaching one course to several classes in one room at once is a joint lesson."""
    names = names or {}
    return [finding("LECTURER_CLASH", f"Giảng viên {names.get(a.key, a.key)} có hai buổi trùng giờ: {a.label or a.ref} và {b.label or b.ref} "
                    f"({_local(b.starts_at)}).", f"{a.ref}|{b.ref}") for a, b in _overlaps(occupancies)]


def lecturer_outside_department(section: Section, course_department: str, lecturer_department: str | None,
                                assigner_department: str | None = None) -> list[Finding]:
    """Điều 8.3: the head of a department assigns the lecturers of their own department to their department's courses.
    Without an assigner (imported data) only the lecturer's department is compared with the course's."""
    if not course_department:  # courses read from a teaching plan come without one; nobody can be assigned before it is set
        return [finding("LECTURER_OUTSIDE_DEPARTMENT", f"Phân công lớp {section.section_code}: học phần {section.course_code} chưa thuộc bộ môn nào. "
                        "Phòng Đào tạo gán bộ môn cho học phần trước (tab Chương trình, phần Học phần).", section.id)]
    problems = []
    if lecturer_department != course_department:
        problems.append("giảng viên thuộc bộ môn khác với bộ môn của học phần" if lecturer_department else "giảng viên chưa được xếp vào bộ môn nào")
    if assigner_department is not None and assigner_department != course_department:
        problems.append("người phân công không phải trưởng bộ môn của học phần")
    if not problems:
        return []
    return [finding("LECTURER_OUTSIDE_DEPARTMENT", f"Phân công lớp {section.section_code}: " + "; ".join(problems) + ".", section.id)]


def section_unassigned(section: Section, stage: str) -> list[Finding]:
    """WARN when the timetable is published, BLOCK when the term is finalized (stage PUBLISH or FINALIZE)."""
    if section.lecturer_subject_id:
        return []
    level = BLOCK if stage == "FINALIZE" else WARN
    return [finding("SECTION_UNASSIGNED", f"Lớp {section.section_code} chưa được phân công giảng viên.", section.id, level)]


# ------------------------------------------------------------------------------------------------------ registration
def section_full(section: Section, active_count: int) -> list[Finding]:
    if active_count < section.capacity:
        return []
    return [finding("SECTION_FULL", f"Lớp {section.section_code} đã đủ {section.capacity} sinh viên.", section.id)]


def student_clash(candidate: Iterable[Session], registered: Iterable[Session], student_code: str = "",
                  names: Mapping[str, str] | None = None) -> list[Finding]:
    """A session of the section being added overlaps one of the student's registered sections (``names``: section id -> what
    the message calls it)."""
    mine = [Occupancy(student_code, s.starts_at, s.ends_at, s.section_id, s.meeting_key) for s in registered]
    new = [Occupancy(student_code, s.starts_at, s.ends_at, "new:" + s.section_id, s.meeting_key) for s in candidate]
    seen, out = set(), []
    for a, b in _overlaps(mine + new):
        if a.ref.startswith("new:") == b.ref.startswith("new:"):
            continue
        old = b if a.ref.startswith("new:") else a
        if old.ref in seen:
            continue
        seen.add(old.ref)
        out.append(finding("STUDENT_CLASH", f"Trùng giờ với {(names or {}).get(old.ref, 'lớp đã đăng ký')} ({_local(old.starts_at)}).", old.ref))
    return out


def duplicate_course(course_code: str, registered_courses: Collection[str]) -> list[Finding]:
    if course_code not in registered_courses:
        return []
    return [finding("DUPLICATE_COURSE", f"Đã đăng ký một lớp của học phần {course_code} trong học kỳ này.", course_code)]


@dataclass(frozen=True)
class CreditLimits:
    average: float
    minimum: float
    maximum: float


def credit_limits(curriculum_counted_credits: float, curriculum_semesters: int) -> CreditLimits:
    """Điều 7.3: the average volume of a term = the programme's counted credits ÷ its number of terms; the minimum is
    2/3 of it and the maximum 3/2. (KHMT K71: 180 / 9 = 20, so 13.3 to 30.)"""
    if curriculum_semesters <= 0:
        raise ValueError("curriculum without semesters")
    average = curriculum_counted_credits / curriculum_semesters
    return CreditLimits(average, average * 2 / 3, average * 3 / 2)


def counted_credits(courses: Iterable[Course]) -> int:
    """Credits that count toward accumulation; certificate courses do not (Điều 3.2b)."""
    return sum(c.credits for c in courses if c.counts_toward_credits)


def credits_above_max(total: float, limits: CreditLimits, ref: str = "") -> list[Finding]:
    if total <= limits.maximum + 1e-9:
        return []
    return [finding("CREDITS_ABOVE_MAX", f"Tổng {credits_text(total)} tín chỉ vượt mức tối đa {credits_text(limits.maximum)} tín chỉ "
                    f"(3/2 khối lượng trung bình {credits_text(limits.average)}).", ref)]


def credits_below_min(total: float, limits: CreditLimits, *, at_close: bool = False, ref: str = "") -> list[Finding]:
    """WARN while registering; when the round closes the student goes on the list (Điều 7.3a)."""
    if total >= limits.minimum - 1e-9:
        return []
    return [finding("CREDITS_BELOW_MIN", f"Tổng {credits_text(total)} tín chỉ thấp hơn mức tối thiểu {credits_text(limits.minimum)} tín chỉ "
                    f"(2/3 khối lượng trung bình {credits_text(limits.average)}).", ref, LIST if at_close else WARN)]


def not_registered(students: Iterable[str], registered: Collection[str]) -> list[Finding]:
    """Close of round: students with no registration go on a list (Điều 19.5); academic warning itself is out of scope."""
    return [finding("NOT_REGISTERED", f"Sinh viên {s} không đăng ký học phần nào trong học kỳ.", s)
            for s in sorted(set(students)) if s not in registered]


def round_closed(kind: str, rounds: Iterable[Round], now: datetime) -> list[Finding]:
    """Điều 7.1; ST tr. 27: an action happens only while a round of its kind is open."""
    if any(r.kind == kind and r.is_open(now) for r in rounds):
        return []
    return [finding("ROUND_CLOSED", f"Hiện không có đợt {ROUND_LABELS.get(kind, kind)} nào đang mở.", kind)]


def tuition_hold(term_name: str, student_code: str) -> list[Finding]:
    """Điều 19.4: who paid the tuition fee after the deadline may not register for the next term."""
    return [finding("TUITION_HOLD", f"Phòng Đào tạo đang dừng đăng ký học tập {term_name} của bạn vì học phí nộp muộn so với thời hạn.", student_code)]


def corequisite_missing(course_code: str, corequisites: Mapping[str, Collection[str]], registered: Collection[str],
                        grades: GradesProvider | None = None) -> list[Finding]:
    """Điều 3.2b: B needs its co-requisite A registered in the same term (``corequisites[B]`` = the A codes), unless A is passed already."""
    return [finding("COREQUISITE_MISSING", f"Học phần {course_code} cần đăng ký học phần song hành {a} trong cùng học kỳ.", a)
            for a in sorted(corequisites.get(course_code, ())) if a not in registered and not (grades is not None and grades.passed(a))]


def corequisite_drop(course_code: str, corequisites: Mapping[str, Collection[str]], registered: Collection[str],
                     retaking: Collection[str] = ()) -> list[Finding]:
    """Điều 3.2b: on a first attempt, cancelling A requires cancelling every B that has A as co-requisite."""
    return [finding("COREQUISITE_DROP", f"Muốn hủy {course_code} phải hủy cả {b} (học phần song hành, lần học đầu).", b)
            for b in sorted(registered) if b != course_code and course_code in corequisites.get(b, ()) and b not in retaking]


class GradesProvider(Protocol):
    """Study results (phase 7). passed: the course was taken and passed; attempted: it was taken at all."""

    def passed(self, course_code: str) -> bool: ...

    def attempted(self, course_code: str) -> bool: ...


def prerequisite_missing(course_code: str, prerequisites: Collection[str], grades: GradesProvider | None) -> list[Finding]:
    """Điều 3.2b: a prerequisite must have been taken and passed. Phase 7 brings study results; with no grades provider
    this finds nothing (the data to judge does not exist yet), it does not pretend the prerequisite is met."""
    if grades is None:
        return []
    return [finding("PREREQUISITE_PENDING", f"Học phần tiên quyết {a} của {course_code} chưa có điểm công bố.", a)
            if _pending(grades, a) else finding("PREREQUISITE_MISSING", f"Học phần {course_code} cần học và đạt học phần tiên quyết {a}.", a)
            for a in sorted(prerequisites) if not grades.passed(a)]


def _pending(grades: GradesProvider, course_code: str) -> bool:
    """Taken, but the marks are not published yet. A provider that has no such state does not define ``pending``."""
    pending: Callable[[str], bool] | None = getattr(grades, "pending", None)
    return pending is not None and pending(course_code)


def prior_missing(course_code: str, priors: Collection[str], grades: GradesProvider | None) -> list[Finding]:
    """Điều 3.2b: a prior course must have been taken (passing not required). Same phase-7 stub as above."""
    if grades is None:
        return []
    return [finding("PRIOR_MISSING", f"Học phần {course_code} cần học trước học phần {a}.", a)
            for a in sorted(priors) if not grades.attempted(a)]


# ------------------------------------------------------------------------------------------------------------- exams
def final_outside_exam_weeks(exam: Exam, term: Term) -> list[Finding]:
    """Điều 6.2: finals sit in the term's exam weeks. Midterms fall in teaching weeks and are not judged here."""
    if exam.kind != "FINAL":
        return []
    day = exam.starts_at.astimezone(ICT).date()
    first, last = term.last_teaching_day + timedelta(days=1), term.ends_on
    if first <= day <= last:
        return []
    return [finding("FINAL_OUTSIDE_EXAM_WEEKS", f"Thi cuối kỳ ngày {day:%d/%m/%Y} nằm ngoài các tuần thi của {term.code} "
                    f"({first:%d/%m/%Y}–{last:%d/%m/%Y}).", exam.id)]


def midterm_outside_term(exam: Exam, term: Term) -> list[Finding]:
    """Điều 6.2: a midterm belongs to its term (normally a teaching week; the exam weeks are not refused)."""
    if exam.kind != "MIDTERM":
        return []
    day = exam.starts_at.astimezone(ICT).date()
    if term.starts_on <= day <= term.ends_on:
        return []
    return [finding("MIDTERM_OUTSIDE_TERM", f"Thi giữa kỳ ngày {day:%d/%m/%Y} nằm ngoài {term.code} "
                    f"({term.starts_on:%d/%m/%Y}–{term.ends_on:%d/%m/%Y}).", exam.id)]


def exam_on_day_off(exam: Exam, days_off: Mapping[date, str]) -> list[Finding]:
    day = exam.starts_at.astimezone(ICT).date()
    if day not in days_off:
        return []
    return [finding("ON_DAY_OFF", f"Buổi thi ngày {day:%d/%m/%Y} rơi vào ngày nghỉ ({days_off[day]}).", exam.id)]


def exam_room_seats(sittings: Iterable[tuple[Exam, str, int]], rooms: Mapping[str, Room]) -> list[Finding]:
    """(exam, room, seats) of one joint sitting or of several apart: the seats taken in a room at one starting time
    never exceed what the room holds. Sections of one course examined together share the room, so their seats add up."""
    taken: dict[tuple[str, datetime], list[tuple[Exam, int]]] = defaultdict(list)
    for exam, code, seats in sittings:
        taken[(code, exam.starts_at)].append((exam, seats))
    out = []
    for (code, starts_at), parts in sorted(taken.items()):
        total = sum(n for _, n in parts)
        room = rooms.get(code)
        if room is not None and total > room.capacity:
            out.append(replace(finding("ROOM_TOO_SMALL", f"Phòng {code} có {room.capacity} chỗ, ít hơn {total} chỗ thi xếp lúc {_local(starts_at)}.",
                                       "|".join(sorted({e.id for e, _ in parts}))), load=(f"{code}@{starts_at.isoformat()}", total)))
    return out


def exam_class_clash(label: str, ref: str, starts_at: datetime, other: str, students: int) -> list[Finding]:
    """An exam at the time of another class of the same students: they cannot be in both. A warning, because the office may
    still move that one lesson."""
    if not students:
        return []
    return [finding("EXAM_CLASS_CLASH", f"{label} ({_local(starts_at)}) trùng giờ buổi học của lớp {other} với {students} sinh viên; "
                    "hãy đổi giờ thi hoặc cho nghỉ buổi học đó.", ref)]


def exam_student_clashes(student_code: str, exams: Iterable[Occupancy]) -> list[Finding]:
    """One student's exams (key = student code) must not overlap."""
    items = [Occupancy(student_code, e.starts_at, e.ends_at, e.ref, e.label) for e in exams]
    return [finding("EXAM_STUDENT_CLASH", f"Sinh viên {student_code} có hai buổi thi trùng giờ: {a.label or a.ref} và "
                    f"{b.label or b.ref} ({_local(b.starts_at)}).", f"{a.ref}|{b.ref}") for a, b in _overlaps(items)]


def exam_seats(exam: Exam, students: int) -> list[Finding]:
    seats = sum(n for _, n in exam.rooms)
    if seats >= students:
        return []
    return [finding("EXAM_SEATS", f"Buổi thi có {seats} chỗ cho {students} sinh viên.", exam.id)]
