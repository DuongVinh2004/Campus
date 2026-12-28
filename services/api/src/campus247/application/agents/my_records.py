"""The asker's OWN absences, marks and averages in chat, and the size of a class they teach or attend: "em nghỉ mấy buổi môn
triết", "điểm môn X của em", "trung bình tích lũy của em", "lớp AI-01 có bao nhiêu sinh viên".

Code recognises the question, reads the same views as the pages (application/records) for the signed-in identity, and writes
the answer. No mark and no absence is ever given to a language model: the answer is code's own text, and it starts with one of
PRIVATE_HEADINGS (my_schedule.py), so the layer drops it from the history that a model reads on later turns.
A question is taken only when every word of it is understood. "Nghỉ quá bao nhiêu buổi thì bị cấm thi" asks for the rule and
goes to the documents. Another student's marks, and those of a whole class, are refused; a lecturer is shown the page of the class. Nothing here writes.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any

from campus247.application.agents.my_schedule import _PHRASES, _POLITE, _SELF, _VOCABULARY, MySchedule, _without, school_year_of
from campus247.application.agents.time_phrases import Period, find, plain
from campus247.application.agents.timetable import Answer
from campus247.application.records.service import AcademicRecords
from campus247.domain.records import attendance as rules
from campus247.domain.records.grading import mark_text
from campus247.domain.records.transcript import average_text
from campus247.domain.training.model import ICT, Snapshot

ABSENCE, MARKS, AVERAGE, SIZE, REFUSED, PAGE = "MY_ABSENCE", "MY_MARKS", "MY_AVERAGE", "CLASS_SIZE", "OTHER_STUDENT", "CLASS_PAGE"
_PRE, _POST = r"(?<![a-z0-9])(?:", r")(?![a-z0-9])"


def _words(pattern: str) -> re.Pattern[str]:
    return re.compile(_PRE + pattern + _POST)


_COUNT = r"(?:may|bao nhieu)"
_ASKS_ABSENCE = _words(rf"(?:nghi|vang)(?: hoc| mat)? (?:het |mat |tong |tat ca )?{_COUNT} (?:buoi|tiet|lan|phan tram)|(?:so )?(?:buoi|tiet|lan) (?:da )?(?:nghi|vang)(?: mat| hoc)?|"
                       rf"(?:ty|ti) le (?:nghi|vang)(?: mat| hoc)?|tinh hinh diem danh|diem danh|(?:di|den|vao) (?:muon|tre) {_COUNT} (?:buoi|tiet|lan)")
_ASKS_AVERAGE = _words(rf"(?:diem )?(?:trung binh|tb)(?: chung)?(?: tich luy| hoc ky| ky| mon)?|diem (?:trung binh |tb )?tich luy|gpa|cpa|"
                       rf"tich luy (?:duoc )?{_COUNT} tin chi|{_COUNT} tin chi tich luy|(?:so )?tin chi (?:da )?tich luy|xep loai hoc luc|hoc luc")
_ASKS_MARKS = _words(r"diem|ket qua hoc tap|ket qua mon|ket qua hoc phan|(?:qua|dat) (?:mon|hoc phan)|truot (?:mon|hoc phan)")
_ASKS_SIZE = _words(rf"si so|{_COUNT} (?:sinh vien|sv|hoc vien|ban|nguoi)|so (?:luong )?(?:sinh vien|sv)")
_ANY = tuple((_ASKS_ABSENCE, _ASKS_AVERAGE, _ASKS_MARKS, _ASKS_SIZE))
# What one may miss is a rule unless a course of one's own is named or it is about what is left ("còn được nghỉ mấy buổi").
_ALLOWANCE = _words(r"(?:duoc|co the|duoc phep|phep|nen) (?:nghi|vang)")
_LEFT = _words(r"con (?:duoc|co the|duoc phep)")
# A transcript on paper is a request to the office, and training points are not marks of a course.
_ELSEWHERE = _words(r"(?:xin|cap|lay|in|nop|lam) (?:\w+ ){0,3}bang diem|ren luyen|phuc khao|diem (?:chuan|san|cong|thuong|xet)|khao sat")
_RULE = _words(r"quy dinh|quy che|dieu kien|neu|xu ly|bi|cam thi|the nao la|cach tinh|tinh nhu|cong thuc|co duoc|hoc bong|tot nghiep|toi da|toi thieu|thi ho|chep bai|gian lan")
# "Xem điểm", "cho em xem điểm danh": whoever asks to be shown marks without a name asks for their own.
_SHOW = re.compile(r"^(?:cho (?:em |minh |toi |tui )?|(?:em |minh |toi |tui )?muon |giup (?:em |minh |toi |tui )?)?(?:xem|tra cuu|tra|kiem tra) ")
_EVERYONE = _words(r"cua (?:\w+ )?(?:ca lop|moi nguoi|cac ban|(?:tat ca |cac |nhung |moi )(?:sinh vien|sv))|diem (?:danh )?ca lop")
_ALSO = ("trung binh", "tich luy", "tin chi", "diem danh", "tinh hinh", "ket qua", "hoc tap", "hoc luc", "xep loai", "bang diem", "phan tram",
         "ty le", "ti le", "vang mat", "si so", "sinh vien", "so luong", "qua trinh", "ca nam", "hien gio", "tong cong", "tat ca", "tu truoc", "bao cao",
         "duoc phep", "co the", "di muon", "di tre", "den muon", "den tre", "vao muon", "vao tre", "tra cuu", "kiem tra", "nhap diem", "ca lop", "hoc vien", "bat dau", "den gio", "toi gio", "tong ket")
_MORE = frozenset("diem nghi vang mat buoi lan gpa cpa tb phep het tong so luong sv chua roi qua dat truot thanh chung nam khoa dao ban nguoi le "
                  "duoc co con sao the nhu bang ca do nay toi gio kia".split())
_FOLLOW = re.compile(r"^(?:(?:the|vay|con|roi|a|u|da|vang|ok)(?![a-z0-9]) ?)+|(?: (?:sao|the nao|nhu nao|a|ah|nhi|ha|nua|thi sao|em|minh|ban|oi|ad))+$")
_POINTS_BACK = _words(r"(?:mon|lop|hoc phan) (?:do|day|ay|nay|kia|vua roi)")
FOLLOW_UP_TURNS = 6


def _percent(x10: int) -> str:
    return f"{x10 // 10},{x10 % 10}%" if x10 % 10 else f"{x10 // 10}%"


class MyRecords:
    """`names_other(identity, question)`: the question is about another student (TimetableAnswers.names_another_student);
    `enabled(feature, identity)`: the switch of the feature for this person."""

    def __init__(self, records: AcademicRecords, *, names_other: Callable[[Any, str], bool], enabled: Callable[[str, Any], bool]):
        self.records, self.names_other, self.enabled = records, names_other, enabled

    # ------------------------------------------------------------------------------------------------- recognition
    def answer(self, identity, question: str, history: Sequence[Any] = ()) -> Answer | None:
        """The answer to a question of these kinds, or None: the usual path then answers."""
        text = plain(question)
        if MySchedule.view(identity) is None or not text or len(text.split()) > 40 or not self.enabled("classes.workspace", identity):
            return None
        asks = [p for p in _ANY if p.search(text)]
        if asks and not _RULE.search(text) and asks != [_ASKS_SIZE] and (
                self.names_other(identity, question) or MySchedule.view(identity) == "STUDY" and _EVERYONE.search(text)):
            return self._refused(identity)
        if _ELSEWHERE.search(text):
            return None
        earlier = [t.content for t in list(history)[-FOLLOW_UP_TURNS:] if t.role == "user"]
        k = self.records.k
        snapshot = k.snapshot(k.store)
        classes = self._classes(identity)
        if not asks:
            return self._same_question(identity, question, text, earlier, snapshot, classes)
        back = _POINTS_BACK.search(text)
        if back is not None:  # "môn đó": the one course the last turns named
            named = next((c for c in (self._named(q, plain(q), snapshot, classes)[0] for q in reversed(earlier)) if c), None)
            if named is None:
                return None
            return self._recognised(identity, text[:back.start()] + " " + text[back.end():], named, snapshot, classes)
        course, rest = self._named(question, text, snapshot, classes)
        return self._recognised(identity, _SHOW.sub("", rest.strip()), course, snapshot, classes, bool(_SHOW.search(text)))

    def _same_question(self, identity, question, text, earlier, snapshot, classes) -> Answer | None:
        """"Còn môn Triết thì sao?" after a question of these kinds."""
        course, rest = self._named(question, text, snapshot, classes)
        left = _FOLLOW.sub(" ", " ".join(rest.split()))
        if course is None or [w for w in left.split() if w not in {"mon", "lop", "hoc", "phan", "thi", "con", "sao"}]:
            return None
        for asked in reversed(earlier):
            before = plain(asked)
            if any(p.search(before) for p in _ANY) and not _ELSEWHERE.search(before):
                return self._recognised(identity, self._named(asked, before, snapshot, classes)[1], course, snapshot, classes)
        return None

    def _classes(self, identity) -> list[dict[str, Any]]:
        """Every class the asker teaches or attends, latest term first."""
        k = self.records.k
        reached = self.records.classes.reached(k.store, identity)
        ties = {"TEACHES", "STUDIES"}
        found = [{**i, "ties": ties & set(reached[i["id"]])} for i in k.classes_where(k.store) if i["id"] in reached]
        return sorted((i for i in found if i["ties"]), key=lambda i: i["starts_on"], reverse=True)

    @staticmethod
    def _named(question: str, text: str, snapshot: Snapshot, classes) -> tuple[str | None, str]:
        """(course code or the id of one class the text names, the text without the name)."""
        for info in classes:
            code = info["section_code"].lower()
            if re.search(_PRE + re.escape(code) + _POST, text):
                return info["id"], _without(text, code)
        codes = [i["course_code"] for i in classes]
        course, rest = MySchedule.course_in(question, text, snapshot, codes)
        if course is not None:
            return course, rest
        # "Trí tuệ nhân tạo" for "Nhập môn trí tuệ nhân tạo": the longest part, two words or more, that only one of these courses has.
        names = {code: plain(snapshot.courses[code].name).split() for code in dict.fromkeys(codes) if code in snapshot.courses}
        for length in range(max(map(len, names.values()), default=0), 1, -1):
            parts = {(code, " ".join(words[at:at + length])) for code, words in names.items() for at in range(len(words) - length + 1)}
            found = {(code, part) for code, part in parts if re.search(_PRE + re.escape(part) + _POST, text)
                     and not all(word in _VOCABULARY or word in _MORE for word in part.split())}
            if found:
                return (min(found)[0], _without(text, min(found)[1])) if len({code for code, _ in found}) == 1 else (None, text)
        return None, text

    def _recognised(self, identity, text: str, named: str | None, snapshot: Snapshot, classes, shown: bool = False) -> Answer | None:
        period, rest = find(" ".join(text.split()), self._today())
        if period is not None and period.kind != "TERM" or not self._understood(rest):
            return None
        mine = bool(_SELF.search(_POLITE.sub(" ", text))) or shown
        if not (mine or named):
            return None
        chosen = [i for i in classes if named in (i["id"], i["course_code"])] if named else []
        term = self._term(period, snapshot)
        if period is not None and term is None:
            return None
        if term:
            chosen = [i for i in chosen if i["term_id"] == term]
        study = [i for i in chosen if "STUDIES" in i["ties"]]
        if _ASKS_SIZE.search(rest):
            return self._size(identity, chosen, classes, term, bool(named))
        if MySchedule.view(identity) != "STUDY" or named and not study:
            return self._class_page(chosen, _ASKS_ABSENCE.search(rest) is not None, identity)
        if _ASKS_ABSENCE.search(rest):
            if not named and _ALLOWANCE.search(rest) and not _LEFT.search(rest) or not self.enabled("classes.attendance", identity):
                return None
            return self._absence(identity, study[0]) if named else self._absences(identity, classes, term)
        if not self.enabled("grades.book" if named else "grades.transcript", identity):
            return None
        if _ASKS_AVERAGE.search(rest) and not named:
            return self._average(identity)
        return self._marks(identity, study[0]) if named else self._term_marks(identity, term)

    @staticmethod
    def _understood(rest: str) -> bool:
        for phrase in (*_ALSO, *_PHRASES):
            rest = _without(rest, phrase)
        return all(word in _VOCABULARY or word in _MORE for word in rest.split())

    def _today(self) -> date:
        return self.records.k.now().astimezone(ICT).date()

    def _term(self, period: Period | None, snapshot: Snapshot) -> str | None:
        """The term asked for: today's, or the last one begun that is called HK1 or HK2. One that has not begun has no records."""
        if period is None:
            return None
        begun = sorted((t for t in snapshot.terms if t.starts_on <= self._today()), key=lambda t: t.starts_on, reverse=True)
        if period.term == "CURRENT":
            return begun[0].id if begun else None
        return next((t.id for t in begun if t.code.upper().replace(" ", "") == period.term
                     and period.school_year in (None, school_year_of(t))), None)

    # ------------------------------------------------------------------------------------------------- the answers
    @staticmethod
    def _refused(identity) -> Answer:
        own = ("Điểm và điểm danh của lớp bạn dạy có ở trang [Lớp của tôi](/classes)." if MySchedule.view(identity) == "TEACHING"
               else "Bạn xem điểm và điểm danh của chính mình ở trang [Kết quả học tập](/grades) và [Lớp của tôi](/classes).")
        return Answer(REFUSED, "Trợ lý không cung cấp điểm, điểm danh hay kết quả học tập của sinh viên khác. " + own, {"refused": True})

    def _class_page(self, chosen: Sequence[Mapping[str, Any]], absence: bool, identity) -> Answer | None:
        """Where a lecturer reads the marks or the attendance of a class they teach. No figure of a student goes through the chat."""
        info = next((i for i in chosen if "TEACHES" in i["ties"]), None)
        if info is None or not self.enabled("classes.attendance" if absence else "grades.book", identity):
            return None
        what, tab = ("Điểm danh", "attendance") if absence else ("Bảng điểm", "grades")
        return Answer(PAGE, f"{what} của lớp {self._title(info)} có ở [trang của lớp](/classes?id={info['id']}&tab={tab}). "
                            "Trợ lý không đọc điểm hay điểm danh của từng sinh viên trong khung chat.", {"class": info["id"]}, (info["term_id"],))

    def _source(self, page: str) -> str:
        return f"\nNguồn: {page}. Đây là dữ liệu mô phỏng trong Campus 24/7, chưa nối hệ thống điểm của HUCE."

    def _title(self, info: Mapping[str, Any]) -> str:
        return f"{info['course_name']} ({info['section_code']}), {self.records.k.term_title(info['term_name'], info['year_code'])}"

    def _absence(self, identity, info) -> Answer:
        view = self.records.attendance.own(identity, info["id"])
        s, unknown = view["summary"], sum(x["state"] == "NO_DATA" for x in view["items"])
        lines = [f"**Điểm danh của bạn: {self._title(info)}**"]
        if not s["present"] + s["late"] + s["excused"] + s["unexcused"]:
            lines.append("Lớp này chưa có buổi nào được điểm danh.")
        else:
            lines += [f"- Vắng không phép: {s['unexcused']} buổi", f"- Vắng có phép: {s['excused']} buổi", f"- Đi muộn: {s['late']} buổi",
                      f"- Thời gian vắng không phép: {_percent(s['percent_x10'])} thời lượng học phần. Quá {view['limit_pct']}% thì học phần nhận điểm F "
                      f"({view['basis']}); vắng có phép không tính vào mức này."]
            if s["percent_x10"] <= view["limit_pct"] * 10 and s["left_sessions"] is not None:
                lines.append(f"- Còn lại: khoảng {s['left_sessions']} buổi trước khi chạm mức này.")
            if unknown:
                lines.append(f"- {unknown} buổi đã qua chưa có điểm danh nên chưa tính.")
        lines.append(self._source(f"[Điểm danh của lớp](/classes?id={info['id']}&tab=attendance)"))
        return Answer(ABSENCE, "\n".join(lines), {"class": info["id"]}, (info["term_id"],))

    def _absences(self, identity, classes, term: str | None) -> Answer | None:
        study = [i for i in classes if "STUDIES" in i["ties"]]
        wanted = term or self.records.k.current_term(sorted(study, key=lambda i: i["starts_on"]))
        study = [i for i in study if i["term_id"] == wanted]
        if not study:
            return None
        rows = []
        for info in study:
            s = self.records.attendance.own(identity, info["id"])["summary"]
            rows.append((s["percent_x10"], info["course_name"], s["unexcused"], s["excused"], s["late"]))
        lines = [f"**Điểm danh của bạn: {self.records.k.term_title(study[0]['term_name'], study[0]['year_code'])}**"]
        lines += [f"- {name}: vắng không phép {without} buổi ({_percent(x10)} thời lượng), có phép {allowed} buổi" + (f", đi muộn {late} buổi" if late else "")
                  for x10, name, without, allowed, late in sorted(rows, key=lambda r: (-r[0], r[1]))]
        lines += [f"Vắng không phép quá {self.records.attendance.limit():g}% thời lượng một học phần thì học phần đó nhận điểm F ({rules.BASIS}).", self._source("trang [Lớp của tôi](/classes)")]
        return Answer(ABSENCE, "\n".join(lines), {"classes": [i["id"] for i in study]}, (wanted,) if wanted else ())

    def _marks(self, identity, info) -> Answer:
        view = self.records.transcript.in_class(identity, info["id"])
        lines, result = [f"**Điểm của bạn: {self._title(info)}**"], view["result"]
        names = {c["key"]: f"{c['label']} ({c['weight_pct']}%)" for c in (view["scheme"] or {"components": []})["components"]}
        if result:
            score = f"{mark_text(result['score_x10'])} ({result['letter']})" if result["score_x10"] is not None else f"{result['letter']} ({result['standing_label']})"
            lines.append(f"- Điểm học phần: {score}")
        lines += [f"- {names[key]}: {mark_text(mark)}" for key, mark in view["marks"].items() if mark is not None and key in names]
        if view["status"] == "WAITING":
            lines.append("Lớp này chưa công bố điểm nào. Điểm học phần có sau khi Phòng Đào tạo công bố.")
        elif view["status"] == "SHARED":
            lines.append("Đây là điểm quá trình giảng viên đã cho xem, có thể còn thay đổi. Điểm học phần có sau khi Phòng Đào tạo công bố.")
        lines.append(self._source(f"[Điểm của lớp](/classes?id={info['id']}&tab=grades)"))
        return Answer(MARKS, "\n".join(lines), {"class": info["id"]}, (info["term_id"],))

    def _term_marks(self, identity, term: str | None) -> Answer:
        view = self.records.transcript.mine(identity)
        if term is not None:
            view["terms"] = [t for t in view["terms"] if t["term_id"] == term]
        if not view["terms"]:
            return Answer(MARKS, "**Điểm của bạn**\nChưa có học phần nào được công bố điểm" + (" trong học kỳ này." if term else ".")
                          + self._source("trang [Kết quả học tập](/grades)"))
        shown = view["terms"][0]
        lines = [f"**Điểm của bạn: {self.records.k.term_title(shown['term_name'], shown['year_code'])}**"]
        lines += [f"- {x['course_name']}: " + (f"{mark_text(x['score_x10'])} ({x['letter']})" if x["score_x10"] is not None else f"{x['letter']} ({x['standing_label']})")
                  for x in shown["items"]]
        lines += [f"Trung bình học kỳ: {average_text(shown['average_x100'])}. Học phần chưa có trong danh sách là chưa công bố điểm.",
                  self._source("trang [Kết quả học tập](/grades)")]
        return Answer(MARKS, "\n".join(lines), {"items": len(shown["items"])}, (shown["term_id"],))

    def _average(self, identity) -> Answer:
        view = self.records.transcript.mine(identity)
        lines = ["**Kết quả học tập của bạn**"]
        if view["average_x100"] is None:
            lines.append("Chưa có điểm học phần nào được công bố nên chưa tính được trung bình.")
        else:
            rank = f", xếp loại {view['rank']}" if view["rank"] else ""
            lines += [f"- Trung bình tích lũy: {average_text(view['average_x100'])}{rank}", f"- Tín chỉ tích lũy: {view['earned_credits']}"]
            lines += [f"- {self.records.k.term_title(t['term_name'], t['year_code'])}: trung bình {average_text(t['average_x100'])}" for t in view["terms"]]
            lines.append(f"Chỉ tính các học phần có trong Campus 24/7, từ {view['since']} ({view['basis']}).")
        lines.append(self._source("trang [Kết quả học tập](/grades)"))
        return Answer(AVERAGE, "\n".join(lines), {})

    def _size(self, identity, chosen, classes, term: str | None, named: bool) -> Answer | None:
        """How many students a class of the asker's has; without a class, each class they teach this term."""
        k = self.records.k
        if not named:
            taught = [i for i in classes if "TEACHES" in i["ties"]]
            wanted = term or k.current_term(sorted(taught, key=lambda i: i["starts_on"]))
            chosen = [i for i in taught if i["term_id"] == wanted]
        elif chosen and term is None:
            chosen = [i for i in chosen if i["term_id"] == chosen[0]["term_id"]]
        if not chosen:
            return None
        sizes = [(i, len(k.class_list(k.store, i["id"]))) for i in chosen]
        lines = [f"**Sĩ số lớp học phần: {k.term_title(chosen[0]['term_name'], chosen[0]['year_code'])}**"]
        lines += [f"- [{i['section_code']}](/classes?id={i['id']}&tab=students), {i['course_name']}: {n} sinh viên" for i, n in sizes]
        lines.append(self._source("danh sách lớp ở trang [Lớp của tôi](/classes)"))
        return Answer(SIZE, "\n".join(lines), {"classes": [i["id"] for i in chosen]}, (chosen[0]["term_id"],))
