"""Timetable answers of the assistant (plan §9 row 6): questions about the PUBLISHED timetable, answered by code.

The assistant used to say it could not read schedules. With the simulated training office in place, six kinds of question
have an answer that code can work out from the published timetable alone:
  SECTION   "lớp học phần IT3080-66IT1 học ở đâu, khi nào"         meetings (day, periods, times, room, weeks) and exams
  COURSE    "học phần IT3080 có những lớp nào kỳ này"               the open sections of the course in the current term(s)
  ROOM      "phòng H3-301 có lớp gì thứ 3"                         the sections meeting in that room (on that day)
  LECTURER  "giảng viên Lê Minh Châu dạy lớp nào"                  the sections assigned to that lecturer
  ROUND     "đợt đăng ký môn học kỳ này mở đến khi nào"            planned dates and open/closed state of the round
  CREDITS   "tôi đăng ký được tối đa bao nhiêu tín chỉ"            QĐ 1486 Điều 7.3 with the student's programme figures
A question about another student's registration or timetable is refused (OTHER_STUDENT). The asker's own timetable, exams and
registered sections are answered by application/agents/my_schedule.py (MY_SCHEDULE, MY_EXAMS, MY_COURSES).
A follow-up is resolved from the conversation by code: "lớp đó", "môn này", "phòng đó", "thầy ấy" take the code or name the
last turns were about, and "còn thứ 5?" repeats the previous question with the new time.

Model proposes, code decides: here nothing is proposed by a model at all. Recognition is a fixed set of phrases plus a
lookup of the codes and names that exist in the data (a section, room, course or lecturer is recognised only when it is
really in the timetable; ROUND and CREDITS, which name no such code, are recognised only when every word of the question
is understood, so a question that also asks about something else goes to the cited regulations), the facts come from the training tables through application/training/reads.py, and the answer
text is a template over those facts. Only PUBLISHED or FINALIZED terms are read; a code that exists only in a term still
being planned gets "chưa công bố", never its details. A student sees their own registration status, nobody else's.
Every answer names the term it comes from and says the data is simulated.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from campus247.application.agents.my_schedule import MySchedule
from campus247.application.agents.schedule_reader import OTHER_STUDENT
from campus247.application.agents.time_phrases import Period, day_label, find, mentions, plain
from campus247.application.training.reads import TimetableReader, load_rooms
from campus247.domain.training import rules
from campus247.domain.training.model import ICT, Meeting, Round, Section, Snapshot, Term
from campus247.domain.training.periods import period_text
from campus247.domain.training.rules import weeks_text
from campus247.domain.training.timetable import snapshot_sessions

PUBLISHED = ("PUBLISHED", "FINALIZED")
WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
SIMULATED = ("Đây là dữ liệu mô phỏng của Phòng Đào tạo mô phỏng trong Campus 24/7, không phải thời khóa biểu chính thức "
             "của HUCE.")
EXAM_LABELS = {"MIDTERM": "Thi giữa kỳ", "FINAL": "Thi cuối kỳ"}
ENROLMENT_LABELS = {"ACTIVE": "bạn đã đăng ký lớp này", "CANCELLED": "bạn đã hủy đăng ký lớp này",
                    "WITHDRAWN": "bạn đã rút lớp này"}
_TITLES = re.compile(r"^(?:(?:gs|pgs|ts|ths|ks|cn)\.?\s*)+", re.IGNORECASE)


def fold(text: str) -> str:
    """Lower case without Vietnamese marks, one space between words ("Thứ 3" -> "thu 3")."""
    plain = "".join(c for c in unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
                    if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9\-.]+", " ", plain).split())


@lru_cache(maxsize=65536)
def _fold_name(name: str) -> str:
    """fold() of a name of the directory or the catalog, not of a question: the same few thousand on every turn."""
    return fold(name)


def _has(folded: str, *phrases: str) -> bool:
    # `p in folded` first: a pattern for each of thousands of names is compiled again on every turn otherwise.
    return any(p in folded and re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", folded) for p in phrases)


# ------------------------------------------------------------------------------------------------ recognition phrases
_OTHER_STUDENT = ("ban cung lop", "cua ban ay", "cua ban do", "cua no", "cua sinh vien khac", "cua ban khac", "cua nguoi khac",
                  "cua mot sinh vien khac", "cua mot ban khac")
# "Sinh viên khác học những lớp nào" looks someone up; "sinh viên khác khoa có được đăng ký không" asks for a rule.
_OTHER_LOOKUP = re.compile(r"(?<![a-z0-9])(?:sinh vien|ban|nguoi) khac (?:(?:trong|cung) lop )?(?:da |dang )?(?:hoc|dang ky|co) "
                           r"(?:nhung |cac )?(?:gi|lop nao|lop gi|mon nao|mon gi|bao nhieu|lop|mon)(?![a-z0-9])")
_SCHEDULE_TOPIC = ("lich", "lich hoc", "thoi khoa bieu", "tkb", "dang ky", "hoc lop", "hoc mon", "lop nao", "mon nao", "tin chi",
                   "hoc gi", "hoc o dau", "hoc phan")
_CREDIT_WORDS = ("toi da", "toi thieu", "bao nhieu", "gioi han", "it nhat", "nhieu nhat", "muc", "max", "min")
_ROUND_ACTION = ("mo", "dong", "den khi nao", "bao gio", "khi nao", "han", "het han", "ket thuc", "luc nao", "den ngay",
                 "con mo", "da mo", "thoi gian")
# The whole vocabulary of a credit-limit question and of a registration-round question. A word outside it (học phí, học
# bổng, cảnh báo, hè, quy chế, học lại ...) means the question is about something these two answers do not cover. Phrases
# are taken out first, so "tối thiểu" is understood while "thiếu" is not.
_ASKING = frozenset("""em toi minh ban sinh vien cho hoi xin voi a ah ad oi nhe nhi vay la co khong duoc phep can phai trong mot moi
    cua va nay hien tai nao gi may da dang se tro ly giup biet muon ma so luong the thoi hoc dang ky ki phan mon""".split())
_CREDIT_PHRASES = ("tin chi", "toi da", "toi thieu", "bao nhieu", "gioi han", "it nhat", "nhieu nhat", "khoi luong", "bay gio")
_CREDIT_VOCABULARY = _ASKING | {"muc", "max", "min"}
_PER_COURSE = ("mot mon", "moi mon", "mon nay", "mot hoc phan", "moi hoc phan", "hoc phan nay")
_ROUND_PHRASES = ("bao gio", "bay gio", "bat dau", "ket thuc", "nguyen vong", "thoi han", "thoi gian", "ke hoach", "hom nay",
                  "ngay mai")
_ROUND_VOCABULARY = _ASKING | frozenset("dot lop rut bot han chot mo dong den tu khi luc ngay thang gio con chua het sap".split())
_NUMBERING = re.compile(r"(?:hk)?[123]|i{1,3}|20\d\d(?:-20\d\d)?|\d{7,10}|-")  # term, school year, the asker's own code
# Subjects a question about a section, course, room or lecturer can carry that the timetable does not answer.
_ELSEWHERE = ("hoc phi", "le phi", "bao nhieu tien", "hoc bong", "canh bao", "tot nghiep", "tien quyet", "dieu kien", "bang diem",
              "diem thi", "xem diem", "tinh diem", "bao nhieu diem", "diem qua trinh", "phuc khao", "qua mon", "hoc lai", "tai lieu",
              "giao trinh", "de cuong", "quy che", "quy dinh", "thu tuc", "duoc mien", "mien hoc", "vang mat", "nghi hoc",
              "tuong duong", "thay the", "bao nhieu tin chi", "may tin chi", "so tin chi", "may chieu", "dieu hoa", "bi hong",
              "bao hong")
_ROOM_WORDS = ("lop", "ai hoc", "lich", "mon", "tiet", "buoi", "hoc gi", "co hoc", "ai day", "trong", "ban")
_WEEKDAY_WORDS = {0: ("thu 2", "thu hai"), 1: ("thu 3", "thu ba"), 2: ("thu 4", "thu tu"), 3: ("thu 5", "thu nam"),
                  4: ("thu 6", "thu sau"), 5: ("thu 7", "thu bay"), 6: ("chu nhat", "cn")}
_LECTURER_WORDS = ("giang vien", "gv", "thay", "co giao", "giao vien", "ts", "ths", "pgs")
_TEACH_WORDS = ("day", "phu trach", "giang", "lop nao", "lop gi", "mon nao", "lich day")
_SECTION_WORDS = ("lop hoc phan", "lop", "hoc o dau", "o dau", "khi nao", "phong nao", "gio nao", "tiet", "lich", "hoc", "thi")
_COURSE_WORDS = ("lop nao", "nhung lop", "may lop", "bao nhieu lop", "lop gi", "co lop", "mo lop", "cac lop", "lich hoc",
                 "hoc o dau", "hoc khi nao", "khi nao hoc", "hoc phong nao", "hoc vao")
_EXAM_WHEN = re.compile(r"(?<![a-z0-9])(?:lich thi|thi (?:cuoi ky |giua ky |cuoi ki |giua ki )?(?:vao )?(?:hom nao|ngay nao|khi nao|luc nao|bao gio|"
                        r"o dau|phong nao|may gio|thu may)|(?:khi nao|bao gio|hom nao|ngay nao|luc nao) (?:thi )?thi)(?![a-z0-9])")
# What a follow-up points back to, and the words around a bare time ("thế còn thứ 5 thì sao ạ").
_POINTER = re.compile(r"(?<![a-z0-9])(?<!cac )(?<!nhung )(?<!may )(?P<what>lop hoc phan|lop|mon hoc|mon|hoc phan|phong|thay giao|co giao|giang vien|thay|co) "
                      r"(?P<which>do|day|ay|nay|kia|vua roi|vua nay|tren)(?![a-z0-9])")
_BEFORE_TIME = re.compile(r"^(?:(?:the|vay|con|roi|a|u|uh|um|da|vang|ok|oke)(?![a-z0-9]) ?)*")
_AFTER_TIME = re.compile(r"(?: (?:thi|sao|the nao|nhu nao|a|ah|nhi|ha|nhe|nua|co khong|khong|em|minh|ban|oi|ad))*$")
# The marks these words carry when they point at something: "cô đó" is a person, "có đồ (án)" is not.
_POINTING = {"lop": "lớp", "hoc": "học", "phan": "phần", "mon": "môn", "phong": "phòng", "thay": "thầy", "giao": "giáo", "co": "cô",
             "giang": "giảng", "vien": "viên", "do": "đó", "day": "đấy đây", "ay": "ấy", "nay": "này nãy", "kia": "kia", "vua": "vừa",
             "roi": "rồi", "tren": "trên"}
# "co"/"thay" typed without marks are "có", "thay đổi" far more often than a teacher, unless what follows is about teaching.
_TEACHER_NEXT = frozenset({"day", "giang", "phu", "len", "co", "la", "a"})
# With a name that is not itself a word before a noun ("có những lớp"), words of time and place follow a teacher as well.
_AFTER_TEACHER = _TEACHER_NEXT | frozenset("tuan hom ky hoc thu dang chu o phong tiet sang chieu toi mai ngay buoi nay trong lich lop mon nao".split())
_BEFORE_NOUN = frozenset({"nhung", "may", "cac"})
MAX_ROOM_DAYS = 14
FOLLOW_UP_TURNS = 6  # how far back a follow-up may look


def _marks(word: str) -> tuple[str, ...]:
    """The marks of a word whatever syllable letter they sit on, so "hoà" and "hòa" are the same spelling."""
    return tuple(sorted(c for c in unicodedata.normalize("NFD", word.lower()) if unicodedata.combining(c) or c == "đ"))


def _typed_as(typed: str, meant: str) -> bool:
    """`typed` can be the word `meant`: the same letters, with the same marks or with none at all."""
    return fold(typed) == fold(meant) and _marks(typed) in ((), _marks(meant))


def _words(question: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", question).lower())


def _says(question: str, name: str) -> bool:
    """The question names this person: each word with its marks, or without any."""
    typed, wanted = _words(question), _words(name)
    return any(all(_typed_as(a, b) for a, b in zip(typed[i:], wanted, strict=False)) for i in range(len(typed) - len(wanted) + 1))


def _calls_teacher(question: str, title: str, given: str) -> bool:
    """"cô Nhung", "thầy giáo Huy", "giảng viên Lan": the title and the given name next to each other, as typed."""
    typed, wanted = _words(question), [*_words(title), given.lower()]
    for i in range(len(typed) - len(wanted) + 1):
        window = typed[i:i + len(wanted)]
        if not all(_typed_as(a, b) for a, b in zip(window, wanted, strict=True)):
            continue
        after = typed[i + len(wanted)] if i + len(wanted) < len(typed) else None
        if window[0] in {"co", "thay"} and len(window) == 2 and after is not None and (
                fold(after) not in (_TEACHER_NEXT if fold(given) in _BEFORE_NOUN else _AFTER_TEACHER)):
            continue
        return True
    return False


def _really_points(question: str, pointer: re.Match) -> bool:
    """The pointer read from the text without marks is one in the question as typed too."""
    typed, wanted = _words(question), pointer.group(0).split()
    for i in range(len(typed) - len(wanted) + 1):
        window = typed[i:i + len(wanted)]
        if all(any(_typed_as(a, meant) for meant in _POINTING[b].split()) for a, b in zip(window, wanted, strict=True)):
            after = typed[i + len(wanted)] if i + len(wanted) < len(typed) else None
            if not (window[0] in {"co", "thay"} and len(window) == 2 and after is not None and (
                    fold(after) not in (_AFTER_TEACHER if window[0] == "thay" else _TEACHER_NEXT))):
                return True
    return False


def _cuts_a_longer_name(question: str, name: str, longer: Iterable[str]) -> bool:
    """Every place the question has `name` lies inside a longer name: "Học máy" in "Khoa học máy tính" is not that course."""
    typed, wanted = [fold(w) for w in _words(question)], [fold(w) for w in _words(name)]
    held = [[fold(w) for w in _words(x)] for x in longer]
    held = [x for x in held if len(x) > len(wanted) and any(x[k:k + len(wanted)] == wanted for k in range(len(x) - len(wanted) + 1))]
    free = False
    for i in range(len(typed) - len(wanted) + 1):
        if typed[i:i + len(wanted)] != wanted:
            continue
        inside = wanted[0] == "hoc" and i > 0 and typed[i - 1] == "khoa"  # "khoa học" is one word
        inside = inside or any(typed[j:j + len(x)] == x and j <= i and i + len(wanted) <= j + len(x)
                               for x in held for j in range(max(0, i - len(x) + 1), i + 1))
        free = free or not inside
    return not free


def _understood(folded: str, phrases: Sequence[str], vocabulary: frozenset[str]) -> bool:
    """Every word of the question belongs to the phrases, the vocabulary or a term number."""
    rest = folded.replace(".", " ")
    for phrase in phrases:
        rest = re.sub(r"(?<![a-z0-9])" + phrase + r"(?![a-z0-9])", " ", rest)
    return all(word in vocabulary or _NUMBERING.fullmatch(word) for word in rest.split())


def _asks_credit_limit(folded: str) -> bool:
    return (_has(folded, "tin chi") and _has(folded, *_CREDIT_WORDS)
            and _has(folded, "dang ky", "dang ki", "hoc ky", "hoc ki", "ky nay", "duoc hoc") and not _has(folded, *_PER_COURSE)
            and _understood(folded, _CREDIT_PHRASES, _CREDIT_VOCABULARY))


def _elsewhere(folded: str, *names: str) -> bool:
    """The question is about something other than the timetable, the given course and lecturer names left out."""
    for name in names:
        folded = folded.replace(name, " ") if name else folded
    return _has(folded, *_ELSEWHERE)


@dataclass(frozen=True)
class Answer:
    kind: str  # SECTION | COURSE | ROOM | LECTURER | ROUND | CREDITS | MY_* | OTHER_STUDENT | NOT_PUBLISHED | NOT_FOUND
    text: str
    facts: Mapping[str, Any] = field(default_factory=dict)
    term_ids: tuple[str, ...] = ()


def _num(value: float) -> str:
    """Vietnamese decimal comma, at most two decimals: 13.333 -> "13,33", 30.0 -> "30"."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


@lru_cache(maxsize=8192)
def _plain_name(name: str) -> str:
    return fold(_TITLES.sub("", (name or "").strip()))


class TimetableAnswers:
    """Answers over a TrainingService's store. `service` gives the store, the clock, the permission check and the
    student registration read (registration_current); nothing here writes."""

    def __init__(self, service, schedule=None):
        """`schedule` is CampusOpsService.list_schedule (the asker's own rows); without it only the published timetable answers."""
        self.service = service
        self.store = service.store
        self._timetable = TimetableReader()
        self.mine = MySchedule(schedule, now=self._now) if schedule is not None else None

    # ------------------------------------------------------------------------------------------------ entry point
    def answer(self, identity, question: str, history: Sequence[Any] = ()) -> Answer | None:
        """The answer to a timetable question, or None when the question is not one of the kinds above (the usual path
        then answers it). `history` holds the earlier turns of the conversation (role, content), oldest first."""
        if not fold(question) or not self._allowed(identity):
            return None
        snapshot = self._timetable.load(self.store, getattr(identity, "student_code", None) or None)
        if history:
            pointed = self._pointed(snapshot, question, history)
            if pointed is not None:
                return self._recognise(identity, snapshot, pointed)
        found = self._recognise(identity, snapshot, question)
        if found is not None or not history:
            return found
        return (self._same_question_new_time(identity, snapshot, question, history)
                or self._same_subject_new_question(identity, snapshot, question, history))

    def own_schedule(self, identity, question: str, asks: str | None = None) -> Answer | None:
        """The asker's own schedule for a turn a model already called a personal-schedule request (`asks`: which kind)."""
        if self.mine is None or not self._allowed(identity):
            return None
        snapshot, folded = self._timetable.load(self.store, getattr(identity, "student_code", None) or None), fold(question)
        if self._about_other_student(identity, question, folded) or asks == OTHER_STUDENT:
            return self._refused_other_student() if asks is not None else None
        if _elsewhere(folded):
            return None
        found = self.mine.best_effort(identity, snapshot, question, asks)
        return Answer(*found) if found else None

    @staticmethod
    def _refused_other_student() -> Answer:
        return Answer("OTHER_STUDENT", "Trợ lý không cung cấp thông tin đăng ký học phần hay thời khóa biểu của sinh viên khác. "
                      "Bạn chỉ xem được đăng ký và lịch học của chính mình ở trang [Đăng ký học phần](/registration) và "
                      "[Lịch học](/schedule).", {"refused": True})

    def _allowed(self, identity) -> bool:
        allows = getattr(self.service, "allows", None)
        return allows is None or bool(allows("training.view_plan", identity))

    # ------------------------------------------------------------------------------------------------ follow-ups
    def _pointed(self, snapshot: Snapshot, question: str, history: Sequence[Any]) -> str | None:
        """The question with "lớp đó" / "môn này" / "phòng đó" / "thầy ấy" replaced by what the last turns were about; None
        when it points at nothing, or at more than one thing."""
        text = plain(question)
        pointer = _POINTER.search(text)
        if pointer is None or not _really_points(question, pointer):
            return None
        what = pointer.group("what")
        named = self._last_named(snapshot, "LOP" if what.startswith("lop") else "MON" if what in {"mon", "mon hoc", "hoc phan"}
                                 else "PHONG" if what == "phong" else "GV", history)
        if named is None:
            return None
        keep = {"LOP": "lop ", "MON": "mon ", "PHONG": "phong ", "GV": "giang vien "}[named[0]]
        return " ".join((text[:pointer.start()] + keep + named[1] + " " + text[pointer.end():]).split())

    def _last_named(self, snapshot: Snapshot, kind: str, history: Sequence[Any]) -> tuple[str, str] | None:
        sections = {s.section_code.upper(): s for s in snapshot.sections}
        rooms = set(load_rooms(self.store)) if kind == "PHONG" else set()
        for turn in reversed(list(history)[-FOLLOW_UP_TURNS:]):
            folded = fold(turn.content)
            tokens = {t.upper() for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)+|[a-z]{0,4}\d{3,6}[a-z]?", folded)}
            if kind == "LOP":
                found = {code for code in tokens if code in sections}
            elif kind == "MON":
                found = set(self._courses(snapshot, folded, tokens, turn.content)) or {sections[c].course_code for c in tokens if c in sections}
            elif kind == "PHONG":
                found = {code for code in rooms if code.upper() in tokens}
                if len(found) > 1 and turn.role == "assistant":  # a section's class room comes before its exam rooms
                    found = {min(found, key=lambda code: turn.content.upper().find(code.upper()))}
            else:
                found = {_plain_name(name) for name in self._lecturers(snapshot, folded, turn.content)}
            if len(found) == 1:
                return kind, found.pop().lower()
            if len(found) > 1 and turn.role == "user":
                return None
        return None

    def _same_question_new_time(self, identity, snapshot: Snapshot, question: str, history: Sequence[Any]) -> Answer | None:
        """"Còn thứ 5 thì sao?": only a time, so the last timetable question is asked again with this time."""
        text = _AFTER_TIME.sub("", _BEFORE_TIME.sub("", plain(question))).strip()
        period, rest = find(text, self._today())
        if not text or period is None or rest:
            return None
        for turn in reversed(list(history)[-FOLLOW_UP_TURNS:]):
            if turn.role != "user":
                continue
            base = find(plain(turn.content), self._today())[1]
            if not _AFTER_TIME.sub("", _BEFORE_TIME.sub("", base)).strip():
                continue  # another bare time: the question itself is further back
            return self._recognise(identity, snapshot, f"{base} {text}")
        return None

    def _same_subject_new_question(self, identity, snapshot: Snapshot, question: str, history: Sequence[Any]) -> Answer | None:
        """"Lớp X học phòng nào?" then "còn thi thì hôm nào?": a short timetable question that names nothing keeps the subject of
        the timetable question right before it."""
        text = _BEFORE_TIME.sub("", plain(question)).strip()
        last = next((t for t in reversed(list(history)) if t.role == "user"), None)
        if self.mine is None or last is None or not 1 <= len(text.split()) <= 8 or not self.mine.only_schedule_words(text):
            return None
        before = self._recognise(identity, snapshot, last.content)
        if before is None:
            return None
        if before.kind.startswith("MY_"):
            found = self.mine.best_effort(identity, snapshot, text)
            return Answer(*found) if found else None
        subject = {"SECTION": "LOP", "COURSE": "MON"}.get(before.kind)
        named = self._last_named(snapshot, subject, (last,)) if subject else None
        return self._recognise(identity, snapshot, f"{'lop' if subject == 'LOP' else 'mon'} {named[1]} {text}") if named else None

    def _recognise(self, identity, snapshot: Snapshot, question: str) -> Answer | None:
        folded = fold(question)
        if self._about_other_student(identity, question, folded):
            return self._refused_other_student()
        if _asks_credit_limit(folded):
            return self._credits(identity, snapshot)
        round_kind = self._round_kind(folded)
        if round_kind:
            return self._round(snapshot, round_kind)
        own = self.mine.recognise(identity, snapshot, question) if self.mine is not None else None
        if own is not None:
            return Answer(*own)
        period = find(plain(question), self._today())[0]
        tokens = {t.upper() for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)+|[a-z]{0,4}\d{3,6}[a-z]?", folded)}
        sections = [s for s in snapshot.sections if s.section_code.upper() in tokens]
        if sections and not _elsewhere(folded):
            return self._section(identity, snapshot, sections)
        if _has(folded, "phong") and _has(folded, *_ROOM_WORDS) and not _elsewhere(folded):
            rooms = sorted(code for code in load_rooms(self.store) if code.upper() in tokens)
            if rooms:
                return self._room(snapshot, rooms[0], self._weekday(folded), period)
        lecturers = self._lecturers(snapshot, folded, question)
        if lecturers and _has(folded, *_TEACH_WORDS) and not _elsewhere(folded, *map(_plain_name, lecturers)):
            return self._lecturer(snapshot, lecturers)
        courses = self._courses(snapshot, folded, tokens, question)
        named = [fold(snapshot.courses[c].name) for c in courses if c in snapshot.courses]
        asks_exam = bool(_EXAM_WHEN.search(plain(question)))
        if courses and (asks_exam or _has(folded, *_COURSE_WORDS)) and not _elsewhere(folded, *named):
            return self._course(identity, snapshot, courses[0], exams=asks_exam)
        # A code that looks like a section, asked about as a section, but found nowhere in the timetable.
        code_like = sorted(t for t in tokens if "-" in t)
        if code_like and not _elsewhere(folded) and _has(folded, "lop hoc phan") and _has(folded, "o dau", "khi nao", "lich", "phong nao", "gio nao", "tiet"):
            return Answer("NOT_FOUND", f"Không tìm thấy lớp học phần {code_like[0]} trong thời khóa biểu đã công bố. Bạn kiểm tra lại "
                          "mã lớp (ví dụ IT3080-66IT1) hoặc xem danh sách lớp ở trang [Đăng ký học phần](/registration). " + SIMULATED,
                          {"code": code_like[0]})
        return None

    # ------------------------------------------------------------------------------------------------ helpers
    def _now(self) -> datetime:
        clock = getattr(self.service, "clock", None)
        return clock() if clock else datetime.now(ICT)

    def _today(self) -> date:
        return self._now().astimezone(ICT).date()

    def _published(self, snapshot: Snapshot) -> list[Term]:
        return [t for t in snapshot.terms if t.status in PUBLISHED]

    def _current(self, snapshot: Snapshot) -> list[Term]:
        """Published terms not yet over ("kỳ này"); when every published term is over, the latest one."""
        published = self._published(snapshot)
        today = self._today()
        current = [t for t in published if t.ends_on >= today]
        return current or published[-1:]

    @staticmethod
    def _source(terms: Sequence[Term]) -> str:
        named = "; ".join(f"{t.name or t.code} (công bố {_day(t.published_at.astimezone(ICT).date())})" if t.published_at
                          else (t.name or t.code) for t in terms)
        return f"Nguồn: thời khóa biểu đã công bố của {named}. {SIMULATED}"

    def _not_published(self, kind: str, label: str, terms: Sequence[Term]) -> Answer:
        names = ", ".join(sorted({t.name or t.code for t in terms}))
        return Answer("NOT_PUBLISHED", f"Thời khóa biểu {names} chưa công bố nên trợ lý chưa trả lời về {label}. Khi Phòng Đào tạo "
                      f"công bố, bạn hỏi lại hoặc xem ở trang [Lịch học](/schedule). {SIMULATED}",
                      {"asked": kind, "label": label, "terms": sorted({t.id for t in terms})})

    def _student_code(self, identity) -> str | None:
        roles = {str(r) for r in getattr(identity, "roles", ()) or ()}
        return getattr(identity, "student_code", None) if "STUDENT" in roles else None

    def _about_other_student(self, identity, question: str, folded: str) -> bool:
        return _has(folded, *_SCHEDULE_TOPIC) and self.names_another_student(identity, question)

    def names_another_student(self, identity, question: str) -> bool:
        """The question speaks of a student who is not the asker: by code, by name, or as "bạn ấy"."""
        folded = fold(question)
        own_code = (self._student_code(identity) or "").lower()
        students = list(self.service.students() if getattr(self.service, "students", None) else [])
        own_name = next((_fold_name(s.get("display_name") or "") for s in students if (s.get("student_code") or "").lower() == own_code), "")
        if any(code != own_code for code in re.findall(r"(?<![a-z0-9-])\d{7,10}(?![a-z0-9-])", folded)):
            return True
        for s in students:
            name = _fold_name(s.get("display_name") or "")
            if len(name.split()) >= 2 and name != own_name and _has(folded, name):
                return True
        if _has(folded, *_OTHER_STUDENT) or _OTHER_LOOKUP.search(folded):
            return True
        # "lịch học của bạn Lan": a name (capital letter, then small letters) right after "bạn". "Bạn ơi", "bạn đăng ký"
        # and "sinh viên K71" are not names; a student named after "sinh viên" is caught by the directory above. The
        # assistant itself ("bạn Trợ lý") and whoever is being called ("bạn Lan ơi, ...") are not asked about.
        called = re.sub(r"(?i)(?<!\w)bạn\s+(?:trợ\s+lý|(?-i:[A-ZÀ-ỸĐ]\w*(?:\s+[A-ZÀ-ỸĐ]\w*){0,3})\s+ơi)(?!\w)", " ", question)
        return any(word[:1].isupper() and word[1:].islower() and word[1:].isalpha()
                   for word in re.findall(r"(?i)(?<!\w)bạn\s+(\w+)", called))

    @staticmethod
    def _round_kind(folded: str) -> str | None:
        if not _has(folded, *_ROUND_ACTION) or not _understood(folded, _ROUND_PHRASES, _ROUND_VOCABULARY):
            return None
        if re.search(r"(?<![a-z0-9])dot \d", folded):  # "đợt 1" is a numbered round of the school's own notices
            return None
        if _has(folded, "rut bot", "rut hoc phan", "rut mon", "dot rut"):
            # Without a round or a term it asks what the regulation allows, not when this term's round is.
            return "WITHDRAW" if _has(folded, "dot", "ky nay") or re.search(r"hk ?[123]|hoc ky [123i]", folded) else None
        if _has(folded, "nguyen vong"):
            return "WISH_ENROL" if _has(folded, "dang ky lop nguyen vong", "lop nguyen vong") else "WISH_COLLECT"
        enrol = _has(folded, "dot dang ky", "han dang ky", "thoi han dang ky", "thoi gian dang ky", "dang ky mon", "dang ky hoc phan")
        return "ENROL" if enrol and _has(folded, "dot", "han", "thoi gian", "mo", "dong") else None

    @staticmethod
    def _weekday(folded: str) -> int | None:
        for weekday, words in _WEEKDAY_WORDS.items():
            if _has(folded, *words):
                return weekday
        return None

    def _lecturers(self, snapshot: Snapshot, folded: str, question: str) -> list[str]:
        """Lecturer names of published sections found in the question: the full name (titles dropped), its last two
        words, or its last word right after "thầy"/"cô"/"giảng viên". Marks count when they were typed: "có những" is not "cô Nhung"."""
        names = sorted({s.lecturer_name for s in snapshot.sections if s.lecturer_name})
        full = [n for n in names if len(_plain_name(n).split()) >= 2 and _has(folded, _plain_name(n))
                and _says(question, _TITLES.sub("", n.strip()))]
        if full:
            return full
        tail = [n for n in names if len(_plain_name(n).split()) >= 3 and _has(folded, " ".join(_plain_name(n).split()[-2:]))
                and _says(question, " ".join(n.split()[-2:]))]
        if tail:
            return tail
        titles = ("thầy", "cô", "thầy giáo", "cô giáo", "giảng viên", "gv", "giáo viên")
        return [n for n in names if _plain_name(n) and _has(folded, _plain_name(n).split()[-1])
                and any(_calls_teacher(question, title, n.split()[-1]) for title in titles)]

    def _courses(self, snapshot: Snapshot, folded: str, tokens: set[str], question: str | None = None) -> list[str]:
        offered = {s.course_code for s in snapshot.sections}
        by_code = [c for c in sorted(offered) if c.upper() in tokens]
        if by_code:
            return by_code
        by_name = [c for c in sorted(offered) if c in snapshot.courses and len(_fold_name(snapshot.courses[c].name).split()) >= 2
                   and _has(folded, _fold_name(snapshot.courses[c].name)) and (question is None or mentions(question, snapshot.courses[c].name))]
        if by_name and question is not None:
            programmes = [r["name"] for r in self.store.query("SELECT DISTINCT name FROM trn_curricula WHERE deleted_at IS NULL")]
            by_name = [c for c in by_name if not _cuts_a_longer_name(question, snapshot.courses[c].name, programmes)]
        return sorted(by_name, key=lambda c: -len(snapshot.courses[c].name))

    def _meeting_line(self, snapshot: Snapshot, term: Term, meeting: Meeting) -> dict[str, Any]:
        periods = snapshot.period_sets.get(term.period_set, {})
        starts = periods.get(meeting.period_from)
        ends = periods.get(meeting.period_to)
        weeks = sorted(meeting.weeks)
        return {"weekday": meeting.weekday, "period_from": meeting.period_from, "period_to": meeting.period_to,
                "slot": period_text(term.period_set, meeting.period_from, meeting.period_to),
                "starts": starts.starts.strftime("%H:%M") if starts else None, "ends": ends.ends.strftime("%H:%M") if ends else None,
                "room": meeting.room_code, "weeks": weeks, "kind": meeting.kind,
                "first_day": term.day(weeks[0], meeting.weekday).isoformat() if weeks else None,
                "last_day": term.day(weeks[-1], meeting.weekday).isoformat() if weeks else None,
                "changed_weeks": sorted(c.week for c in meeting.changes)}

    @staticmethod
    def _meeting_text(m: Mapping[str, Any]) -> str:
        time = f" ({m['starts']}–{m['ends']})" if m["starts"] and m["ends"] else ""
        span = (f", từ {_day(date.fromisoformat(m['first_day']))} đến {_day(date.fromisoformat(m['last_day']))}"
                if m["first_day"] else "")
        changed = f"; có điều chỉnh ở tuần {weeks_text(m['changed_weeks'])}" if m["changed_weeks"] else ""
        return (f"{WEEKDAYS[m['weekday']]}, {m['slot']}{time}, phòng {m['room']}, "
                f"tuần {weeks_text(m['weeks'])}{span}{changed}")

    def _enrolment(self, snapshot: Snapshot, identity, section_ids: Iterable[str]) -> dict[str, str]:
        """{section id: status} of the asker's own registrations; empty for anyone but a student."""
        code = self._student_code(identity)
        if not code:
            return {}
        wanted = set(section_ids)
        return {e.section_id: e.status for e in snapshot.enrolments if e.student_code == code and e.section_id in wanted}

    # ------------------------------------------------------------------------------------------------ the six answers
    def _section(self, identity, snapshot: Snapshot, sections: list[Section]) -> Answer:
        terms = {t.id: t for t in snapshot.terms}
        published = [s for s in sections if terms[s.term_id].status in PUBLISHED]
        if not published:
            return self._not_published("SECTION", f"lớp học phần {sections[0].section_code}", [terms[s.term_id] for s in sections])
        current = {t.id for t in self._current(snapshot)}
        section = min(published, key=lambda s: (s.term_id not in current, -terms[s.term_id].starts_on.toordinal()))
        term = terms[section.term_id]
        course = snapshot.courses.get(section.course_code)
        meetings = [self._meeting_line(snapshot, term, m) for m in snapshot.meetings if m.section_id == section.id]
        exams = [{"kind": x.kind, "starts_at": x.starts_at.astimezone(ICT).isoformat(), "ends_at": x.ends_at.astimezone(ICT).isoformat(),
                  "rooms": [r for r, _ in x.rooms]} for x in snapshot.exams if x.section_id == section.id]
        mine = self._enrolment(snapshot, identity, [section.id]).get(section.id)
        facts = {"section_code": section.section_code, "course_code": section.course_code,
                 "course_name": course.name if course else "", "term_id": term.id, "status": section.status,
                 "lecturer": section.lecturer_name or None, "meetings": meetings, "exams": exams, "my_status": mine}
        title = f"**Lớp {section.section_code}** · {facts['course_name'] or section.course_code} ({term.name or term.code})"
        lines = [title]
        if section.status != "OPEN":
            lines.append("Lớp này không còn mở (đã hủy hoặc tạm dừng) trong thời khóa biểu đã công bố.")
        lines += [f"- {self._meeting_text(m)}" for m in meetings] or ["- Lớp chưa có buổi học trong thời khóa biểu."]
        for x in exams:
            start, end = datetime.fromisoformat(x["starts_at"]), datetime.fromisoformat(x["ends_at"])
            lines.append(f"- {EXAM_LABELS.get(x['kind'], 'Thi')}: {_day(start.date())} {start:%H:%M}–{end:%H:%M}, phòng "
                         f"{', '.join(x['rooms'])}")
        lines.append(f"Giảng viên: {section.lecturer_name}." if section.lecturer_name else "Lớp chưa có giảng viên được phân công.")
        if mine:
            lines.append(f"Theo dữ liệu đăng ký, {ENROLMENT_LABELS.get(mine, 'bạn có đăng ký lớp này (' + mine + ')')}.")
        lines.append(self._source([term]))
        return Answer("SECTION", "\n".join(lines), facts, (term.id,))

    def _course(self, identity, snapshot: Snapshot, course_code: str, *, exams: bool = False) -> Answer:
        terms = {t.id: t for t in snapshot.terms}
        course = snapshot.courses.get(course_code)
        label = f"học phần {course_code}" + (f" ({course.name})" if course else "")
        current = self._current(snapshot)
        current_ids = {t.id for t in current}
        sections = [s for s in snapshot.sections if s.course_code == course_code and s.term_id in current_ids and s.status == "OPEN"]
        if not sections:
            planned = [terms[s.term_id] for s in snapshot.sections if s.course_code == course_code and terms[s.term_id].status not in PUBLISHED]
            if planned:
                return self._not_published("COURSE", label, planned)
            if not current:
                return Answer("NOT_PUBLISHED", "Thời khóa biểu chưa công bố: chưa có học kỳ nào được Phòng Đào tạo công bố. " + SIMULATED, {"asked": "COURSE"})
            return Answer("COURSE", f"Thời khóa biểu đã công bố không có lớp nào của {label}. " + self._source(current),
                          {"course_code": course_code, "sections": []}, tuple(sorted(current_ids)))
        mine = self._enrolment(snapshot, identity, [s.id for s in sections])
        rows = []
        for s in sorted(sections, key=lambda s: (terms[s.term_id].starts_on, s.section_code)):
            meetings = [self._meeting_line(snapshot, terms[s.term_id], m) for m in snapshot.meetings if m.section_id == s.id]
            rows.append({"section_code": s.section_code, "term_id": s.term_id, "lecturer": s.lecturer_name or None,
                         "meetings": meetings, "target_classes": list(s.target_classes), "my_status": mine.get(s.id),
                         "exams": [f"{EXAM_LABELS.get(x.kind, 'Thi').lower()} {x.starts_at.astimezone(ICT):%H:%M %d/%m/%Y}, phòng "
                                   f"{', '.join(room for room, _ in x.rooms)}"
                                   for x in sorted(snapshot.exams, key=lambda x: x.starts_at) if x.section_id == s.id] if exams else []})
        lines = [f"**{label[0].upper() + label[1:]}** có {len(rows)} lớp trong thời khóa biểu đã công bố:"]
        for r in rows:
            when = "; ".join(f"{WEEKDAYS[m['weekday']]} {m['slot']} phòng {m['room']}"
                             for m in r["meetings"]) or "chưa xếp buổi học"
            extra = f" — {ENROLMENT_LABELS[r['my_status']]}" if r["my_status"] in ENROLMENT_LABELS else ""
            lecturer = f", {r['lecturer']}" if r["lecturer"] else ""
            if exams:
                when = "; ".join(r["exams"]) or "chưa có lịch thi"
            lines.append(f"- {r['section_code']}: {when}{lecturer}{extra}")
        if self._student_code(identity):
            lines.append("Đăng ký hoặc xem chỗ còn trống ở trang [Đăng ký học phần](/registration).")
        used = [terms[i] for i in sorted({r["term_id"] for r in rows}, key=lambda i: terms[i].starts_on)]
        lines.append(self._source(used))
        return Answer("COURSE", "\n".join(lines), {"course_code": course_code, "sections": rows}, tuple(t.id for t in used))

    def _room(self, snapshot: Snapshot, room: str, weekday: int | None, period: Period | None = None) -> Answer:
        """The weekly pattern of a room (of the weekdays named), or what really meets there on the dates the question names."""
        on = period.start if period is not None and period.kind == "DAY" and not period.pattern else None
        if period is not None and period.kind in {"SPAN", "WEEK"} and not period.pattern and period.start and period.end:
            days = [period.start + timedelta(days=n) for n in range((period.end - period.start).days + 1)]
            days = [d for d in days if not period.weekdays or d.weekday() in period.weekdays]
            if 1 < len(days) <= MAX_ROOM_DAYS:
                return self._room_days(snapshot, room, days, period.label)
            if len(days) > MAX_ROOM_DAYS:
                weekly = self._room(snapshot, room, None, None)
                return replace(weekly, text=weekly.text + f"\nBạn hỏi {period.label}, dài hơn {MAX_ROOM_DAYS} ngày, nên trên đây là lịch hằng tuần của phòng. "
                               "Hỏi một khoảng ngắn hơn để xem từng ngày.")
        weekday = on.weekday() if on else weekday
        wanted = set(period.weekdays) if period is not None and period.weekdays and not on else {weekday} if weekday is not None else set()
        current = self._current(snapshot)
        if not current:
            return Answer("NOT_PUBLISHED", "Thời khóa biểu chưa công bố: chưa có học kỳ nào được Phòng Đào tạo công bố. " + SIMULATED, {"asked": "ROOM"})
        terms = {t.id: t for t in current}
        open_sections = {s.id: s for s in snapshot.sections if s.term_id in terms and s.status == "OPEN"}
        rows = []
        # On a date: what is held there that day, sessions moved or made up into the room included, those moved away or called off not.
        there: dict[str, list[Any]] = {}
        for x in [x for held in snapshot_sessions(snapshot).values() for x in held if x.day == on and x.room_code == room] if on else ():
            there.setdefault(x.meeting_id, []).append(x)
        for m in snapshot.meetings:
            s = open_sections.get(m.section_id)
            if s is None or (m.id not in there if on else m.room_code != room or (wanted and m.weekday not in wanted)):
                continue
            shown = [m]
            if on:
                hours = snapshot.period_sets.get(terms[s.term_id].period_set, {}).values()
                shown = []
                for held in there[m.id]:  # its own session of that day and one that is made up there are two lessons
                    start, end = held.starts_at.astimezone(ICT).time(), held.ends_at.astimezone(ICT).time()
                    shown.append(m if all(held.meeting_key != m.key(c.week) for c in m.changes) else replace(
                        m, weekday=on.weekday(), room_code=room, weeks=frozenset({held.week}), changes=(),
                        period_from=next((p.no for p in hours if p.starts == start), m.period_from), period_to=next((p.no for p in hours if p.ends == end), m.period_to)))
            rows += [{"section_code": s.section_code, "course_code": s.course_code, "term_id": s.term_id, **self._meeting_line(snapshot, terms[s.term_id], one)} for one in shown]
        rows.sort(key=lambda r: (r["weekday"], r["period_from"], r["section_code"]))
        day = f" vào {day_label(on)}" if on else f" vào {', '.join(WEEKDAYS[d] for d in sorted(wanted))}" if wanted else ""
        if not rows:
            return Answer("ROOM", f"Phòng {room} không có lớp nào{day} trong thời khóa biểu đã công bố. " + self._source(current),
                          {"room": room, "weekday": weekday, "classes": []}, tuple(terms))
        lines = [f"**Phòng {room}**{day} có {len(rows)} buổi học trong thời khóa biểu đã công bố:"]
        for r in rows:
            course = snapshot.courses.get(r["course_code"])
            lines.append(f"- {r['section_code']} ({course.name if course else r['course_code']}): {self._meeting_text(r)}")
        lines.append("Phòng trống theo giờ xem ở trang [Phòng học](/rooms).")
        lines.append(self._source([terms[i] for i in sorted({r['term_id'] for r in rows}, key=lambda i: terms[i].starts_on)]))
        return Answer("ROOM", "\n".join(lines), {"room": room, "weekday": weekday, "classes": rows}, tuple(sorted({r["term_id"] for r in rows})))

    def _room_days(self, snapshot: Snapshot, room: str, days: Sequence[date], label: str) -> Answer:
        """A room over several dates: each day as `_room` answers it, days without a class named together."""
        found = [(d, self._room(snapshot, room, None, Period("DAY", "", d, d))) for d in days]
        if found[0][1].kind == "NOT_PUBLISHED":
            return found[0][1]
        held = [(d, a) for d, a in found if a.facts["classes"]]
        terms = tuple(sorted({t for _, a in (held or found) for t in a.term_ids}))
        source = self._source([t for t in snapshot.terms if t.id in terms])
        facts = {"room": room, "days": [d.isoformat() for d in days], "classes": [c for _, a in held for c in a.facts["classes"]]}
        if not held:
            return Answer("ROOM", f"Phòng {room} không có lớp nào ({label}) trong thời khóa biểu đã công bố. {source}", facts, terms)
        lines = [f"**Phòng {room}**, {label}:"]
        for d, a in held:
            lines += [f"\n{day_label(d)}", *(line for line in a.text.split("\n") if line.startswith("- "))]
        if len(held) < len(days):
            lines.append("\nCác ngày còn lại không có lớp.")
        return Answer("ROOM", "\n".join([*lines, "", "Phòng trống theo giờ xem ở trang [Phòng học](/rooms).", source]), facts, terms)

    def _lecturer(self, snapshot: Snapshot, names: list[str]) -> Answer:
        current = self._current(snapshot)
        terms = {t.id: t for t in current}
        if len(names) > 1:
            return Answer("LECTURER", "Có nhiều giảng viên trùng tên trong thời khóa biểu: " + "; ".join(names)
                          + ". Bạn ghi rõ họ tên để trợ lý tra đúng người.", {"candidates": names})
        name = names[0]
        sections = sorted((s for s in snapshot.sections if s.lecturer_name == name and s.term_id in terms and s.status == "OPEN"),
                          key=lambda s: (terms[s.term_id].starts_on, s.section_code))
        rows = [{"section_code": s.section_code, "course_code": s.course_code, "term_id": s.term_id,
                 "meetings": [self._meeting_line(snapshot, terms[s.term_id], m) for m in snapshot.meetings if m.section_id == s.id]}
                for s in sections]
        if not rows:
            return Answer("LECTURER", f"{name} không có lớp nào trong thời khóa biểu đã công bố của học kỳ hiện tại. "
                          + (self._source(current) if current else SIMULATED), {"lecturer": name, "sections": []}, tuple(terms))
        lines = [f"**{name}** dạy {len(rows)} lớp trong thời khóa biểu đã công bố:"]
        for r in rows:
            course = snapshot.courses.get(r["course_code"])
            when = "; ".join(f"{WEEKDAYS[m['weekday']]} {m['slot']} phòng {m['room']}" for m in r["meetings"])
            lines.append(f"- {r['section_code']} ({course.name if course else r['course_code']}): {when or 'chưa xếp buổi học'}")
        lines.append(self._source([terms[i] for i in sorted({r['term_id'] for r in rows}, key=lambda i: terms[i].starts_on)]))
        return Answer("LECTURER", "\n".join(lines), {"lecturer": name, "sections": rows}, tuple(sorted({r["term_id"] for r in rows})))

    def _round(self, snapshot: Snapshot, kind: str) -> Answer:
        label = rules.ROUND_LABELS[kind]
        current = self._current(snapshot)
        if not current:
            return Answer("NOT_PUBLISHED", f"Thời khóa biểu chưa công bố (chưa có học kỳ nào được Phòng Đào tạo công bố) nên chưa có đợt {label} để trả lời. " + SIMULATED,
                          {"asked": "ROUND", "kind": kind})
        now = self._now()
        ids = [t.id for t in current]
        marks = ",".join("?" * len(ids))
        found = self.store.query(f"""SELECT * FROM trn_rounds WHERE term_id IN ({marks}) AND kind=? AND deleted_at IS NULL
                                     ORDER BY planned_from""", (*ids, kind))
        terms = {t.id: t for t in current}
        if not found:
            names = ", ".join(t.name or t.code for t in current)
            return Answer("ROUND", f"{names} chưa có đợt {label} nào. " + self._source(current),
                          {"kind": kind, "rounds": []}, tuple(ids))
        rows, lines = [], []
        for r in found:
            rnd = Round(r["kind"], datetime.fromisoformat(r["opened_at"]) if r["opened_at"] else None,
                        datetime.fromisoformat(r["closed_at"]) if r["closed_at"] else None,
                        date.fromisoformat(r["planned_from"]), date.fromisoformat(r["planned_to"]))
            state = "OPEN" if rnd.is_open(now) else "CLOSED" if rnd.closed_at and rnd.closed_at <= now else "NOT_OPENED"
            rows.append({"term_id": r["term_id"], "kind": kind, "state": state, "planned_from": r["planned_from"],
                         "planned_to": r["planned_to"], "opened_at": r["opened_at"], "closed_at": r["closed_at"]})
            term = terms[r["term_id"]]
            planned = f"từ {_day(rnd.planned_from)} đến hết {_day(rnd.planned_to)}"
            if state == "OPEN":
                text = f"đang mở; theo kế hoạch mở {planned}"
            elif state == "CLOSED":
                text = f"đã đóng lúc {rnd.closed_at.astimezone(ICT):%H:%M} ngày {_day(rnd.closed_at.astimezone(ICT).date())} (kế hoạch {planned})"
            else:
                text = f"chưa mở; dự kiến {planned}"
            lines.append(f"- Đợt {label} {term.name or term.code}: {text}.")
        tail = "Đăng ký ở trang [Đăng ký học phần](/registration) khi đợt đang mở."
        used = [terms[i] for i in dict.fromkeys(r["term_id"] for r in rows)]
        text = "\n".join([*lines, tail, self._source(used)])
        return Answer("ROUND", text, {"kind": kind, "rounds": rows}, tuple(ids))

    def _credits(self, identity, snapshot: Snapshot) -> Answer:
        rule = ("Theo QĐ 1486 Điều 7.3, khối lượng học tập trung bình một học kỳ bằng tổng tín chỉ tích lũy của chương trình chia "
                "cho số học kỳ; mỗi học kỳ sinh viên đăng ký tối thiểu 2/3 và tối đa 3/2 mức trung bình đó.")
        if not self._student_code(identity):
            return Answer("CREDITS", rule + " Con số cụ thể tính theo chương trình đào tạo của từng sinh viên.", {"student": False})
        try:
            current = self.service.registration_current(identity)
        except Exception:  # noqa: BLE001 -- no registration record: the rule without figures
            current = {}
        limits, program = current.get("limits"), current.get("program")
        if not limits or not program:
            return Answer("CREDITS", rule + " Dữ liệu mô phỏng chưa có chương trình đào tạo của bạn nên trợ lý chưa tính được con số "
                          "cụ thể. " + SIMULATED, {"student": True, "limits": None})
        row = self.store.one("SELECT semesters FROM trn_curricula WHERE id=?", (program["id"],))
        semesters = int(row["semesters"]) if row else 0
        counted = round(limits["average"] * semesters) if semesters else None
        exact = rules.credit_limits(counted, semesters) if counted else None
        average = exact.average if exact else limits["average"]
        minimum = exact.minimum if exact else limits["minimum"]
        maximum = exact.maximum if exact else limits["maximum"]
        enrolled = [{"term_id": t["id"], "term": t.get("name") or t.get("code"), "credits": t.get("credits", 0)}
                    for t in current.get("terms", [])]
        facts = {"student": True, "program": f"{program['program_code']} {program['cohort']}", "counted_credits": counted,
                 "semesters": semesters or None, "average": round(average, 2), "minimum": round(minimum, 2),
                 "maximum": round(maximum, 2), "basis": "QĐ 1486 Điều 7.3", "enrolled": enrolled}
        how = (f"{counted} tín chỉ ÷ {semesters} học kỳ = {_num(average)} tín chỉ" if counted
               else f"{_num(average)} tín chỉ")
        lines = [f"Bạn đăng ký được **tối đa {_num(maximum)} tín chỉ** và cần tối thiểu {_num(minimum)} tín chỉ mỗi học kỳ.",
                 (f"Cách tính (QĐ 1486 Điều 7.3): chương trình {program['name']} ({program['program_code']} {program['cohort']}) có "
                  f"khối lượng trung bình {how}; tối thiểu 2/3 × {_num(average)} = {_num(minimum)}; tối đa 3/2 × {_num(average)} = "
                  f"{_num(maximum)}. Học phần chứng chỉ không tính vào tổng này (Điều 3.2b).")]
        lines += [f"- {e['term']}: bạn đang có {_num(e['credits'])} tín chỉ đăng ký." for e in enrolled]
        lines.append("Xem và sửa đăng ký ở trang [Đăng ký học phần](/registration). " + SIMULATED)
        return Answer("CREDITS", "\n".join(lines), facts, tuple(e["term_id"] for e in enrolled))
