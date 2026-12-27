"""The asker's OWN timetable in chat: "mai em học gì", "lịch thi cuối kỳ của em", "kỳ này em đăng ký những lớp nào".

It reads what the /schedule page reads (CampusOpsService.list_schedule, which resolves the owner from the signed-in identity),
so there is no argument through which another person's timetable could be asked for. Two ways in:
  recognise()    every word of the question is understood by code -> the answer, before any retrieval;
  best_effort()  a model already decided the turn asks for a personal schedule (the graph's router, or schedule_reader.py) ->
                 the same data for the period the question names, or this week when it names none.
Every answer starts with one of PRIVATE_HEADINGS; the layer drops such turns from the history a model reads.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from campus247.application.agents.schedule_reader import OWN_COURSES, OWN_EXAMS
from campus247.application.agents.time_phrases import PARTS, WEEKDAYS, Period, day_label, find, mentions, plain
from campus247.domain.training.model import ICT, Section, Snapshot, Term
from campus247.domain.training.periods import period_text

PRIVATE_HEADINGS = ("**Lịch của bạn", "**Lịch thi của bạn", "**Học phần của bạn", "**Lịch dạy của bạn", "**Lớp bạn dạy",
                    "**Điểm danh của bạn", "**Điểm của bạn", "**Kết quả học tập của bạn", "**Sĩ số lớp học phần",  # my_records.py
                    "**Tiến độ học tập của bạn", "**Tình hình học tập của bạn", "**Cố vấn học tập của bạn", "**Số báo danh của bạn", "**Bài tập của bạn")  # my_study.py
_SIMULATED = "đây là dữ liệu mô phỏng trong Campus 24/7, lịch chính thức vẫn là cổng sinh viên HUCE"
_EXAM = re.compile(r"(?<![a-z0-9])(?:lich thi|thi (?:gi|mon|cuoi|giua|hom nao|ngay nao|khi nao|luc nao|bao gio|o dau|phong|may gio|vao|ket thuc|"
                   r"xong|nao|thu|khong|hoc phan|chua)|(?:co|phai|di|bao gio|khi nao|ngay|phong|mon|buoi|ca|gio|sap|se|duoc|hom nao|ngay nao|"
                   r"em|minh|dau|luc nao|nao) thi|thi$)(?![a-z0-9])")
_SELF = re.compile(r"(?<![a-z0-9])(?:em|minh|toi|tui|cua (?:em|minh|toi|tui))(?![a-z0-9])")
# "Cho em hỏi", "giúp em với": politeness, not a claim that the timetable asked for is the person's own.
_POLITE = re.compile(r"(?<![a-z0-9])(?:(?:cho|giup|bao) (?:em|minh|toi|tui)(?: (?:hoi|xem|biet|voi))?|(?:em|minh|toi) (?:hoi|muon hoi|muon biet))(?![a-z0-9])")
_ANY_SECTION = re.compile(r"(?<![a-z0-9])(?:(?:may|nhung|cac|bao nhieu) lop|lop nao|lop gi)(?![a-z0-9])")
_TOPIC = re.compile(r"(?<![a-z0-9])(?:lich|thoi khoa bieu|tkb|hoc|thi|tiet|buoi|ca|lop|mon|hoc phan|ranh|vuong|day|den truong|len truong|toi truong|"
                    r"duoc nghi|co nghi)(?![a-z0-9])")
_NAMED_SCHEDULE = re.compile(r"(?<![a-z0-9])(?:lich (?:hoc|thi|day)|thoi khoa bieu|tkb)(?![a-z0-9])")
_COURSE_LIST = re.compile(r"(?<![a-z0-9])(?:(?:mon|lop|hoc phan) (?:hoc phan |hoc )?(?:nao|gi)|(?:nhung|may|bao nhieu|cac) (?:mon|lop|hoc phan)|"
                          r"thoi khoa bieu|tkb|lich hoc|lich day|dang ky (?:gi|nhung gi)|(?:hoc|day) (?:gi|nhung gi))(?![a-z0-9])")
# "Được / cần / nên đăng ký môn nào" asks what a rule or a curriculum allows, not what the person has.
_ALLOWED_TO = re.compile(r"(?<![a-z0-9])(?:duoc|can|phai|nen|co the|muon) (?:dang ky|dang ki|dk)(?![a-z0-9])")
_REGISTER = re.compile(r"(?<![a-z0-9])(?:dang ky|dang ki|dki|dk)(?![a-z0-9])")
_FINAL = re.compile(r"(?<![a-z0-9])(?:cuoi (?:hoc )?(?:ky|ki)|ket thuc hoc phan|het mon)(?![a-z0-9])")
_MIDTERM = re.compile(r"(?<![a-z0-9])giua (?:hoc )?(?:ky|ki)(?![a-z0-9])")
_PHRASES = ("thoi khoa bieu", "thoi gian", "bao gio", "bay gio", "bao nhieu", "hoc phan", "may gio", "cuoi hoc ky", "cuoi ky", "cuoi ki",
            "giua hoc ky", "giua ky", "giua ki", "ket thuc hoc phan", "het mon", "den truong", "len truong", "toi truong", "di hoc", "di thi",
            "duoc nghi", "co nghi", "dang ky", "dang ki", "tro ly", "cu the", "chi tiet", "day du", "bat dau", "ket thuc", "o dau", "the nao",
            "nhu nao", "ra sao", "khi nao", "luc nao", "hom nao", "ngay nao", "thu may", "liet ke")
_VOCABULARY = frozenset("""em minh toi tui ban cho hoi xin voi a ah ad oi nhe nhi nha vay la co khong ko k hong duoc phai trong mot cua va
    voi hien tai nao gi may da dang se biet xem tra giup dum gium ho hoc thi lich tkb ca tiet buoi lop phong mon day di den luc khi ngay hom
    thu gio nhung cac gom dinh dki dk ranh vuong het con vao tu so chua sap roi thay hay ma day ai nua noi luon on nhanh danh sach o xong""".split())
_DATED = {"DAY", "WEEK", "SPAN"}


def is_private(text: str) -> bool:
    return (text or "").lstrip().startswith(PRIVATE_HEADINGS)


def _has(text: str, phrase: str) -> bool:
    return bool(phrase) and re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def _without(text: str, phrase: str) -> str:
    return re.sub(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", " ", text)


def _asked_term(period: Period | None) -> tuple[str | None, int | None]:
    return (period.term, period.school_year) if period is not None and period.kind == "TERM" else (None, None)


def school_year_of(term: Term) -> int:
    """The year a term's school year begins in: 2026 for the terms of 2026-2027 (it begins in the second half of the year)."""
    return term.starts_on.year if term.starts_on.month >= 7 and term.kind != "SUMMER" else term.starts_on.year - 1


def _no_term(period: Period | None) -> str:
    year = f" năm học {period.school_year}–{period.school_year + 1}" if period is not None and period.school_year else ""
    asked = f"Học kỳ {period.term[-1]}{year}" if period is not None and period.term in {"HK1", "HK2"} else "Học kỳ bạn hỏi"
    return f"{asked} chưa có trong thời khóa biểu đã công bố."


def _moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(ICT)


def _in_part(start: datetime, part: str | None) -> bool:
    if part is None:
        return True
    at = start.time()
    return ("MORNING" if at < time(12) else "AFTERNOON" if at < time(17, 30) else "EVENING") == part


class MySchedule:
    """`read(identity, from_iso, to_iso)` is CampusOpsService.list_schedule; `today` is the training clock's date."""

    def __init__(self, read: Callable[..., Mapping[str, Any]], *, now: Callable[[], datetime]):
        self.read, self.now = read, now

    # ------------------------------------------------------------------------------------------------ who and what
    @staticmethod
    def view(identity) -> str | None:
        roles = {str(r) for r in getattr(identity, "roles", ()) or ()}
        if "STUDENT" in roles and getattr(identity, "student_code", None):
            return "STUDY"
        return "TEACHING" if "LECTURER" in roles else None

    def _today(self) -> date:
        return self.now().astimezone(ICT).date()

    def own_sections(self, identity, snapshot: Snapshot) -> list[Section]:
        """The asker's sections in published terms: active registrations of a student, assigned sections of a lecturer."""
        published = {t.id for t in snapshot.terms if t.status in ("PUBLISHED", "FINALIZED")}
        if self.view(identity) == "STUDY":
            mine = {e.section_id for e in snapshot.enrolments if e.student_code == identity.student_code and e.status == "ACTIVE"}
            return [s for s in snapshot.sections if s.id in mine and s.term_id in published]
        return [s for s in snapshot.sections if s.lecturer_subject_id == identity.subject_id and s.term_id in published and s.status == "OPEN"]

    @staticmethod
    def course_in(question: str, text: str, snapshot: Snapshot, codes: Sequence[str]) -> tuple[str | None, str]:
        """(the one course of `codes` the text names, the text without that name): its code, full name, initials ("csdl"), or
        the start of its name ("môn xác suất") when no other of these courses starts the same."""
        names = {c: plain(snapshot.courses[c].name) for c in dict.fromkeys(codes) if c in snapshot.courses}
        for code in names:
            if _has(text, code.lower()):
                return code, _without(_without(text, code.lower()), names[code])
        for code, name in sorted(names.items(), key=lambda item: -len(item[1])):
            if _has(text, name) and mentions(question, snapshot.courses[code].name):
                return code, _without(text, name)
        for code, name in names.items():
            initials = "".join(w[0] for w in name.split())
            if len(initials) >= 3 and _has(text, initials) and sum("".join(w[0] for w in n.split()) == initials for n in names.values()) == 1:
                return code, _without(text, initials)
        for length in (4, 3, 2, 1):
            for code, name in names.items():
                words = name.split()
                start = " ".join(words[:length])
                shown = " ".join(snapshot.courses[code].name.split()[:length])
                if len(words) <= length or not mentions(question, shown) or sum(n.startswith(start + " ") or n == start for n in names.values()) != 1:
                    continue
                if length >= 2 and _has(text, start):
                    return code, _without(text, start)
                m = re.search(r"(?<![a-z0-9])(?:mon|hoc phan|lop) (?:hoc )?(" + re.escape(start) + r")(?![a-z0-9])", text)
                if m and start not in _VOCABULARY:
                    return code, text[:m.start(1)] + text[m.end(1):]
        return None, text

    # ------------------------------------------------------------------------------------------------ entry points
    def recognise(self, identity, snapshot: Snapshot, question: str):
        """(kind, text, facts, term ids) when every word is understood and the question asks for the asker's own schedule."""
        if self.view(identity) is None:
            return None
        text = plain(question)
        if not text or len(text.split()) > 40 or _ALLOWED_TO.search(text):
            return None
        course, without_course = self.course_in(question, text, snapshot, [s.course_code for s in self.own_sections(identity, snapshot)])
        period, rest = find(without_course, self._today())
        asked = f"{rest} " if rest else ""
        if not (_TOPIC.search(without_course) or period is not None and period.kind in _DATED and _SELF.search(text)):
            return None
        first_person = bool(_SELF.search(_POLITE.sub(" ", text)))
        exam = bool(_EXAM.search(text))
        own = first_person or bool(_NAMED_SCHEDULE.search(text)) or (exam if course else period is not None)
        if not own or not self._understood(asked) or (course and not first_person and _ANY_SECTION.search(text)):
            return None
        if _REGISTER.search(text) and (exam or not re.search(r"(?<![a-z0-9])(?:nao|gi|nhung|may|bao nhieu|cac)(?![a-z0-9])", text)):
            return None
        if period is None and course is None and not exam and not _NAMED_SCHEDULE.search(text) and not (
                _REGISTER.search(text) or re.search(r"(?<![a-z0-9])dang (?:hoc|day)(?![a-z0-9])", text)):
            return None  # "em phải học những môn nào": the curriculum, not the timetable
        return self._answer(identity, snapshot, text, period, course, exam)

    def best_effort(self, identity, snapshot: Snapshot, question: str, asks: str | None = None):
        """The same answers for a turn a model called a personal-schedule request in words code does not know. `asks` is the kind
        schedule_reader.py named; without it (the graph's router) the words decide. None for a person without any class."""
        if self.view(identity) is None:
            return None
        text = plain(question)
        own = self.own_sections(identity, snapshot)
        if asks is not None and not own:
            return None  # nothing of their own to show: the documents may still answer
        course, without_course = self.course_in(question, text, snapshot, [s.course_code for s in own])
        period, _ = find(without_course, self._today())
        if asks == OWN_COURSES and (period is None or period.kind not in _DATED):
            return self._sections(identity, snapshot, period if period is not None and period.kind == "TERM" else None, course)
        return self._answer(identity, snapshot, text, period, course, asks == OWN_EXAMS if asks else bool(_EXAM.search(text)))

    def only_schedule_words(self, text: str) -> bool:
        """Every word is a timetable word or a time: nothing in it names a course, a person or a rule."""
        return self._understood(find(text, self._today())[1]) and bool(_TOPIC.search(text))

    @staticmethod
    def _understood(rest: str) -> bool:
        for phrase in _PHRASES:
            rest = _without(rest, phrase)
        return all(word in _VOCABULARY for word in rest.split())

    def _answer(self, identity, snapshot, text, period, course, exam):
        if exam:
            return self._exams(identity, snapshot, text, period, course)
        dated = period is not None and period.kind in _DATED
        if course and not dated:
            return self._sections(identity, snapshot, period, course)
        if period is not None and period.kind == "NEXT":
            return self._next(identity)
        if period is not None and period.kind == "TERM" or period is None and _COURSE_LIST.search(text) and not re.search(
                r"(?<![a-z0-9])lich (?:hoc|day)(?![a-z0-9])", text):
            return self._sections(identity, snapshot, period, None)
        if not dated:
            period = find("tuan nay", self._today())[0]
        return self._events(identity, period, course, snapshot)

    # ------------------------------------------------------------------------------------------------ data
    def _rows(self, identity, start: date, end: date) -> tuple[list[dict], list[dict], bool]:
        """(events, days off, whether any event is simulated) of the asker between two dates, both included."""
        begin = datetime.combine(start, time(), ICT)
        finish = datetime.combine(end + timedelta(days=1), time(), ICT)
        found = self.read(identity, begin.isoformat(), finish.isoformat())
        events = [{**item, "start": _moment(item["starts_at"]), "end": _moment(item["ends_at"])} for item in found.get("items", [])]
        return events, list(found.get("holidays") or []), any(s != "USER" for s in found.get("sources") or [])

    @staticmethod
    def _line(event: Mapping[str, Any], *, dated: bool) -> str:
        when = f"{event['start']:%H:%M}–{event['end']:%H:%M}"
        if dated:
            when = f"{day_label(event['start'].date())}, {when}"
        name = event["course_name"]
        code = f" ({event['course_code']})" if event["kind"] != "PERSONAL" and event.get("course_code") else ""
        kind = " — việc cá nhân" if event["kind"] == "PERSONAL" else ""
        place = f", {event['location_label']}" if event["kind"] == "PERSONAL" and event.get("location_label") else (
            f", phòng {event['location_label']}" if event.get("location_label") else "")
        return f"- {when}: {name}{code}{place}{kind}"

    def _source(self, simulated: bool) -> str:
        return ("Nguồn: trang [Lịch học](/schedule) của bạn" + (f"; {_SIMULATED}." if simulated else "."))

    def _heading(self, identity) -> str:
        return "Lịch dạy của bạn" if self.view(identity) == "TEACHING" else "Lịch của bạn"

    # ------------------------------------------------------------------------------------------------ the answers
    def _events(self, identity, period: Period, course: str | None, snapshot: Snapshot):
        events, holidays, simulated = self._rows(identity, period.start, period.end)
        if period.weekdays and period.kind == "SPAN":
            events = [e for e in events if e["start"].weekday() in period.weekdays]
        if course:
            events = [e for e in events if e.get("course_code") == course]
        wanted = [e for e in events if _in_part(e["start"], period.part)]
        only = f" · {snapshot.courses[course].name}" if course else ""
        lines = [f"**{self._heading(identity)}{only} — {period.label}**"]
        for day_off in holidays:
            lines.append(f"- {day_label(date.fromisoformat(day_off['date']))}: {day_off['name']} (ngày nghỉ theo lịch làm việc)")
        if not wanted:
            lines.append("Bạn không có buổi học, buổi dạy hay lịch thi nào." if self.view(identity) == "TEACHING"
                         else "Bạn không có buổi học hay lịch thi nào.")
            if period.part and events:
                lines.append(f"Trong ngày bạn có buổi khác (không phải buổi {PARTS[period.part]}):")
                lines += [self._line(e, dated=False) for e in events]
            elif period.end >= self._today():
                following = self._following(identity, course)
                if following:
                    lines.append("Buổi gần nhất tiếp theo:")
                    lines.append(self._line(following[0], dated=True))
                    simulated = True
        elif period.kind == "DAY":
            lines += [self._line(e, dated=False) for e in wanted]
        else:
            current = None
            for e in wanted[:40]:
                if e["start"].date() != current:
                    current = e["start"].date()
                    lines.append(f"\n{day_label(current)}")
                lines.append(self._line(e, dated=False))
            if len(wanted) > 40:
                lines.append(f"… và {len(wanted) - 40} buổi nữa ở trang Lịch học.")
        lines.append(("\n" if len(lines) > 2 else "") + self._source(simulated or not events))
        return ("MY_SCHEDULE", "\n".join(lines), {"period": [period.start.isoformat(), period.end.isoformat()], "part": period.part,
                "course_code": course, "events": [e["id"] for e in wanted]}, ())

    def _following(self, identity, course: str | None = None, *, days: int = 120) -> list[dict]:
        now = self.now().astimezone(ICT)
        events, _, _ = self._rows(identity, now.date(), now.date() + timedelta(days=days))
        return [e for e in events if e["start"] > now and e["kind"] != "PERSONAL" and (course is None or e.get("course_code") == course)]

    def _next(self, identity):
        following = self._following(identity)
        lines = [f"**{self._heading(identity)} — sắp tới**"]
        exams = [e for e in following if e["kind"] == "EXAM"]
        classes = [e for e in following if e["kind"] != "EXAM"]
        if not following:
            lines.append("Bạn không có buổi học hay lịch thi nào trong 120 ngày tới.")
        if classes:
            lines += ["Buổi học tiếp theo:" if self.view(identity) == "STUDY" else "Buổi dạy tiếp theo:", self._line(classes[0], dated=True)]
        if exams:
            lines += ["Lịch thi tiếp theo:", self._line(exams[0], dated=True)]
        lines.append(self._source(True))
        return ("MY_SCHEDULE", "\n".join(lines), {"events": [e["id"] for e in (*classes[:1], *exams[:1])]}, ())

    def _exams(self, identity, snapshot: Snapshot, text: str, period: Period | None, course: str | None):
        """Exams of the period; without one, those of the current term. Past exams of the term are named on one line."""
        today = self._today()
        term = None
        if period is not None and period.kind in _DATED:
            start, end, label = period.start, period.end, period.label
        else:
            term = self._term(snapshot, *_asked_term(period))
            if term is None and period is not None and period.school_year:
                return ("MY_EXAMS", f"**Lịch thi của bạn**\n{_no_term(period)} " + self._source(True), {"events": [], "past": [], "course_code": course}, ())
            start, end = (term.starts_on, term.ends_on) if term else (today, today + timedelta(days=200))
            label = (term.name or term.code) if term else "sắp tới"
        events, _, simulated = self._rows(identity, start, end)
        exams = [e for e in events if e["kind"] == "EXAM" and (course is None or e.get("course_code") == course)]
        if period is not None and period.weekdays:
            exams = [e for e in exams if e["start"].weekday() in period.weekdays]
        if _FINAL.search(text) or _MIDTERM.search(text):
            word = "cuoi ky" if _FINAL.search(text) else "giua ky"
            # The published rows name the kind in their title ("Thi cuối kỳ — ..."); a row without a kind is kept.
            exams = [e for e in exams if word in plain(e["course_name"]) or not re.search(r"(?:cuoi|giua) ky", plain(e["course_name"]))]
        now = self.now().astimezone(ICT)
        coming, past = [e for e in exams if e["end"] > now], [e for e in exams if e["end"] <= now]
        only = f" · {snapshot.courses[course].name}" if course else ""
        lines = [f"**Lịch thi của bạn{only} — {label}**"]
        if period is not None and period.kind == "NEXT":
            coming = coming[:1]
            past = []
        if coming:
            lines += [self._line(e, dated=True) + (f". {e['note']}" if e.get("note") else "") for e in coming]
        else:
            lines.append("Bạn không có lịch thi nào" + (" sắp tới" if past else "") + " trong khoảng này.")
        if past and term is not None:
            lines.append("Đã thi: " + "; ".join(f"{e['course_name']} ({e['start']:%d/%m})" for e in past) + ".")
        if not coming and not (period is not None and period.kind == "TERM") and end >= today:   # a named term is answered as asked
            following = [e for e in self._following(identity, course, days=200) if e["kind"] == "EXAM"]
            if following:
                lines += ["Lịch thi gần nhất tiếp theo:", self._line(following[0], dated=True)]
                simulated = True
        lines.append(self._source(simulated or not exams))
        return ("MY_EXAMS", "\n".join(lines), {"events": [e["id"] for e in coming], "past": [e["id"] for e in past], "course_code": course},
                (term.id,) if term else ())

    def _term(self, snapshot: Snapshot, asked: str | None, school_year: int | None = None) -> Term | None:
        """The published term asked for: the one running today (else the next to start), the one after it, or HK1/HK2 by name (of
        the school year the question names; one that is not published is not replaced by another year's)."""
        published = sorted((t for t in snapshot.terms if t.status in ("PUBLISHED", "FINALIZED")), key=lambda t: t.starts_on)
        today = self._today()
        open_terms = [t for t in published if t.ends_on >= today]
        if asked in {"HK1", "HK2"}:
            named = [t for t in published if t.code.upper().replace(" ", "") == asked and school_year in (None, school_year_of(t))]
            return next((t for t in named if t.ends_on >= today), named[-1] if named else None)
        if asked == "NEXT":
            later = [t for t in open_terms if t.starts_on > today]
            return later[0] if later else None
        return open_terms[0] if open_terms else (published[-1] if published else None)

    def _sections(self, identity, snapshot: Snapshot, period: Period | None, course: str | None):
        term = self._term(snapshot, *_asked_term(period))
        teaching = self.view(identity) == "TEACHING"
        heading = "Lớp bạn dạy" if teaching else "Học phần của bạn"
        if term is None:
            return ("MY_COURSES", f"**{heading}**\n{_no_term(period)} "
                    + self._source(True), {"sections": []}, ())
        mine = [s for s in self.own_sections(identity, snapshot) if course is None or s.course_code == course]
        in_term = [s for s in mine if s.term_id == term.id]
        if course and not in_term and mine:  # the course named is the asker's, in another term
            term = next(t for t in snapshot.terms if t.id == mine[0].term_id)
            in_term = [s for s in mine if s.term_id == term.id]
        periods = snapshot.period_sets.get(term.period_set, {})
        rows = []
        for s in sorted(in_term, key=lambda s: s.course_code):
            slots = []
            for m in sorted((m for m in snapshot.meetings if m.section_id == s.id), key=lambda m: (m.weekday, m.period_from)):
                if period is not None and period.weekdays and m.weekday not in period.weekdays:
                    continue
                a, b = periods.get(m.period_from), periods.get(m.period_to)
                hours = f" ({a.starts:%H:%M}–{b.ends:%H:%M})" if a and b else ""
                slots.append(f"{WEEKDAYS[m.weekday]} {period_text(term.period_set, m.period_from, m.period_to)}{hours}, phòng {m.room_code}")
            if slots or not (period is not None and period.weekdays):
                rows.append((s, slots))
        day = f", {', '.join(WEEKDAYS[d] for d in period.weekdays)}" if period is not None and period.weekdays else ""
        lines = [f"**{heading} — {term.name or term.code}{day}**"]
        if not rows:
            lines.append("Bạn chưa có lớp học phần nào" + (" vào ngày này" if day else "") + " trong dữ liệu đăng ký." if not teaching
                         else "Bạn chưa được phân công lớp nào" + (" vào ngày này." if day else "."))
        elif not day and course is None:
            credits = sum(snapshot.courses[s.course_code].credits for s, _ in rows
                          if s.course_code in snapshot.courses and snapshot.courses[s.course_code].counts_toward_credits)
            lines.append(f"{len(rows)} lớp" + ("." if teaching else f", {credits} tín chỉ."))
        for s, slots in rows:
            name = snapshot.courses[s.course_code].name if s.course_code in snapshot.courses else s.course_code
            who = f"; {s.lecturer_name}" if s.lecturer_name and not teaching else ""
            lines.append(f"- {name} (lớp {s.section_code}): {'; '.join(slots) or 'chưa xếp buổi học'}{who}")
        if rows and term.last_teaching_day < self._today() <= term.ends_on:
            lines.append(f"Phần học trên lớp của kỳ này đã kết thúc ngày {term.last_teaching_day:%d/%m/%Y}, hiện là thời gian thi.")
        lines.append(self._source(True))
        return ("MY_COURSES", "\n".join(lines), {"term_id": term.id, "course_code": course, "sections": [s.section_code for s, _ in rows]}, (term.id,))
