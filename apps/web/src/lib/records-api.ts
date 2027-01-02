// Typed client for the class records: my classes, attendance and leave requests, mark sheets, results, student records.
// Shapes follow services/api/src/campus247/application/records. Every write is two calls: `POST …/previews` answers with what
// will happen (sentences in `effects`), what to look at (`warnings`) and why it cannot be done (`problems`); nothing is saved
// until `POST …/previews/{id}:confirm` with an Idempotency-Key.
import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { plainStatusDetail } from "./api/client";
import type { TicketStatus } from "./campus-ops-api";
import { answerWithin, isTimeout, noConnection, unanswered } from "./api/timeout";
import { TrainingApiError, trainingRequest } from "./training-api";

// ------------------------------------------------------------------------------------------------ preview -> confirm
export interface RecordProblem { code: string; message: string; ref?: string; row?: number; component_key?: string }
export interface RecordPreview {
  /** Null when a file could not be read: there is nothing to confirm. */
  preview_id: string | null;
  action: string; label: string; effects: string[]; warnings: string[]; problems: RecordProblem[]; can_confirm: boolean; expires_at: string | null;
}
export interface RecordResult { action: string; message: string; replayed?: boolean; [key: string]: unknown }
export type RecordScope = "classes" | "grades" | "admin/accounts" | "advising" | "assignments" | "exam-lists" | "exam-lists/requests";
export interface RecordAction<T = RecordResult> {
  preview: () => Promise<RecordPreview>;
  confirm: (previewId: string, idempotencyKey: string) => Promise<T>;
}

export function recordAction<T = RecordResult>(scope: RecordScope, action: string, payload: object): RecordAction<T> {
  return {
    preview: () => trainingRequest("POST", `/v1/${scope}/previews`, { action, payload }),
    confirm: confirmIn<T>(scope),
  };
}
const confirmIn = <T,>(scope: RecordScope) => (previewId: string, key: string) =>
  trainingRequest<T>("POST", `/v1/${scope}/previews/${encodeURIComponent(previewId)}:confirm`, undefined, { "Idempotency-Key": key });

/** A spreadsheet that becomes the preview of a write. */
export const recordFile = <T = RecordResult>(scope: RecordScope, path: string, file: File): RecordAction<T> =>
  ({ preview: async () => (await fileRequest("POST", path, file)).json(), confirm: confirmIn<T>(scope) });

export async function fileRequest(method: "GET" | "POST", path: string, body?: File, more: Record<string, string> = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${CAMPUS_API_BASE_URL}${path}`, { method, credentials: "include", body, signal: answerWithin(path),
      headers: body ? { "Content-Type": "application/octet-stream", ...more } : {} });
  } catch (error) {
    throw new TrainingApiError({ type: "about:blank", title: "", status: 0, detail: isTimeout(error) ? unanswered(method) : noConnection(), code: "NETWORK_ERROR" });
  }
  if (response.ok) return response;
  const problem = await response.json().catch(() => ({})) as { detail?: string; code?: string };
  throw new TrainingApiError({ type: "about:blank", title: "", status: response.status, code: problem.code ?? "HTTP_ERROR",
    detail: typeof problem.detail === "string" && problem.detail ? problem.detail : plainStatusDetail(response.status) });
}

/** Saves a file the server makes, under the name the server gives it. */
export async function saveFile(path: string): Promise<void> {
  const response = await fileRequest("GET", path);
  const name = /filename\*=UTF-8''([^;]+)/.exec(response.headers.get("content-disposition") ?? "")?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url; link.download = name ? decodeURIComponent(name) : "tep.xlsx"; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

// ---------------------------------------------------------------------------------------------------------- classes
export type AttendanceState = "PRESENT" | "LATE" | "EXCUSED" | "UNEXCUSED";
export type Relation = "TEACHES" | "STUDIES" | "HEADS" | "OFFICE";
export type SheetStatus = "DRAFT" | "SUBMITTED" | "APPROVED" | "PUBLISHED" | "RETURNED";
export type LeaveStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";

export interface Term { id: string; name: string; year_code: string }
export interface ClassSession { key: string; week: number; starts_at: string; ends_at: string; room: string; kind: string; minutes: number; cancelled: boolean }
export interface Absence {
  missed_minutes: number; designed_minutes: number; percent_x10: number; /** 0 nothing, 1 from 10%, 2 from 15%, 3 above the limit. */ level: 0 | 1 | 2 | 3;
  left_minutes: number; present: number; late: number; excused: number; unexcused: number;
}
export interface ClassItem {
  id: string; section_code: string; course_code: string; course_name: string; credits: number; term_id: string; term_name: string; year_code: string;
  lecturer_name: string | null; relation: Relation; relation_label: string; relations: Relation[]; student_count: number; delivery: "ONSITE" | "ONLINE";
  sessions_held: number; sessions_total: number; next_session: ClassSession | null; not_taken?: number; grade_status?: SheetStatus; grade_status_label?: string;
}
export interface ClassExam { id: string; kind: string; kind_label: string; starts_at: string; ends_at: string; rooms: string[]; note: string }
export interface ClassDetail extends ClassItem {
  target_classes: string[]; capacity: number; learning_offering_id: string | null; department_code: string; exams: ClassExam[];
  can: { export: boolean; attendance: boolean; record_attendance: boolean; ask_leave: boolean; decide_leave: boolean; grades: boolean; enter_grades: boolean; set_scheme: boolean; assignments?: boolean; set_assignments?: boolean };
  /** The mark sheet was handed in: no request is taken any more, those sent before stay readable. */
  leave_closed: boolean;
}
export interface ClassList { terms: Term[]; term_id: string | null; current_term_id: string | null; items: ClassItem[] }
export interface ClassStudent {
  no: number; student_code: string; display_name: string | null; class_code: string | null; enrolment_id?: string; joined_at?: string | null; absence?: Absence;
}
/** FREE, REASON and OFFICE say who may write the session now; the first needs no reason. */
export type SessionState = "FREE" | "REASON" | "OFFICE" | "UPCOMING" | "CANCELLED";
export interface StaffSession extends ClassSession { state?: SessionState; taken?: boolean; counts?: Record<AttendanceState, number> | null }
export interface SheetRow {
  no: number; enrolment_id: string; student_code: string; display_name: string | null; class_code: string | null; joined: boolean;
  state: AttendanceState | null; minutes_missed: number; note: string; on_leave: boolean; saved: boolean; absence: Absence;
}
export interface AttendanceSheet {
  session: ClassSession; state: SessionState; revision: number; taken_at: string | null; items: SheetRow[]; can_save: boolean; reason_needed: boolean;
  /** Marks changed after they were first saved, the last one first. */
  changes: { id: string; student_code: string; display_name: string | null; before: AttendanceValue; after: AttendanceValue; reason: string; by: string | null; at: string }[];
}
export interface AttendanceValue { state: AttendanceState; minutes_missed: number; note: string }
export interface AttendanceGrid {
  sessions: (ClassSession & { state: SessionState; taken: boolean })[];
  items: { no: number; enrolment_id: string; student_code: string; display_name: string | null; not_yet: string[]; marks: Record<string, AttendanceState>; absence: Absence }[];
  can_record: boolean; by_timetable: boolean; basis: string; limit_pct: number;
}
export type OwnState = AttendanceState | "CANCELLED" | "NOT_IN_CLASS" | "UPCOMING" | "NO_DATA";
export interface OwnAttendance {
  items: (ClassSession & { state: OwnState; leave: LeaveStatus | null })[]; summary: Absence & { left_sessions: number | null };
  by_timetable: boolean; basis: string; limit_pct: number;
}
export interface LeaveRequest {
  id: string; section_id: string; section_code: string; course_name: string; student_code: string; display_name: string | null; class_code: string | null;
  sessions: ClassSession[]; reason: string; status: LeaveStatus; status_label: string; note: string; created_at: string; decided_at: string | null;
}
export interface AttendanceMark { enrolment_id: string; state: AttendanceState; minutes_missed?: number; note?: string }

/** What waits for a person in their classes. A student's own result is announced without the mark. */
export type WaitingKind = "GRADES_RETURNED" | "GRADES_DUE" | "LEAVE" | "NOT_TAKEN" | "PUBLISHED" | "ABSENCE" | "TO_APPROVE" | "TO_PUBLISH" | "TO_CORRECT"
  | "ASSIGNMENT_DUE" | "ASSIGNMENT_TO_MARK" | "EXAM_WATCH" | "EXAM_WATCH_MOVED" | "EXAM_RECORD" | "APPEALS" | "APPEALS_ASSIGN" | "APPEALS_OFFICE" | "DEFERRALS" | "TEACHING_REQUESTS";
export interface WaitingItem {
  kind: WaitingKind; section_id?: string; section_code?: string; course_name?: string; count?: number; due_on?: string; days_left?: number; at?: string;
  level?: 1 | 2 | 3; percent_x10?: number; assignment_id?: string; title?: string; due_at?: string; exam_id?: string; room_code?: string; starts_at?: string;
}

export const query = (values: Record<string, string | undefined>) => {
  const text = new URLSearchParams(Object.entries(values).filter((pair): pair is [string, string] => !!pair[1])).toString();
  return text ? `?${text}` : "";
};
export const get = <T,>(path: string) => trainingRequest<T>("GET", path);
const section = (id: string) => `/v1/classes/${encodeURIComponent(id)}`;

export const classesApi = {
  mine: (termId?: string) => get<ClassList>(`/v1/classes${query({ term_id: termId })}`),
  waiting: async () => (await get<{ items: WaitingItem[] }>("/v1/classes/to-do")).items,
  one: (id: string) => get<ClassDetail>(section(id)),
  students: async (id: string) => (await get<{ items: ClassStudent[] }>(`${section(id)}/students`)).items,
  exportPath: (id: string) => `${section(id)}/students:export`,
  sessions: (id: string) => get<{ items: StaffSession[]; can_record: boolean }>(`${section(id)}/sessions`),
  sheet: (id: string, key: string) => get<AttendanceSheet>(`${section(id)}/sessions/${encodeURIComponent(key)}/attendance`),
  grid: (id: string) => get<AttendanceGrid>(`${section(id)}/attendance`),
  gridPath: (id: string) => `${section(id)}/attendance:export`,
  own: (id: string) => get<OwnAttendance>(`${section(id)}/attendance/me`),
  leaves: (filter: { section_id?: string; status?: LeaveStatus } = {}) =>
    get<{ items: LeaveRequest[]; can_decide: boolean }>(`/v1/classes/leave-requests${query(filter)}`),
  saveAttendance: (payload: { section_id: string; meeting_key: string; revision: number; marks: AttendanceMark[]; reason?: string }) =>
    recordAction("classes", "attendance.save", payload),
  askLeave: (payload: { section_id: string; meeting_keys: string[]; reason: string }) => recordAction("classes", "leave.create", payload),
  cancelLeave: (id: string) => recordAction("classes", "leave.cancel", { id }),
  decideLeave: (id: string, approve: boolean, note: string) => recordAction("classes", "leave.decide", { id, approve, ...(note ? { note } : {}) }),
};

// ----------------------------------------------------------------------------------------------------------- grades
export type Standing = "NORMAL" | "ABSENT_EXAM" | "DEFERRED" | "MISSING" | "ABSENCE_F" | "RECOGNISED";
export interface Component { key: string; label: string; kind: "PROCESS" | "EXAM"; weight_pct: number; exam_form: string; online: boolean }
export interface Scheme { grading: "LETTER" | "PASS"; components: Component[]; revision?: number }
/** Marks and scores are whole tenths: 85 is 8,5. */
export interface MarkRow {
  no: number; enrolment_id: string; student_code: string; display_name: string | null; class_code: string | null;
  marks?: Record<string, number | null>; standing?: Standing; waiver?: string; score_x10?: number | null; letter?: string | null;
  absence?: Absence | null; f_suggested?: boolean; version?: number | null;
  /** What the exam room wrote, and whether the training office lets the student sit the exam later. */
  exam_room?: "PRESENT" | "ABSENT" | null; exam_later?: boolean;
}
export interface MarkSheet {
  section: { id: string; section_code: string; course_code: string; course_name: string; credits: number; term_name: string; year_code: string; lecturer_name: string | null };
  status: SheetStatus; status_label: string; revision: number; note: string; scheme: Scheme | null; items: MarkRow[]; marks_visible: boolean;
  complete: number; total: number; approver: "HEAD" | "OFFICE"; shared_at: string | null; submitted_at: string | null; approved_at: string | null; published_at: string | null;
  standings: Record<Standing, string>; changes: ChangeFacts[];
  can: { edit: boolean; submit: boolean; share: boolean; decide: boolean; publish: boolean; send_back: boolean; recognise: boolean; propose_change: boolean; set_scheme: boolean };
}
export interface CourseScheme {
  course_code: string; course_name: string; credits: number; department_code: string; sections: string[]; scheme: Scheme | null; has_marks: boolean;
}
export interface Schemes { terms: Term[]; term_id: string | null; items: CourseScheme[]; sample: Scheme; exam_forms: Record<string, string>; basis: string }
export interface SheetLine {
  id: string; section_code: string; course_name: string; lecturer_name: string | null; term_name: string; student_count: number; status: SheetStatus; status_label: string;
  submitted_at: string | null; approved_at: string | null; due_on: string | null; overdue: boolean; approver: "HEAD" | "OFFICE";
  /** This person approved it and somebody else is there to publish it. */
  second_person: boolean;
}
interface ChangeSide { score_x10: number | null; letter: string; standing: Standing; standing_label: string; marks: Record<string, number> }
export interface ChangeFacts {
  id: string; student_code: string; display_name: string | null; before: ChangeSide; after: ChangeSide; reason: string; origin: string; origin_label: string;
  ticket_code: string; status: string; status_label: string; created_at: string; note: string; by?: string | null; can_withdraw?: boolean;
}
export interface GradeChange extends ChangeFacts { section_id: string; section_code: string; course_name: string; can_decide: boolean; can_apply: boolean }
export interface GradeQueue {
  to_approve: SheetLine[]; to_publish: SheetLine[]; changes: GradeChange[]; terms: Term[]; term_id: string | null; progress: SheetLine[]; can_publish: boolean;
  due_on: string | null; due_days: number;
}
export interface OwnMarks {
  status: "PUBLISHED" | "SHARED" | "WAITING"; in_progress: boolean; scheme: Scheme | null; marks: Record<string, number | null>;
  result: { score_x10: number | null; letter: string; standing: Standing; standing_label: string; published_at: string; version: number } | null;
  /** The request for a new marking this student already sent about this class. */
  appeal_case?: { id: string; code: string; status: TicketStatus; open: boolean } | null;
  appeal: { open: boolean; code: "OPEN" | "CLOSED" | "NO_EXAM" | "NOT_REMARKED"; until: string | null; why: string } | null; versions: { version: number; published_at: string }[];
}
export interface TranscriptRow {
  section_id: string; section_code: string; course_code: string; course_name: string; credits: number; score_x10: number | null; letter: string; points_x10: number | null;
  passed: boolean; counts: boolean; official: boolean; note: string; note_code: "" | "NOT_FINAL" | "RETAKEN" | "BETTER_ELSEWHERE" | "OUTSIDE" | "PASS_ONLY"; standing: Standing; standing_label: string; version: number; published_at: string;
}
export interface Transcript {
  terms: { term_id: string; term_name: string; year_code: string; items: TranscriptRow[]; average_x100: number | null }[];
  average_x100: number | null; rank: string | null; earned_credits: number; since: string | null; basis: string;
}
/** A request for a new marking that waits. `step`: nobody answered yet, a new mark is on its way, or keeping the mark waits for the office. */
export interface Appeal {
  ticket_code: string; created_at: string; student_code: string; display_name: string | null; written: string; section_id: string | null; section_code: string | null;
  course_name: string | null; lecturer_name: string | null; enrolment_id: string | null; score_x10: number | null; letter: string | null; step: "OPEN" | "ASSIGNED" | "CHANGE" | "KEEP";
  answer: { id: string; reason: string; status: "PROPOSED" | "CONFIRMED" | "RETURNED"; note: string } | null; can_answer: boolean; can_confirm: boolean; can_return: boolean;
  /** Who marks the paper again; null while nobody was named, and for whoever marked the class. `examines`: it is the person who asks. */
  examiner_name: string | null; examines: boolean; can_assign: boolean; candidates: { subject_id: string; display_name: string | null; department_code: string | null; department_name?: string | null }[];
  /** The parts of the exam, for the examiner. */
  exam: { key: string; label: string; score_x10: number | null }[]; /** The examiner's own proposal nobody answered yet. */ change_id: string | null;
}
/** Something in it is for this person to do; what the server allows decides. */
export const appealWaits = (x: Appeal) => x.can_return || x.can_answer || (!!x.can_assign && x.step === "OPEN");
export type ChangeOrigin = "ERROR" | "APPEAL" | "COMPLETION";

const marks = (id: string) => `/v1/grades/sections/${encodeURIComponent(id)}`;
const grade = (action: string, payload: object) => recordAction("grades", `grades.${action}`, payload);

export const gradesApi = {
  sheet: (id: string) => get<MarkSheet>(marks(id)),
  own: (id: string) => get<OwnMarks>(`${marks(id)}/me`),
  exportPath: (id: string) => `${marks(id)}:export`,
  fromFile: (id: string, revision: number, file: File) => recordFile("grades", `${marks(id)}:import-preview?revision=${revision}`, file),
  transcript: () => get<Transcript>("/v1/grades/me"),
  queue: (termId?: string) => get<GradeQueue>(`/v1/grades/queue${query({ term_id: termId })}`),
  schemes: (termId?: string) => get<Schemes>(`/v1/grades/schemes${query({ term_id: termId })}`),
  setScheme: (payload: { course_code: string; term_id: string; grading: string; components: Component[]; reason?: string }) => grade("scheme", payload),
  save: (payload: { section_id: string; revision: number; marks: { enrolment_id: string; component_key: string; value: string }[]; standings: { enrolment_id: string; standing: Standing; waiver: string }[] }) => grade("save", payload),
  share: (section_id: string) => grade("share", { section_id }),
  submit: (section_id: string) => grade("submit", { section_id }),
  approve: (section_id: string) => grade("approve", { section_id }),
  sendBack: (section_id: string, reason: string) => grade("return", { section_id, reason }),
  publish: (section_id: string) => grade("publish", { section_id }),
  publishMany: (section_ids: string[]) => grade("publish_many", { section_ids }),
  recognise: (payload: { section_id: string; enrolment_id: string; recognised: boolean; reason: string }) => grade("recognise", payload),
  setDue: (term_id: string, due_on: string) => grade("due", { term_id, due_on }),
  proposeChange: (payload: { section_id: string; enrolment_id: string; marks: { component_key: string; value: string }[]; standing?: Standing; reason: string; origin: ChangeOrigin; ticket_code?: string }) => grade("change_propose", payload),
  withdrawChange: (id: string) => grade("change_withdraw", { id }),
  decideChange: (id: string, approve: boolean, note: string) => grade("change_decide", { id, approve, ...(note ? { note } : {}) }),
  applyChange: (id: string) => grade("change_apply", { id }),
  appeals: () => get<{ items: Appeal[]; all: boolean }>("/v1/grades/appeals"),
  keepMark: (ticket_code: string, reason: string) => grade("appeal_keep", { ticket_code, reason }),
  changeAppealed: (ticket_code: string, marks: { component_key: string; value: string }[], reason: string) => grade("appeal_change", { ticket_code, marks, reason }),
  assignExaminer: (ticket_code: string, examiner_subject_id: string, reason: string) => grade("appeal_assign", { ticket_code, examiner_subject_id, ...(reason ? { reason } : {}) }),
  answerKeep: (id: string, approve: boolean, note: string) => grade("appeal_confirm", { id, approve, ...(note ? { note } : {}) }),
};

// -------------------------------------------------------------------------------------------------- student records
export interface FoundStudent { student_code: string; display_name: string | null; class_code: string | null }
export interface StudentRecord {
  person: { student_code: string; display_name: string | null; class_code: string | null; program_code: string | null; cohort: string | null };
  contact: Partial<Record<"personal_email" | "phone" | "address" | "emergency_name" | "emergency_phone" | "emergency_relation", string>>;
  classes: { id: string; section_code: string; course_name: string; credits: number; term_name: string; lecturer_name: string | null; absence: Absence | null }[];
  transcript: Transcript | null;
}
export const studentRecordsApi = {
  search: (q: string) => get<{ items: FoundStudent[]; more: boolean; limit: number; all_students: boolean }>(`/v1/student-records${query({ q })}`),
  open: (code: string) => get<StudentRecord>(`/v1/student-records/${encodeURIComponent(code)}`),
};
