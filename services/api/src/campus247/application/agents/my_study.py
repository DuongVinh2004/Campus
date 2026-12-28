"""The asker's own progress, advisor, exam number and coursework in chat: "em còn bao nhiêu tín chỉ", "em có bị cảnh báo học tập không",
"cố vấn của em là ai", "số báo danh của em", "bài tập nào sắp hết hạn".

As my_records.py: code recognises the question, reads the views of the pages and writes the answer, which starts with one of
PRIVATE_HEADINGS so no model ever reads it. A question is taken only when the whole of it is one of these forms: "Bị cảnh báo học tập mấy lần thì bị
buộc thôi học" asks for the rule and goes to the documents.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from campus247.application.agents.my_schedule import _POLITE
from campus247.application.agents.time_phrases import plain
from campus247.application.agents.timetable import Answer
from campus247.application.records.advising import CONDITION_TEXT
from campus247.application.records.service import AcademicRecords
from campus247.domain.records import programme as p
from campus247.domain.training.model import ICT

PROGRESS, WARNING, ADVISOR, SEAT, WORK = "MY_PROGRESS", "MY_WARNING", "MY_ADVISOR", "MY_EXAM_SEAT", "MY_ASSIGNMENTS"
_ME = r"(?:em|minh|toi|tui|ban than)"
_OF = rf"(?: cua {_ME})?"
_FORMS: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple((kind, feature, re.compile(pattern)) for kind, feature, pattern in (
    (PROGRESS, "grades.programme", rf"(?:{_ME} )?con (?:thieu |phai hoc |no )?(?:bao nhieu|may) tin chi(?: nua)?(?: (?:thi |de |moi )?(?:ra truong|tot nghiep|xong chuong trinh|du))?"),
    (PROGRESS, "grades.programme", rf"(?:{_ME} )?con (?:phai hoc |thieu )?(?:nhung |cac )?(?:mon|hoc phan) (?:nao|gi)(?: nua)?(?: (?:thi |de |moi )?(?:ra truong|tot nghiep|xong chuong trinh))?"),
    (PROGRESS, "grades.programme", rf"(?:(?:xem )?tien do (?:hoc tap|chuong trinh|hoc){_OF}|{_ME} (?:da )?hoc duoc bao nhieu phan tram(?: chuong trinh)?)"),
    (WARNING, "grades.programme", rf"{_ME} (?:co )?(?:dang )?(?:bi|sap bi|nguy co bi|co nguy co bi) canh bao(?: hoc tap| hoc vu)?(?: khong| chua| ko)?"),
    (WARNING, "grades.programme", rf"(?:tinh trang |xem )?canh bao (?:hoc tap|hoc vu) cua {_ME}"),
    (ADVISOR, "advising.workspace", rf"(?:ai la )?(?:co van(?: hoc tap)?|giao vien chu nhiem|gvcn|chu nhiem)(?: lop)?(?: cua)? (?:lop )?{_ME}(?: la ai| ten gi| la thay nao| la co nao)?"),
    (SEAT, "exams.lists", rf"(?:xem )?(?:so bao danh|sbd)(?: thi)?{_OF}(?: la (?:gi|bao nhieu|may))?"),
    (WORK, "classes.assignments", rf"(?:{_ME} )?(?:con |co )?(?:nhung |cac )?bai tap(?: nao| gi)?{_OF}(?: (?:chua nop|sap het han|can nop|phai nop|sap den han|chua lam))(?: khong)?"),
    (WORK, "classes.assignments", rf"{_ME} (?:con|co) (?:bao nhieu|may|nhung|cac)? ?bai tap(?: nao)?(?: chua nop| can nop| phai nop)?(?: khong)?"),
))
_EDGE = re.compile(r"^(?:(?:da|a|oi|alo|vay|the|chao ban|hien tai|hien gio|bay gio)(?![a-z0-9]) ?)+|(?: (?:a|ah|nhi|ha|vay|the|voi|ban|ad|hien tai|hien gio|bay gio|khong a))+$")


_MARKS = re.compile(r"([\\`*\[\]()<>#|~!])")


def said(text: Any) -> str:
    """What somebody typed, inside an answer in Markdown: shown as typed, never a link or a heading."""
    return _MARKS.sub(r"\\\1", " ".join(str(text or "").split())).replace("://", ":\u200b//").replace("www.", "www\u200b.")


class MyStudy:
    """`enabled(feature, identity)`: the switch of the feature for this person."""

    def __init__(self, records: AcademicRecords, *, enabled: Any):
        self.records, self.enabled = records, enabled

    def answer(self, identity: Any, question: str, history: Sequence[Any] = ()) -> Answer | None:
        if not identity.has_role("STUDENT"):
            return None
        text = _EDGE.sub("", " ".join(_POLITE.sub(" ", plain(question)).split())).strip()
        kind = next((kind for kind, feature, form in _FORMS if form.fullmatch(text) and self.enabled(feature, identity)), None)
        if kind is None:
            return None
        return {PROGRESS: self._progress, WARNING: self._warning, ADVISOR: self._advisor, SEAT: self._seat, WORK: self._work}[kind](identity)

    @staticmethod
    def _source(page: str) -> str:
        return f"\nNguồn: {page}. Đây là dữ liệu mô phỏng trong Campus 24/7, chưa nối hệ thống của HUCE."

    def _progress(self, identity: Any) -> Answer:
        view = self.records.programme.mine(identity)
        lines = ["**Tiến độ học tập của bạn**"]
        if view["programme"] is None:
            lines += [f"- Tín chỉ đã tích lũy: {view['earned_credits']}", "Chưa có chương trình đào tạo của khóa bạn trong hệ thống nên chưa biết còn phải học gì."]
        else:
            lines += [f"- Đã tích lũy {view['earned_credits']}/{view['total_credits']} tín chỉ ({view['percent']}%), còn {max(view['total_credits'] - view['earned_credits'], view['required_left'] or 0, 0)} tín chỉ.",
                      f"- Riêng học phần bắt buộc còn {view['required_left']} tín chỉ."]
            if view["since"]:
                lines.append(f"- Chỉ tính kết quả từ {self.records.k.term_title(view['since']['term_name'], view['since']['year_code'])}; kết quả các kỳ trước chưa có ở đây.")
            again = [x["course_name"] for s in view["semesters"] for x in s["items"] if x["state"] == p.FAILED]
            if again:
                lines.append(f"- Cần học lại: {', '.join(again[:8])}{'…' if len(again) > 8 else ''}.")
            if view["programme"]["simulated"]:
                lines.append("Chương trình này là dữ liệu mô phỏng.")
        return Answer(PROGRESS, "\n".join([*lines, self._source("trang [Chương trình của tôi](/programme)")]), {})

    def _warning(self, identity: Any) -> Answer:
        w = self.records.programme.mine(identity)["warning"]
        lines = ["**Tình hình học tập của bạn theo điều kiện cảnh báo**"]
        if w is None:
            lines.append("Chưa có học kỳ nào công bố điểm nên chưa đối chiếu được.")
        else:
            term = self.records.k.term_title(w["term_name"], w["year_code"])
            touched = [CONDITION_TEXT[c["code"]].lower() for c in w["conditions"] if c["touched"]]
            lines.append({p.TOUCHED: f"Số liệu {term} chạm điều kiện: {'; '.join(touched)}.", p.CLEAR: f"Số liệu {term} không chạm điều kiện nào.",
                          p.OPEN: f"Chưa đủ kết quả để xét: {term} còn {w['waiting']} học phần chưa công bố điểm."}.get(w["status"], "Hiện chưa đối chiếu được với quy chế."))
            if w["why"]:
                lines.append({"NO_RULE": "Quy tắc cảnh báo học tập chưa được công bố trên hệ thống.",
                              "OTHER_COHORT": "Quy chế 1486 áp dụng cho khóa tuyển sinh từ năm 2022; hệ thống chưa có quy định của khóa bạn.",
                              "NO_COHORT": "Tài khoản của bạn chưa ghi khóa nên chưa biết áp dụng quy chế nào.", "HISTORY": "Kết quả các kỳ trước của bạn chưa có ở đây.",
                              "NO_PROGRAMME": "Chưa có chương trình của khóa bạn nên chưa biết trình độ năm thứ mấy."}.get(w["why"], "Còn thiếu số liệu để xét."))
            lines.append(f"Đây là đối chiếu số liệu với {w['basis']}, không phải quyết định. Trường mới là nơi quyết định cảnh báo học tập.")
        return Answer(WARNING, "\n".join([*lines, self._source("trang [Chương trình của tôi](/programme)")]), {})

    def _advisor(self, identity: Any) -> Answer:
        found = self.records.advising.for_student(identity)
        line = "Lớp bạn chưa có cố vấn học tập trong hệ thống." if found is None else (
            f"{said(found['display_name'])}. " + (f"Liên hệ: {said(found['contact'])}." if found["contact"] else "Cố vấn chưa ghi cách liên hệ."))
        return Answer(ADVISOR, "\n".join(["**Cố vấn học tập của bạn**", line, self._source("trang [Chương trình của tôi](/programme)")]), {})

    def _seat(self, identity: Any) -> Answer:
        coming = [x for x in self.records.exam_lists.mine(identity)["items"] if not x["past"]]
        lines = ["**Số báo danh của bạn**"]
        for x in coming[:12]:
            when = f"{datetime.fromisoformat(x['starts_at']).astimezone(ICT):%H:%M ngày %d/%m/%Y}"
            lines.append(f"- {x['course_name']}, {x['kind_label'].lower()}, {when}: " + ("chưa có số báo danh" if not x["candidate_no"] else f"số {x['candidate_no']}, " + ("phòng thi vừa đổi, chờ Phòng Đào tạo xếp lại" if x["moved"] else f"phòng {x['room_code']}")))
        if not coming:
            lines.append("Bạn không có kỳ thi nào sắp tới.")
        return Answer(SEAT, "\n".join([*lines, self._source("trang [Lịch và danh sách thi](/exams)")]), {"items": len(coming)})

    def _work(self, identity: Any) -> Answer:
        open_ones = sorted((x for x in self.records.assignments.listed(identity)["items"] if x["phase"] != "OVER" and not x["mine"]["attempts"] and not x["mine"]["returned_at"]), key=lambda x: x["due_at"])
        lines = ["**Bài tập của bạn chưa nộp**"]
        for x in open_ones[:12]:
            when = f"{datetime.fromisoformat(x['due_at']).astimezone(ICT):%H:%M ngày %d/%m/%Y}"
            lines.append(f"- [{said(x['title'])}](/classes?id={x['section_id']}&tab=assignments&assignment={x['id']}), {x['course_name']}: hạn {when}" + (", đã quá hạn, còn nhận muộn" if x["phase"] == "LATE" else ""))
        if not open_ones:
            lines.append("Bạn không còn bài tập nào chưa nộp mà còn hạn.")
        return Answer(WORK, "\n".join([*lines, self._source("thẻ Bài tập ở trang [Lớp của tôi](/classes)")]), {"items": len(open_ones)})


class OwnRecords:
    """Both readers as the one the layer asks: marks and absences first, then progress, advisor, exams and coursework."""

    def __init__(self, *readers: Any):
        self.readers = readers

    def answer(self, identity: Any, question: str, history: Sequence[Any] = ()) -> Answer | None:
        return next((found for reader in self.readers if (found := reader.answer(identity, question, history)) is not None), None)
