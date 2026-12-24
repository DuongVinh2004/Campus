// Invented classes for the tests of the record screens.
import type { Absence, ChangeFacts, ClassDetail, ClassSession, LeaveRequest, MarkRow, MarkSheet, SheetRow } from "@/lib/records-api";
import { preview } from "../training/test-api";

export const recordPreview = (over: Record<string, unknown> = {}) => ({ ...preview(), warnings: [], problems: [], ...over });
export const away = (over: Partial<Absence> = {}): Absence =>
  ({ missed_minutes: 0, designed_minutes: 2700, percent_x10: 0, level: 0, left_minutes: 540, present: 5, late: 0, excused: 0, unexcused: 0, ...over });
export const session = (over: Partial<ClassSession> = {}): ClassSession =>
  ({ key: "m1:W15", week: 15, starts_at: "2026-12-24T00:00:00+00:00", ends_at: "2026-12-24T02:25:00+00:00", room: "H1-101", kind: "LT", minutes: 145, cancelled: false, ...over });

const NONE = { export: false, attendance: true, record_attendance: false, ask_leave: false, decide_leave: false, grades: true, enter_grades: false, set_scheme: false };
export const classDetail = ({ can, ...over }: Partial<Omit<ClassDetail, "can">> & { can?: Partial<ClassDetail["can"]> } = {}): ClassDetail => ({
  id: "s1", section_code: "PM-01", course_code: "PM1001", course_name: "Nhập môn phần mềm", credits: 3, term_id: "t1", term_name: "Học kỳ 1", year_code: "2026-2027",
  lecturer_name: "Giảng viên thử", relation: "TEACHES", relation_label: "", relations: ["TEACHES"], student_count: 3, delivery: "ONSITE", sessions_held: 5, sessions_total: 15,
  next_session: null, target_classes: [], capacity: 60, learning_offering_id: null, department_code: "CNPM", leave_closed: false, exams: [], can: { ...NONE, ...can }, ...over,
});

export const person = (no: number, over: Partial<SheetRow> = {}): SheetRow => ({
  no, enrolment_id: `e${no}`, student_code: `SIM-${1000 + no}`, display_name: `Sinh viên ${no}`, class_code: "66PM1", joined: true, state: null, minutes_missed: 0, note: "",
  on_leave: false, saved: false, absence: away(), ...over,
});

export const markSheet = ({ can, ...over }: Partial<Omit<MarkSheet, "can">> & { can?: Partial<MarkSheet["can"]> } = {}): MarkSheet => ({
  section: { id: "s1", section_code: "PM-01", course_code: "PM1001", course_name: "Nhập môn phần mềm", credits: 3, term_name: "Học kỳ 1", year_code: "2026-2027", lecturer_name: "Giảng viên thử" },
  status: "DRAFT", status_label: "Đang nhập điểm", revision: 4, note: "", marks_visible: true, complete: 0, total: 3, approver: "HEAD", shared_at: null, submitted_at: null, approved_at: null, published_at: null,
  scheme: { grading: "LETTER", components: [{ key: "qt", label: "Điểm quá trình", kind: "PROCESS", weight_pct: 40, exam_form: "", online: false }, { key: "thi", label: "Thi cuối kỳ", kind: "EXAM", weight_pct: 60, exam_form: "", online: false }] },
  items: [1, 2, 3].map((no): MarkRow => ({ no, enrolment_id: `e${no}`, student_code: `SIM-${1000 + no}`, display_name: `Sinh viên ${no}`, class_code: "66PM1", marks: no === 1 ? { qt: 80 } : {}, standing: "NORMAL", waiver: "", score_x10: null, letter: null, absence: null, version: null })),
  standings: { NORMAL: "Tính theo điểm", ABSENT_EXAM: "Bỏ thi", DEFERRED: "Hoãn thi", MISSING: "Thiếu điểm", ABSENCE_F: "Điểm F do vắng", RECOGNISED: "Công nhận tín chỉ" }, changes: [],
  can: { edit: true, submit: true, share: true, decide: false, publish: false, send_back: false, recognise: false, propose_change: false, set_scheme: false, ...can }, ...over,
});

const side = (score_x10: number, letter: string) => ({ score_x10, letter, standing: "NORMAL" as const, standing_label: "Tính theo điểm", marks: {} });
export const change = (over: Partial<ChangeFacts> = {}): ChangeFacts => ({
  id: "x1", student_code: "SIM-1001", display_name: "Sinh viên 1", before: side(76, "B"), after: side(85, "A"), reason: "Cộng sót một ý", origin: "ERROR", origin_label: "Nhập sai điểm",
  ticket_code: "", status: "PROPOSED", status_label: "Chờ duyệt", created_at: "2026-12-22T03:00:00+00:00", note: "", ...over,
});

export const leave = (over: Partial<LeaveRequest> = {}): LeaveRequest => ({
  id: "l1", section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", student_code: "SIM-1001", display_name: "Sinh viên 1", class_code: "66PM1", sessions: [session()],
  reason: "Đi khám bệnh", status: "PENDING", status_label: "", note: "", created_at: "2026-12-22T03:00:00+00:00", decided_at: null, ...over,
});
