"""The class records as one object: the parts share one kernel, so a write of any part is previewed and confirmed the same way."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.records.attendance import Attendance
from campus247.application.records.classes import Classes
from campus247.application.records.gradebook import Gradebook
from campus247.application.records.kernel import Records
from campus247.application.records.leave import Leave
from campus247.application.records.publishing import Publishing
from campus247.application.records.student_record import StudentRecords
from campus247.application.records.transcript import Transcript
from campus247.application.records.waiting import Waiting

CLASS_ACTIONS = frozenset({"attendance.save", "leave.create", "leave.cancel", "leave.decide"})
GRADE_ACTIONS = frozenset({"grades.scheme", "grades.save", "grades.share", "grades.recognise", "grades.submit", "grades.approve", "grades.return",
                           "grades.publish", "grades.publish_many", "grades.due", "grades.change_propose", "grades.change_withdraw", "grades.change_decide",
                           "grades.change_apply"})


class AcademicRecords:
    def __init__(self, k: Records, contact: Callable[[str], Mapping[str, Any]] | None = None):
        """`contact(subject_id)`: what a student wrote in their own profile, for the staff who open their record."""
        self.k = k
        self.attendance = Attendance(k)
        self.leave = Leave(k, self.attendance)
        self.classes = Classes(k, self.attendance)
        self.gradebook = Gradebook(k, self.attendance)
        self.publishing = Publishing(k, self.gradebook)
        self.transcript = Transcript(k, self.gradebook, self.publishing)
        self.waiting = Waiting(k, self.classes, self.attendance, self.publishing)
        self.student_records = StudentRecords(k, self.attendance, self.transcript, contact)
        assert set(k.steps) == CLASS_ACTIONS | GRADE_ACTIONS

    def preview(self, *args: Any, **kw: Any) -> dict[str, Any]:
        return self.k.preview(*args, **kw)

    def confirm(self, *args: Any, **kw: Any) -> dict[str, Any]:
        return self.k.confirm(*args, **kw)
