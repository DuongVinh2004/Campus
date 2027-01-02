"""The class records as one object: the parts share one kernel, so a write of any part is previewed and confirmed the same way."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.records.advising import Advising
from campus247.application.records.appeals import Appeals, CloseCase
from campus247.application.records.assignment_files import AssignmentFiles
from campus247.application.records.assignments import Assignments
from campus247.application.records.attendance import Attendance
from campus247.application.records.classes import Classes
from campus247.application.records.exam_lists import ExamLists
from campus247.application.records.exam_requests import ExamRequests
from campus247.application.records.gradebook import Gradebook
from campus247.application.records.kernel import Records
from campus247.application.records.leave import Leave
from campus247.application.records.overview import Overview
from campus247.application.records.programme import Judge, Programme
from campus247.application.records.publishing import Publishing
from campus247.application.records.student_record import StudentRecords
from campus247.application.records.transcript import Transcript
from campus247.application.records.waiting import Waiting
from campus247.ports.file_scanner import FileScanner
from campus247.ports.ticket_attachments import AttachmentStoragePort

CLASS_ACTIONS = frozenset({"attendance.save", "leave.create", "leave.cancel", "leave.decide"})
GRADE_ACTIONS = frozenset({"grades.scheme", "grades.save", "grades.share", "grades.recognise", "grades.submit", "grades.approve", "grades.return",
                           "grades.publish", "grades.publish_many", "grades.due", "grades.change_propose", "grades.change_withdraw", "grades.change_decide",
                           "grades.change_apply", "grades.appeal_assign", "grades.appeal_keep", "grades.appeal_change", "grades.appeal_confirm"})
ADVISING_ACTIONS = frozenset({"advising.assign", "advising.end", "advising.contact"})
ASSIGNMENT_ACTIONS = frozenset({"assignment.save", "assignment.cancel", "assignment.submit", "assignment.mark", "assignment.return"})
EXAM_LIST_ACTIONS = frozenset({"exam_list.build", "exam_list.move", "exam_list.proctors", "exam_list.publish", "exam_list.presence"})
EXAM_REQUEST_ACTIONS = frozenset({"exam_request.create", "exam_request.cancel", "exam_request.decide"})


class AcademicRecords:
    def __init__(self, k: Records, contact: Callable[[str], Mapping[str, Any]] | None = None, *, judge: Judge | None = None,
                 storage: AttachmentStoragePort | None = None, scanner: FileScanner | None = None, close_case: CloseCase | None = None,
                 absence_limit: Callable[[], float]):
        """`contact(subject_id)`: what a student wrote in their own profile, for the staff who open their record. `judge`: the published rule
        on academic warnings. `storage` and `scanner`: where files of coursework are kept and checked; without both none is taken.
        `close_case`: answers a case of the one-stop desk. `absence_limit`: the share of a course that may be missed (Điều 9.3)."""
        self.k = k
        self.attendance = Attendance(k, absence_limit)
        self.leave = Leave(k, self.attendance)
        self.classes = Classes(k, self.attendance)
        self.gradebook = Gradebook(k, self.attendance)
        self.publishing = Publishing(k, self.gradebook)
        self.transcript = Transcript(k, self.gradebook, self.publishing)
        self.programme = Programme(k, self.transcript, judge)
        self.advising = Advising(k, self.attendance, self.transcript, self.programme, contact)
        self.assignments = Assignments(k, self.gradebook)
        self.files = AssignmentFiles(self.assignments, storage, scanner)
        self.exam_lists = ExamLists(k, self.attendance)
        self.exam_requests = ExamRequests(k, self.exam_lists)
        self.appeals = Appeals(k, self.publishing, close_case)
        self.transcript.appeal_sent = self.appeals.sent_about
        self.overview = Overview(k, self.publishing, self.programme, self.exam_lists)
        self.waiting = Waiting(k, self.classes, self.attendance, self.publishing, self.assignments, self.exam_lists, self.exam_requests, self.appeals)
        self.student_records = StudentRecords(k, self.attendance, self.transcript, contact)
        assert set(k.steps) == CLASS_ACTIONS | GRADE_ACTIONS | ADVISING_ACTIONS | ASSIGNMENT_ACTIONS | EXAM_LIST_ACTIONS | EXAM_REQUEST_ACTIONS

    def preview(self, *args: Any, **kw: Any) -> dict[str, Any]:
        return self.k.preview(*args, **kw)

    def confirm(self, *args: Any, **kw: Any) -> dict[str, Any]:
        return self.k.confirm(*args, **kw)
