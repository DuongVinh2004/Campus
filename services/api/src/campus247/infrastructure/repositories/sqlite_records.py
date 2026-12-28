"""Class records (rec_*) in the campus-ops SQLite file: attendance, leave requests, mark sheets, results.

The same file as trn_enrolments, ops_audit and ops_notifications, so one IMMEDIATE transaction checks the class list, writes the
mark, the audit line and the notice. Only new tables: nothing of the training office is altered. ensure_records_schema() is
idempotent and is called when the API starts with classes.workspace on; switching the feature off leaves the tables as they are.
Marks are whole tenths (8,5 = 85). Results are never updated or deleted: a correction adds a version.
"""
from __future__ import annotations

from campus247.ports.campus_ops import CampusOpsStorePort

SCHEMA_VERSION = "1"
COMMON = ("created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, "
          "source TEXT NOT NULL CHECK(source IN ('APP','SIMULATED','HUCE'))")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS rec_attendance_sheets(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), meeting_key TEXT NOT NULL, week INTEGER NOT NULL,
  held_at TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes > 0), taken_by TEXT NOT NULL, {COMMON}, UNIQUE(section_id, meeting_key));
CREATE TABLE IF NOT EXISTS rec_attendance_marks(
  id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES rec_attendance_sheets(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('PRESENT','LATE','EXCUSED','UNEXCUSED')),
  minutes_missed INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', leave_id TEXT, {COMMON}, UNIQUE(sheet_id, enrolment_id));
CREATE INDEX IF NOT EXISTS rec_attendance_marks_enrolment ON rec_attendance_marks(enrolment_id);
CREATE TABLE IF NOT EXISTS rec_attendance_changes(
  id TEXT PRIMARY KEY, mark_id TEXT NOT NULL REFERENCES rec_attendance_marks(id), before TEXT NOT NULL, after TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rec_attendance_changes_mark ON rec_attendance_changes(mark_id);
CREATE TABLE IF NOT EXISTS rec_leave_requests(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, subject_id TEXT NOT NULL, meeting_keys TEXT NOT NULL, reason TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PENDING','APPROVED','REJECTED','CANCELLED')), decided_by TEXT, decided_at TEXT,
  note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE INDEX IF NOT EXISTS rec_leave_section ON rec_leave_requests(section_id, status);
CREATE INDEX IF NOT EXISTS rec_leave_enrolment ON rec_leave_requests(enrolment_id, status);
CREATE TABLE IF NOT EXISTS rec_grade_schemes(
  id TEXT PRIMARY KEY, course_code TEXT NOT NULL, term_id TEXT NOT NULL REFERENCES trn_terms(id),
  grading TEXT NOT NULL CHECK(grading IN ('LETTER','PASS')), components TEXT NOT NULL, set_by TEXT NOT NULL, {COMMON},
  UNIQUE(course_code, term_id));
CREATE TABLE IF NOT EXISTS rec_grade_sheets(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL UNIQUE REFERENCES trn_sections(id),
  status TEXT NOT NULL CHECK(status IN ('DRAFT','SUBMITTED','APPROVED','PUBLISHED','RETURNED')), scheme TEXT,
  shared_at TEXT, submitted_by TEXT, submitted_at TEXT, approved_by TEXT, approved_at TEXT, published_by TEXT, published_at TEXT,
  note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE TABLE IF NOT EXISTS rec_scores(
  id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES rec_grade_sheets(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  component_key TEXT NOT NULL, score_x10 INTEGER NOT NULL CHECK(score_x10 BETWEEN 0 AND 100), entered_by TEXT NOT NULL, {COMMON},
  UNIQUE(sheet_id, enrolment_id, component_key));
CREATE TABLE IF NOT EXISTS rec_standings(
  id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES rec_grade_sheets(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  standing TEXT NOT NULL CHECK(standing IN ('NORMAL','ABSENT_EXAM','DEFERRED','MISSING','ABSENCE_F','RECOGNISED')),
  waiver TEXT NOT NULL DEFAULT '', set_by TEXT NOT NULL, {COMMON}, UNIQUE(sheet_id, enrolment_id));
CREATE TABLE IF NOT EXISTS rec_results(
  id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES rec_grade_sheets(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, term_id TEXT NOT NULL REFERENCES trn_terms(id), course_code TEXT NOT NULL, credits INTEGER NOT NULL,
  version INTEGER NOT NULL, marks TEXT NOT NULL, standing TEXT NOT NULL, score_x10 INTEGER, letter TEXT NOT NULL,
  published_at TEXT NOT NULL, published_by TEXT NOT NULL, superseded_by TEXT, {COMMON}, UNIQUE(sheet_id, enrolment_id, version));
CREATE UNIQUE INDEX IF NOT EXISTS rec_results_current ON rec_results(enrolment_id) WHERE superseded_by IS NULL;
CREATE INDEX IF NOT EXISTS rec_results_student ON rec_results(student_code, term_id);
CREATE TABLE IF NOT EXISTS rec_grade_changes(
  id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES rec_grade_sheets(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, before TEXT NOT NULL, after TEXT NOT NULL, reason TEXT NOT NULL,
  origin TEXT NOT NULL CHECK(origin IN ('ERROR','APPEAL','COMPLETION','RECOGNITION')), ticket_code TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK(status IN ('PROPOSED','APPROVED','APPLIED','REJECTED','WITHDRAWN')), proposed_by TEXT NOT NULL,
  approved_by TEXT, approved_at TEXT, applied_by TEXT, applied_at TEXT, note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS rec_grade_changes_open ON rec_grade_changes(sheet_id, enrolment_id) WHERE status IN ('PROPOSED','APPROVED');
CREATE TABLE IF NOT EXISTS rec_term_settings(term_id TEXT PRIMARY KEY REFERENCES trn_terms(id), grades_due_on TEXT, {COMMON});
CREATE TABLE IF NOT EXISTS rec_told(key TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rec_previews(
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, session_id TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
  expect TEXT NOT NULL DEFAULT '{{}}', expires_at TEXT NOT NULL, used_at TEXT, idempotency_key TEXT, result TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rec_previews_actor ON rec_previews(actor, expires_at);
CREATE UNIQUE INDEX IF NOT EXISTS rec_previews_idempotency ON rec_previews(actor, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS rec_advisors(
  id TEXT PRIMARY KEY, class_code TEXT NOT NULL, advisor_subject_id TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
  assigned_by TEXT NOT NULL, starts_at TEXT NOT NULL, ended_at TEXT, ended_by TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS rec_advisors_current ON rec_advisors(class_code) WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS rec_advisors_person ON rec_advisors(advisor_subject_id, ended_at);
CREATE TABLE IF NOT EXISTS rec_assignments(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), title TEXT NOT NULL, instructions TEXT NOT NULL DEFAULT '',
  component_key TEXT NOT NULL DEFAULT '', weight INTEGER NOT NULL DEFAULT 1 CHECK(weight BETWEEN 1 AND 100), due_at TEXT NOT NULL, late_until TEXT,
  late_penalty_pct INTEGER NOT NULL DEFAULT 0 CHECK(late_penalty_pct BETWEEN 0 AND 100), max_attempts INTEGER NOT NULL CHECK(max_attempts BETWEEN 1 AND 20),
  accepts_text INTEGER NOT NULL, accepts_files INTEGER NOT NULL, status TEXT NOT NULL CHECK(status IN ('DRAFT','OPEN','CANCELLED')),
  opened_at TEXT, returned_at TEXT, set_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', {COMMON}, CHECK(accepts_text + accepts_files > 0));
CREATE INDEX IF NOT EXISTS rec_assignments_section ON rec_assignments(section_id, status);
CREATE TABLE IF NOT EXISTS rec_submissions(
  id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES rec_assignments(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, subject_id TEXT NOT NULL, attempt INTEGER NOT NULL, body TEXT NOT NULL DEFAULT '', submitted_at TEXT NOT NULL,
  late INTEGER NOT NULL DEFAULT 0, {COMMON}, UNIQUE(assignment_id, student_code, attempt));
CREATE INDEX IF NOT EXISTS rec_submissions_student ON rec_submissions(student_code);
CREATE TABLE IF NOT EXISTS rec_submission_files(
  id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES rec_assignments(id), submission_id TEXT REFERENCES rec_submissions(id),
  owner_subject_id TEXT NOT NULL, filename TEXT NOT NULL, media_type TEXT NOT NULL, byte_size INTEGER NOT NULL, sha256 TEXT NOT NULL,
  storage_key TEXT NOT NULL, scan TEXT NOT NULL, {COMMON});
CREATE INDEX IF NOT EXISTS rec_submission_files_of ON rec_submission_files(assignment_id, submission_id);
CREATE INDEX IF NOT EXISTS rec_submission_files_owner ON rec_submission_files(owner_subject_id, created_at);
CREATE TABLE IF NOT EXISTS rec_assignment_marks(
  id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES rec_assignments(id), student_code TEXT NOT NULL,
  score_x10 INTEGER NOT NULL CHECK(score_x10 BETWEEN 0 AND 100), feedback TEXT NOT NULL DEFAULT '', attempt INTEGER NOT NULL DEFAULT 0,
  marked_by TEXT NOT NULL, returned_at TEXT, {COMMON}, UNIQUE(assignment_id, student_code));
CREATE TABLE IF NOT EXISTS rec_exam_lists(
  id TEXT PRIMARY KEY, exam_id TEXT NOT NULL UNIQUE REFERENCES trn_exams(id), status TEXT NOT NULL CHECK(status IN ('DRAFT','PUBLISHED')),
  sort TEXT NOT NULL CHECK(sort IN ('NAME','CODE','SHUFFLE')), prefix TEXT NOT NULL DEFAULT '', seen TEXT NOT NULL, published_at TEXT, published_by TEXT,
  set_by TEXT NOT NULL, {COMMON});
CREATE TABLE IF NOT EXISTS rec_exam_seats(
  id TEXT PRIMARY KEY, list_id TEXT NOT NULL REFERENCES rec_exam_lists(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, candidate_no TEXT NOT NULL, room_code TEXT NOT NULL, presence TEXT CHECK(presence IN ('PRESENT','ABSENT')),
  note TEXT NOT NULL DEFAULT '', recorded_by TEXT, recorded_at TEXT, {COMMON}, UNIQUE(list_id, student_code), UNIQUE(list_id, candidate_no));
CREATE INDEX IF NOT EXISTS rec_exam_seats_student ON rec_exam_seats(student_code);
CREATE TABLE IF NOT EXISTS rec_exam_proctors(
  id TEXT PRIMARY KEY, list_id TEXT NOT NULL REFERENCES rec_exam_lists(id), room_code TEXT NOT NULL, subject_id TEXT NOT NULL,
  duty TEXT NOT NULL CHECK(duty IN ('CHIEF','ASSISTANT')), {COMMON}, UNIQUE(list_id, subject_id));
CREATE INDEX IF NOT EXISTS rec_exam_proctors_person ON rec_exam_proctors(subject_id);
CREATE TABLE IF NOT EXISTS rec_exam_requests(
  id TEXT PRIMARY KEY, exam_id TEXT NOT NULL REFERENCES trn_exams(id), section_id TEXT NOT NULL REFERENCES trn_sections(id),
  enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id), student_code TEXT NOT NULL, subject_id TEXT NOT NULL, reason TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PENDING','APPROVED','REJECTED','CANCELLED')), decided_by TEXT, decided_at TEXT, note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS rec_exam_requests_open ON rec_exam_requests(exam_id, student_code) WHERE status IN ('PENDING','APPROVED');
CREATE INDEX IF NOT EXISTS rec_exam_requests_section ON rec_exam_requests(section_id, status);
CREATE TABLE IF NOT EXISTS rec_appeal_answers(
  id TEXT PRIMARY KEY, ticket_code TEXT NOT NULL, section_id TEXT NOT NULL REFERENCES trn_sections(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  student_code TEXT NOT NULL, result_version INTEGER NOT NULL, reason TEXT NOT NULL, proposed_by TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('PROPOSED','CONFIRMED','RETURNED')),
  decided_by TEXT, decided_at TEXT, note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS rec_appeal_answers_open ON rec_appeal_answers(ticket_code) WHERE status = 'PROPOSED';
CREATE TABLE IF NOT EXISTS rec_appeal_examiners(
  id TEXT PRIMARY KEY, ticket_code TEXT NOT NULL, section_id TEXT NOT NULL REFERENCES trn_sections(id), enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id),
  examiner_subject_id TEXT NOT NULL, assigned_by TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', status TEXT NOT NULL CHECK(status IN ('ACTIVE','REPLACED')), {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS rec_appeal_examiners_active ON rec_appeal_examiners(ticket_code) WHERE status = 'ACTIVE'
"""


def ensure_records_schema(store: CampusOpsStorePort) -> None:
    with store.tx() as c:
        for statement in [s for s in SCHEMA.split(";") if s.strip()]:
            c.execute(statement)
        c.execute("INSERT OR IGNORE INTO ops_meta(key,value) VALUES('records_schema_version',?)", (SCHEMA_VERSION,))
