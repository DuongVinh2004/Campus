// Typed client for round 2 of the class records: programme, class advisors, coursework, exam lists, requests to sit an exam later, sessions
// called off and made up, the board's week. Shapes follow services/api/src/campus247/application/{records,training}. Writes as in records-api.ts.
import { fileRequest, get, query, recordAction, type Absence, type RecordAction, type RecordPreview, type Term, type Transcript } from "./records-api";
import { takeAway, underOneKey } from "./one-key";
import { trainingRequest, writeAction } from "./training-api";

// -------------------------------------------------------------------------------------------------------- programme
export type CourseState = "DONE" | "FAILED" | "WAITING" | "STUDYING" | "REGISTERED" | "TODO";
export interface ProgrammeCourse {
  course_code: string; course_name: string; credits: number; required: boolean; counts: boolean; state: CourseState; letter: string | null; score_x10: number | null; behind: boolean;
}
export type ConditionCode = "FAILED_RATIO" | "DEBT" | "TERM_AVERAGE" | "TOTAL_AVERAGE";
/** One condition of QĐ 1486 Điều 11.1; `touched` is null while the figure is missing. */
export interface Condition { code: ConditionCode; limit: number; op: string; value: number | null; touched: boolean | null }
export type WarningStatus = "TOUCHED" | "CLEAR" | "OPEN" | "UNKNOWN";
export interface StudyWarning {
  status: WarningStatus;
  /** Why nothing can be said (status UNKNOWN), and whether every earlier result of the student is known here. */
  why?: "NO_RULE" | "OTHER_COHORT" | "NO_COHORT" | "HISTORY" | "NO_PROGRAMME" | "FIGURES" | null; history?: boolean; term_name: string; year_code: string; waiting: number; registered_credits: number; failed_credits: number; debt_credits: number;
  term_average_x100: number | null; total_average_x100: number | null; year_level: number | null; first_term: boolean; conditions: Condition[]; basis: string;
}
export interface Advisor { display_name: string | null; department_code: string | null; contact: string }
export interface Programme {
  programme: { name: string; cohort: string; semesters: number; total_credits: number; simulated: boolean } | null;
  earned_credits: number; total_credits: number | null; percent: number | null; required_left: number | null; average_x100: number | null; rank: string | null; year_level: number | null;
  semester_now: number | null; failed: number; behind: number; semesters: { semester_no: number; items: ProgrammeCourse[] }[]; outside: { course_code: string; course_name: string }[];
  warning: StudyWarning | null; advisor?: Advisor | null;
  /** Set when results before this term are not in the application: the figures start here. */
  since?: { term_name: string; year_code: string } | null;
}

// --------------------------------------------------------------------------------------------------------- advising
export interface AdvisedClass {
  class_code: string; students: number; program_code: string | null; program_name?: string | null; cohort: string | null;
  advisor: { subject_id: string; display_name: string | null; active: boolean; contact: string; since: string; mine: boolean } | null;
}
export interface Lecturer { subject_id: string; display_name: string | null; department_code: string | null; department_name?: string | null; classes?: string[] }
export interface AdvisedStudent {
  student_code: string; display_name: string | null; class_code: string | null; average_x100: number | null; earned_credits: number; total_credits: number | null; failed: number; behind: number;
  absent_over: number; warning: WarningStatus | null; conditions: Condition[]; attention: 0 | 1 | 2 | 3;
}
export interface WarnedStudent {
  student_code: string; display_name: string | null; class_code: string | null; term_name: string; year_code: string; conditions: Condition[]; complete: boolean; failed_credits: number;
  registered_credits: number; debt_credits: number; term_average_x100: number | null; total_average_x100: number | null;
}
export interface StudyRecord {
  person: { student_code: string; display_name: string | null; class_code: string | null; program_code: string | null; cohort: string | null };
  contact: { personal_email: string; phone: string }; programme: Programme; transcript: Transcript;
  classes: { id: string; section_code: string; course_name: string; credits: number; term_name: string; lecturer_name: string | null; absence: Absence | null }[];
}
const advise = (action: string, payload: object) => recordAction("advising", `advising.${action}`, payload);
export const progressApi = {
  mine: () => get<Programme>("/v1/programme/me"),
  classes: () => get<{ items: AdvisedClass[]; can_assign: boolean; all_classes: boolean; lecturers: Lecturer[] }>("/v1/advising/classes"),
  one: (code: string) => get<{ class_code: string; items: AdvisedStudent[]; advisor: Advisor | null; can_edit_contact: boolean; basis: string }>(`/v1/advising/classes/${encodeURIComponent(code)}`),
  student: (code: string) => get<StudyRecord>(`/v1/advising/students/${encodeURIComponent(code)}`),
  warnings: () => get<{ items: WarnedStudent[]; judged: number; waiting: number; unknown: number; basis: string }>("/v1/advising/warnings"),
  warningsPath: "/v1/advising/warnings:export",
  assign: (payload: { class_code: string; subject_id: string; reason?: string }) => advise("assign", payload),
  end: (class_code: string, reason: string) => advise("end", { class_code, reason }),
  contact: (class_code: string, contact: string) => advise("contact", { class_code, contact }),
};

// ------------------------------------------------------------------------------------------------------- coursework
export interface HandedFile { id: string; filename: string; media_type: string; byte_size: number; created_at: string; download_url: string }
export interface AssignmentHead {
  id: string; section_id: string; section_code: string; course_name: string; title: string; due_at: string; late_until: string | null; late_penalty_pct: number;
  status: "DRAFT" | "OPEN" | "CANCELLED"; status_label: string; phase: "ON_TIME" | "LATE" | "OVER"; component_key: string; weight: number; revision: number;
}
export interface OwnWork { attempts: number; submitted_at: string | null; late: boolean; score_x10: number | null; returned_at: string | null }
export interface WorkCounts { students: number; submitted: number; marked: number; returned: number; to_mark: number }
export interface AssignmentItem extends AssignmentHead { counts?: WorkCounts; mine?: OwnWork }
export interface Attempt { attempt: number; body: string; submitted_at: string; late: boolean; files: HandedFile[] }
export interface Assignment extends AssignmentItem {
  instructions: string; max_attempts: number; accepts_text: boolean; accepts_files: boolean; opened_at: string | null; note: string;
  limits: { files: number; file_bytes: number; text: number; kinds: string }; can: { manage: boolean; submit: boolean };
  why_not?: string | null; waiting_files?: HandedFile[]; submissions?: Attempt[];
  mark?: { score_x10: number; before_penalty_x10: number; feedback: string; attempt: number; returned_at: string } | null;
}
export interface SubmissionRow {
  no: number; student_code: string; display_name: string | null; class_code: string | null; attempts: number; submission: Attempt | null; score_x10: number | null; counted_x10: number | null;
  feedback: string; returned_at: string | null; newer: boolean;
}
export interface Submissions extends AssignmentHead { counts: WorkCounts; items: SubmissionRow[]; components: { key: string; label: string; weight_pct: number }[] }
export interface AssignmentForm {
  id?: string; revision?: number; section_id?: string; title: string; instructions: string; component_key: string; weight: number; due_at: string; late_until: string | null; late_penalty_pct: number;
  max_attempts: number; accepts_text: boolean; accepts_files: boolean; publish: boolean;
}
const work = (action: string, payload: object) => recordAction("assignments", `assignment.${action}`, payload);
const one = (id: string) => `/v1/assignments/${encodeURIComponent(id)}`;
export const assignmentsApi = {
  list: (section_id?: string) => get<{ items: AssignmentItem[]; can_manage: boolean }>(`/v1/assignments${query({ section_id })}`),
  one: (id: string) => get<Assignment>(one(id)),
  submissions: (id: string) => get<Submissions>(`${one(id)}/submissions`),
  addFile: (id: string, file: File) => underOneKey(["handed-file", id, file.name, file.size, file.lastModified], async (key): Promise<HandedFile> =>
    (await fileRequest("POST", `${one(id)}/files`, file, { "X-File-Name": encodeURIComponent(file.name), "Idempotency-Key": key })).json()),
  // A kind of its own: the server lets go of the file altogether, so the same one sent again is kept anew under the key it had.
  removeFile: (id: string) => takeAway("dropped-file", id, () => trainingRequest<{ removed: boolean }>("DELETE", `/v1/assignments/files/${encodeURIComponent(id)}`)),
  save: (form: AssignmentForm) => work("save", form),
  cancel: (id: string, reason: string) => work("cancel", { id, ...(reason ? { reason } : {}) }),
  submit: (assignment_id: string, body: string, file_ids: string[]) => work("submit", { assignment_id, body, file_ids }),
  mark: (id: string, revision: number, marks: { student_code: string; value: string; feedback: string; attempt: number }[]) => work("mark", { id, revision, marks }),
  giveBack: (id: string, revision: number) => work("return", { id, revision }),
  /** The preview is one of the mark sheet: it is confirmed there. */
  toMarkSheet: (section_id: string, component_key: string, revision: number, missing_as_zero: boolean): RecordAction => ({
    preview: () => trainingRequest<RecordPreview>("POST", `/v1/assignments/sections/${encodeURIComponent(section_id)}:marks-preview`, { component_key, revision, missing_as_zero }),
    confirm: recordAction("grades", "grades.save", {}).confirm,
  }),
};

// ------------------------------------------------------------------------------------------------------------ exams
export interface ExamHead {
  exam_id: string; section_id: string; section_code: string; course_code: string; course_name: string; term_id: string; term_name: string; year_code: string; kind: string; kind_label: string;
  starts_at: string; ends_at: string; note: string; status: "DRAFT" | "PUBLISHED" | null; status_label: string; revision: number;
}
export interface ExamLine extends ExamHead {
  students?: number; seats?: number; rooms?: string[]; placed?: number; stale?: string[]; absent?: number; recorded?: boolean; proctors_lacking?: number;
  room_code?: string; duty?: string; duty_label?: string; /** The timetable no longer has the exam in this room. */ moved?: boolean;
}
export interface Candidate { candidate_no: string; student_code: string; display_name: string | null; class_code: string | null; over_limit: boolean; /** Allowed to sit it later. */ deferred?: boolean; presence: "PRESENT" | "ABSENT" | null; note: string }
export interface ExamRoom {
  room_code: string; seats: number; revision: number; recorded_at: string | null; items: Candidate[];
  proctors: { subject_id: string; display_name: string | null; duty: string; duty_label: string }[];
}
export interface ExamList extends ExamHead {
  sort: string; prefix: string; rooms: ExamRoom[]; stale: string[]; students: number; sorts: Record<string, string>; duties: Record<string, string>; proctors_wanted: number; limit_pct: number;
  lecturers: Lecturer[]; can: { arrange: boolean; record: boolean }; why_not: string | null;
}
export interface OwnExam extends Omit<ExamHead, "status" | "status_label" | "revision"> { published: boolean; candidate_no: string | null; room_code: string | null; /** The rooms changed after the list was made. */ moved?: boolean; /** The student may sit it on another day. */ deferred?: boolean; rooms: string[]; past: boolean }
export type RequestStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
export interface ExamRequest {
  id: string; exam_id: string; section_code: string; course_name: string; kind_label: string | null; starts_at: string | null; student_code: string; display_name: string | null; class_code: string | null;
  reason: string; status: RequestStatus; status_label: string; note: string; created_at: string; decided_at: string | null;
}
export interface ExamToDefer { exam_id: string; course_name: string; section_code: string; kind_label: string; starts_at: string }
const arrange = (action: string, payload: object) => recordAction("exam-lists", `exam_list.${action}`, payload);
const defer = (action: string, payload: object) => recordAction("exam-lists/requests", `exam_request.${action}`, payload);
export const examsApi = {
  list: (term_id?: string) => get<{ items: ExamLine[]; can_arrange: boolean; terms: Term[]; term_id: string | null; sorts?: Record<string, string> }>(`/v1/exam-lists${query({ term_id })}`),
  one: (id: string) => get<ExamList>(`/v1/exam-lists/${encodeURIComponent(id)}`),
  exportPath: (id: string) => `/v1/exam-lists/${encodeURIComponent(id)}:export`,
  mine: async () => (await get<{ items: OwnExam[] }>("/v1/exam-lists/me")).items,
  build: (payload: { exam_ids: string[]; sort?: string; prefix?: string; renumber?: boolean; reason?: string }) => arrange("build", payload),
  move: (payload: { exam_id: string; student_code: string; room_code: string; reason?: string }) => arrange("move", payload),
  proctors: (exam_id: string, revision: number, proctors: { subject_id: string; room_code: string; duty: string }[]) => arrange("proctors", { exam_id, revision, proctors }),
  publish: (exam_ids: string[]) => arrange("publish", { exam_ids }),
  presence: (payload: { exam_id: string; room_code: string; revision: number; absent: { student_code: string; note: string }[]; reason?: string }) => arrange("presence", payload),
  requests: () => get<{ items: ExamRequest[]; can_decide: boolean; can_ask: ExamToDefer[]; basis: string }>("/v1/exam-lists/requests"),
  askLater: (exam_id: string, reason: string) => defer("create", { exam_id, reason }),
  cancelRequest: (id: string) => defer("cancel", { id }),
  answer: (id: string, approve: boolean, note: string) => defer("decide", { id, approve, ...(note ? { note } : {}) }),
};

// --------------------------------------------------------------------------------------- sessions called off, made up
export interface Slot { starts_at: string; ends_at: string; room_code: string }
export interface TaughtSession {
  meeting_id: string; week: number; section_id: string; section_code: string; course_name: string; term_id: string; /** Seats a room needs for this class. */ capacity: number; lecturer_name: string | null; planned: Slot; held: Slot | null; made_up: boolean; reason: string;
}
export interface MakeupPlace { day: string; period_from: number; period_to: number; room_code?: string }
export interface TeachingRequest extends TaughtSession {
  id: string; ask_reason: string; status: "PENDING" | "APPROVED" | "REJECTED" | "RETRACTED"; status_label: string; note: string | null; created_at: string; mine: boolean; proposed: MakeupPlace | null;
  asked_by?: string | null; /** The class was given to somebody else after the request. */ lecturer_changed?: boolean;
}
export interface TeachingTerm { id: string; name: string; starts_on: string; ends_on: string; periods: { no: number; starts: string; ends: string }[] }
export interface TeachingChanges { items: TeachingRequest[]; to_make_up: TaughtSession[]; made_up: TaughtSession[]; mine: TaughtSession[]; can_decide: boolean; can_ask: boolean; terms: TeachingTerm[] }
const T = "/v1/training";
export const teachingApi = {
  all: () => get<TeachingChanges>(`${T}/teaching-requests`),
  rooms: async (term: string, place: { day: string; period_from: number; period_to: number }) => (await get<{ items: { room_code: string; capacity: number; kind: string }[] }>(
    `${T}/makeups/rooms${query({ term, day: place.day, period_from: String(place.period_from), period_to: String(place.period_to) })}`)).items,
  ask: (body: { meeting_id: string; week: number; reason: string; makeup?: MakeupPlace }) => writeAction("POST", `${T}/teaching-requests`, body),
  retract: (id: string) => writeAction("DELETE", `${T}/teaching-requests/${encodeURIComponent(id)}`),
  /** `makeup` left out: as the lecturer proposed; null: without a session to make it up. */
  decide: (id: string, body: { approve: boolean; note?: string; makeup?: MakeupPlace | null }) => writeAction("POST", `${T}/teaching-requests/${encodeURIComponent(id)}:decide`, body),
  setMakeup: (body: { meeting_id: string; week: number; reason: string; makeup: MakeupPlace }) => writeAction("POST", `${T}/makeups`, { ...body }),
  cancelMakeup: (body: { meeting_id: string; week: number; reason: string }) => writeAction("POST", `${T}/makeups:cancel`, body),
};

// ------------------------------------------------------------------------------------------------- the board's week
/** `count` null: fewer than `fewer_than`; both null: held back, because it would give another group away. */
export interface PeopleCount { count: number | null; fewer_than: number | null }
export interface WeekDepartment { department_code: string | null; department_name: string; classes: number; planned: number; held: number; cancelled: number; not_taken: number; sheets: Record<string, number>; overdue: number }
export interface BoardWeek {
  from: string; to: string; term: { id: string; name: string; year_code: string } | null; departments: WeekDepartment[];
  totals: Record<"classes" | "planned" | "held" | "cancelled" | "not_taken" | "overdue", number>; to_make_up: number; sheet_states: Record<string, string>; attendance: boolean; grades: boolean;
  exams: { coming: number; without_list: number; days: number; deferrals_waiting: PeopleCount } | null; warnings: { touched: PeopleCount; clear: PeopleCount; waiting: PeopleCount; unknown: PeopleCount; basis: string } | null;
  cases: { open: number; overdue: number; new_in_7_days: number } | null;
}
export const overviewApi = { week: () => get<BoardWeek>("/v1/overview/week") };
