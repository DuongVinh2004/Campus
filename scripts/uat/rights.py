"""Who may call what: the expected answer of every operation for every role, written from the UAM table, not from the routes.

`RULES` maps an operation to a permission of `campus247.domain.access_matrix` (the approved table), or to one of the fixed groups
below. The first line that matches wins; an operation without a line is an error, so a new route cannot stay untested.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))
from campus247.domain.access_matrix import BY_KEY  # noqa: E402

GUEST = "guest"
# identity of a test -> roles it holds
IDENTITIES = {
    GUEST: (), "student": ("STUDENT",), "lecturer": ("LECTURER",), "head": ("LECTURER", "DEPARTMENT_HEAD"), "officer": ("SUPPORT_OFFICER",),
    "contributor": ("KNOWLEDGE_CONTRIBUTOR",), "training": ("TRAINING_OFFICER",), "board": ("ACADEMIC_BOARD",),
    "kadmin": ("KNOWLEDGE_ADMIN",), "sysadmin": ("SYSTEM_ADMIN",),
}
LABELS = {GUEST: "Khách chưa đăng nhập", "student": "Sinh viên", "lecturer": "Giảng viên", "head": "Trưởng bộ môn", "officer": "Cán bộ phòng ban",
          "contributor": "Cộng tác viên tri thức", "training": "Chuyên viên Phòng QLĐT", "board": "Ban giám hiệu",
          "kadmin": "Quản trị tri thức", "sysadmin": "Quản trị hệ thống"}
PUBLIC, ANY, CLOSED = "PUBLIC", "ANY", "CLOSED"  # everybody; everybody signed in; not offered by the deployed application

RULES: tuple[tuple[str, str, str | tuple[str, ...]], ...] = (
    # (method pattern, path pattern, permission key(s) or group)
    ("*", r"/health/(live|ready)", PUBLIC),
    ("GET", r"/v1/(features|announcements/public|privacy/notice|knowledge/platform/availability)", PUBLIC),
    ("POST", r"/v1/knowledge/platform/session", PUBLIC),
    ("*", r"/v1/(auth/demo-session|capabilities|document-requests.*|handovers/.*|operations/capabilities|staff/handovers|logout)", CLOSED),
    ("POST", r"/v1/tickets/(preview|\{preview_id\}/confirm)", CLOSED),
    ("*", r"/mcp", ANY),
    ("*", r"/v1/(auth/(logout|renew)|users/me)", ANY),
    ("*", r"/v1/account/password", "account.password"),
    ("*", r"/v1/account/.*", ANY),  # one's own profile, password and sessions
    ("*", r"/v1/admin/accounts/(\{subject_id\}|import-template|import-preview|previews.*)", "account.manage"),
    ("GET", r"/v1/classes(/\{section_id\}(/students|/sessions)?)?", "classes.view"),
    ("GET", r"/v1/classes/to-do", "classes.view"),
    ("GET", r"/v1/classes/\{section_id\}/(students|attendance):export", "classes.export"),
    ("GET", r"/v1/classes/leave-requests", ("leave.request", "leave.decide")),
    ("GET", r"/v1/classes/\{section_id\}/(attendance(/me)?|sessions/\{meeting_key\}/attendance)", "attendance.view"),
    ("*", r"/v1/classes/previews.*", ("attendance.record", "attendance.correct", "leave.request", "leave.decide")),
    ("GET", r"/v1/grades/(me|sections/\{section_id\}/me)", "grades.view_own"),
    ("GET", r"/v1/grades/schemes", "grades.scheme"),
    ("GET", r"/v1/grades/queue", ("grades.approve", "grades.publish")),
    ("GET", r"/v1/grades/sections/.*", ("grades.enter", "grades.approve", "grades.publish")),
    ("POST", r"/v1/grades/sections/.*", "grades.enter"),
    ("*", r"/v1/grades/previews.*", ("grades.enter", "grades.scheme", "grades.approve", "grades.publish")),
    ("*", r"/v1/student-records.*", "student_record.view"),
    ("GET", r"/v1/grades/appeals", ("grades.enter", "grades.approve", "grades.publish")),
    ("GET", r"/v1/programme/me", "grades.view_own"),
    ("*", r"/v1/advising/previews.*", ("advising.assign", "advising.view")),
    ("GET", r"/v1/advising/.*", "advising.view"),
    ("GET", r"/v1/overview/week", "overview.view"),
    ("*", r"/v1/assignments/(sections/.*|\{assignment_id\}/submissions)", "assignments.manage"),
    ("POST", r"/v1/assignments/\{assignment_id\}/files", "assignments.submit"),
    ("DELETE", r"/v1/assignments/files/.*", "assignments.submit"),
    ("*", r"/v1/assignments.*", ("assignments.manage", "assignments.submit")),
    ("GET", r"/v1/exam-lists/me", "exams.view_own"),
    ("*", r"/v1/exam-lists/requests.*", ("exams.defer_request", "exams.defer_decide")),
    ("*", r"/v1/exam-lists.*", ("exams.arrange", "exams.invigilate")),
    ("*", r"/v1/admin/records.*", "admin.records"),
    ("*", r"/v1/admin/features.*", "admin.features"),
    ("*", r"/v1/admin/.*", "admin.overview"),
    ("*", r"/v1/announcements/(mine|\{announcement_id\}|\{announcement_id\}/ack)", "announcement.read"),
    ("*", r"/v1/announcements/(approvals|\{announcement_id\}:(approve|reject))", "announcement.approve"),
    ("GET", r"/v1/announcements/duty", "announcement.approve"),  # read by those an urgent notice waits for, not by every author
    ("*", r"/v1/announcements/duty.*", "announcement.duty"),
    ("*", r"/v1/announcements.*", "announcement.compose"),
    ("*", r"/v1/answer-gap-reports.*", "chat.gap_report"),
    ("*", r"/v1/answer-receipts.*", "chat.ask"),
    ("*", r"/v1/assistant/conversations.*", "service.submit"),  # the list of old conversations is for students only (note of chat.ask)
    ("*", r"/v1/(conversations|input/).*", "chat.ask"),
    ("GET", r"/v1/knowledge/source-review-status", ANY),
    ("*", r"/v1/knowledge/platform/documents", "knowledge.add_document"),
    ("*", r"/v1/knowledge/.*", "knowledge.publish"),
    ("*", r"/v1/learning/(admin/.*|courses|terms|offerings/\{offering_id\}/(archive|restore|members.*))", "learning.catalog"),
    ("POST", r"/v1/learning/offerings", "learning.catalog"),
    ("*", r"/v1/learning/.*", ANY),  # by membership of a class; the flows of the module check that
    ("*", r"/v1/(notifications|nudges).*", ANY),
    ("*", r"/v1/(policy-conflicts|policy-impact.*)", "knowledge.publish"),
    ("*", r"/v1/policy-rules/(confirm|drafts/\{draft_id\}/(review|publish-preview)|rules/\{rule_id\}/(retire-preview|versions/.*))", "policy.review"),
    ("*", r"/v1/policy-rules.*", "policy.author"),
    ("*", r"/v1/policy-simulator.*", "policy.simulate"),
    ("*", r"/v1/privacy/desk.*", "privacy.process"),
    ("*", r"/v1/privacy/.*", "privacy.own_data"),
    ("GET", r"/v1/procedures", ANY),
    ("*", r"/v1/(procedures/runs.*|student-preparations.*)", "service.submit"),
    ("*", r"/v1/registration/.*", "registration.enrol"),
    ("GET", r"/v1/rooms(/availability|/\{room_id\}/availability|/bookings/mine)?", "room.view"),
    ("POST", r"/v1/rooms/book(/preview)?", "room.book_self_service"),
    ("POST", r"/v1/rooms/bookings/\{booking_id\}/cancel", "room.cancel"),
    ("*", r"/v1/rooms/requests.*", "room.approve"),
    ("POST", r"/v1/rooms/\{room_id\}/status", "room.maintain"),
    ("*", r"/v1/staff/tickets/\{ticket_id\}/agent-brief", "service.case_brief"),
    ("*", r"/v1/staff/.*", "service.handle"),
    ("GET", r"/v1/students/me/schedule(\.ics)?", "schedule.view"),
    ("*", r"/v1/students/me/schedule/events.*", "schedule.personal_event"),
    ("*", r"/v1/tickets.*", "service.submit"),
    ("*", r"/v1/training/(approvals|decisions|years/\{year_id\}:(approve|return))", "training.year_approve"),
    ("GET", r"/v1/training/(years|years/\{year_id\}/terms)", ("training.year_plan", "training.year_approve", "training.assign")),
    ("GET", r"/v1/training/(years.*|terms/\{term_id\}/days-off)", ("training.year_plan", "training.year_approve")),
    # A head of department reads the plan, the courses and the grid to give the classes to lecturers.
    ("GET", r"/v1/training/(courses|departments|terms/\{term_id\}/grid)", ("training.catalog", "training.schedule", "training.assign")),
    ("*", r"/v1/training/years.*", "training.year_plan"),
    ("*", r"/v1/training/terms/\{term_id\}", "training.year_plan"),
    ("*", r"/v1/training/(assignments|sections/\{section_id\}/assignment)", "training.assign"),
    ("*", r"/v1/training/(courses|departments|curricula).*", "training.catalog"),
    ("GET", r"/v1/training/published/.*", "training.view_plan"),
    ("GET", r"/v1/training/teaching-requests", ("teaching.request", "training.schedule", "training.assign")),
    ("POST", r"/v1/training/teaching-requests", "teaching.request"),
    ("DELETE", r"/v1/training/teaching-requests/.*", "teaching.request"),
    ("*", r"/v1/training/.*", "training.schedule"),
)

# One address, several acts: who may do each of them (docs/ACADEMIC_RECORDS_PLAN_20261224.md 4.1 and 6.4, ROUND2_PLAN 4 and 6).
ACTIONS: dict[str, dict[str, str | tuple[str, ...]]] = {
    "/v1/classes/previews": {"attendance.save": ("attendance.record", "attendance.correct"), "leave.create": "leave.request", "leave.cancel": "leave.request",
                             "leave.decide": "leave.decide"},
    "/v1/grades/previews": {
        "grades.scheme": "grades.scheme", "grades.save": "grades.enter", "grades.share": "grades.enter", "grades.submit": "grades.enter",
        "grades.recognise": "grades.publish", "grades.approve": ("grades.approve", "grades.publish"), "grades.return": ("grades.approve", "grades.publish"),
        "grades.publish": "grades.publish", "grades.publish_many": "grades.publish", "grades.due": "grades.publish", "grades.change_propose": "grades.enter",
        "grades.change_withdraw": ("grades.enter", "grades.publish"), "grades.change_decide": ("grades.approve", "grades.publish"),
        "grades.change_apply": "grades.publish", "grades.appeal_assign": ("grades.approve", "grades.publish"), "grades.appeal_keep": "grades.enter", "grades.appeal_change": "grades.enter", "grades.appeal_confirm": "grades.publish"},
    "/v1/advising/previews": {"advising.assign": "advising.assign", "advising.end": "advising.assign", "advising.contact": "advising.view"},
    "/v1/assignments/previews": {"assignment.save": "assignments.manage", "assignment.cancel": "assignments.manage", "assignment.submit": "assignments.submit",
                                 "assignment.mark": "assignments.manage", "assignment.return": "assignments.manage"},
    "/v1/exam-lists/previews": {"exam_list.build": "exams.arrange", "exam_list.move": "exams.arrange", "exam_list.proctors": "exams.arrange",
                                "exam_list.publish": "exams.arrange", "exam_list.presence": ("exams.arrange", "exams.invigilate")},
    "/v1/exam-lists/requests/previews": {"exam_request.create": "exams.defer_request", "exam_request.cancel": "exams.defer_request",
                                         "exam_request.decide": "exams.defer_decide"},
}


def rule(method: str, path: str) -> str | tuple[str, ...]:
    for wanted, pattern, answer in RULES:
        if wanted in ("*", method.upper()) and re.fullmatch(pattern, path):
            return answer
    raise LookupError(f"no expected right for {method.upper()} {path}: add a line to scripts/uat/rights.py")


def expected(method: str, path: str, identity: str, action: str | None = None) -> str:
    """'allow', 'deny', 'signin' (401) or 'closed'."""
    answer = ACTIONS[path][action] if action else rule(method, path)
    if answer == CLOSED:
        return "closed"
    if answer == PUBLIC:
        return "allow"
    if identity == GUEST:
        return "signin"
    if answer == ANY:
        return "allow"
    held = set(IDENTITIES[identity])
    keys = (answer,) if isinstance(answer, str) else answer
    return "allow" if any(held & {role for role, _ in BY_KEY[key].grants} for key in keys) else "deny"
