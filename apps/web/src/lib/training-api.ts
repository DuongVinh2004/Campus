// Typed client for the simulated training office (docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 6): Phòng QLĐT,
// Ban Giám hiệu, trưởng bộ môn and the published timetable. Student registration lives in registration-api.ts and uses the
// same request helper and write flow.
//
// Shapes follow services/api/src/campus247/application/training/service.py (TrainingService): the request bodies carry
// exactly the keys its `_plan_*` methods accept (minus the id that sits in the path), the read types mirror its `*_view`
// and read methods. Every write is two calls, like room booking: a preview returns `effects` (sentences), `findings` and a
// `preview_id`; the confirmation names that preview_id with an Idempotency-Key and returns `{id, action, warnings,
// replayed, ...}`. A BLOCK finding means the confirmation would be refused (409 with the rule code and `findings`).
// Routes: services/api/src/campus247/presentation/training.py and registration.py. Every write route answers with the
// preview; `POST /v1/{training|registration}/previews/{id}:confirm` (no body) confirms it. Lists come as `{items}`.
import { serverText } from "@/lib/server-text";
import { vnToday } from "@/lib/vn-date";
import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { ApiClientError, plainStatusDetail, type ProblemDetails } from "./api/client";
import { answerWithin, isTimeout, noConnection, unanswered } from "./api/timeout";

export { ApiClientError };

// ------------------------------------------------------------------------------------------------ request helper
export type FindingLevel = "BLOCK" | "WARN" | "LIST";
/** One rule finding (plan section 4): code, level, Vietnamese sentence and the clause it rests on. */
export interface TrainingFinding { code: string; level: FindingLevel; message: string; basis: string; ref?: string }

/** A problem from the training API; `findings` is set when a confirmation was refused by the rules. */
export class TrainingApiError extends ApiClientError {
  readonly findings: TrainingFinding[];
  constructor(problem: ProblemDetails, findings: TrainingFinding[] = []) {
    super(problem);
    this.name = "TrainingApiError";
    this.findings = findings;
    Object.setPrototypeOf(this, TrainingApiError.prototype);
  }
}

export const newIdempotencyKey = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `k-${Date.now()}-${Math.random().toString(16).slice(2)}`;

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export async function trainingRequest<T>(method: Method, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const init: RequestInit = {
    method, credentials: "include",
    headers: { Accept: "application/json, application/problem+json", ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: answerWithin(path),
  };
  let response: Response;
  try {
    response = await fetch(`${CAMPUS_API_BASE_URL}${path}`, init);
  } catch (error) {
    throw new TrainingApiError({ type: "about:blank", title: "Lỗi kết nối", status: 0, detail: isTimeout(error) ? unanswered(method) : noConnection(), code: "NETWORK_ERROR", retryable: true });
  }
  if (!response.ok) {
    let json: Record<string, unknown> = {};
    try { json = await response.json(); } catch { /* not JSON */ }
    const detail = typeof json.detail === "string" && json.detail.trim() ? json.detail
      : response.status === 403 ? "Bạn không có quyền thực hiện thao tác này." : plainStatusDetail(response.status);
    throw new TrainingApiError({
      type: String(json.type ?? "about:blank"), title: String(json.title ?? ""), status: Number(json.status ?? response.status),
      detail, code: String(json.code ?? "HTTP_ERROR"), request_id: (json.request_id as string) || response.headers.get("x-request-id") || undefined,
    }, Array.isArray(json.findings) ? json.findings as TrainingFinding[] : []);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** A list read may come back bare or as `{items: [...]}`; screens always get the array. */
export function items<R>(value: R[] | { items?: R[] } | null | undefined): R[] {
  return Array.isArray(value) ? value : value?.items ?? [];
}

/** The Vietnamese sentence of a problem. The rule code stays out of it: `FindingList` names the rule in words. */
export function trainingErrorMessage(error: unknown, fallback = "Không thực hiện được. Hãy thử lại."): string {
  if (!(error instanceof ApiClientError)) return fallback;
  return error.message ? serverText(error.message) : fallback;
}

export function isForbidden(error: unknown): boolean {
  return error instanceof ApiClientError && (error.status === 403 || error.status === 401);
}

// ------------------------------------------------------------------------------------------- preview -> confirm
export interface TrainingPreview {
  preview_id: string;
  action?: string;
  /** What the action is, in Vietnamese (e.g. "Trình kế hoạch năm học"). */
  label?: string;
  can_confirm: boolean;
  findings: TrainingFinding[];
  /** What the confirmation will do, one sentence each (counts of sections, students to notify...). */
  effects: string[];
  expires_at?: string;
}
/** What a confirmation returns: the id written, the warnings it was written with, and the resource views. */
export interface WriteResult {
  id: string; action?: string; warnings?: TrainingFinding[]; replayed?: boolean; [key: string]: unknown;
}

/** Where a preview is confirmed: the office and the student each have their own confirm route (plan section 6). */
export function confirmPath(path: string, previewId: string): string {
  const scope = path.startsWith("/v1/registration") ? "/v1/registration" : "/v1/training";
  return `${scope}/previews/${encodeURIComponent(previewId)}:confirm`;
}

export interface WriteAction<T = WriteResult> {
  method: Method;
  path: string;
  body: Record<string, unknown>;
  /** The write route itself answers with a preview (findings, effects, preview_id); nothing is saved yet. */
  preview: () => Promise<TrainingPreview>;
  /** The key is per confirmation attempt; reuse it when retrying the same confirmation after a network failure. */
  confirm: (previewId: string, idempotencyKey?: string) => Promise<T>;
}

export function writeAction<T = WriteResult>(method: Exclude<Method, "GET">, path: string, body: Record<string, unknown> = {}): WriteAction<T> {
  const sendBody = method === "DELETE" && Object.keys(body).length === 0 ? undefined : body;
  return {
    method, path, body,
    preview: () => trainingRequest<TrainingPreview>(method, path, sendBody),
    // The stored preview holds the request; the confirmation only names it.
    confirm: (previewId, idempotencyKey = newIdempotencyKey()) =>
      trainingRequest<T>("POST", confirmPath(path, previewId), undefined, { "Idempotency-Key": idempotencyKey }),
  };
}

/** `POST /v1/training/terms/{id}:finalize` and `POST /v1/training/meetings/{id}/changes` exist (plan phase 5). */
export const FINALIZE_READY = true;

export const hasBlock = (findings: TrainingFinding[] | undefined) => (findings ?? []).some(f => f.level === "BLOCK");

// ------------------------------------------------------------------------------------------------------ types
export type YearStatus = "DRAFT" | "SUBMITTED" | "APPROVED";
export type TermStatus = "PLANNING" | "PUBLISHED" | "FINALIZED";
export type TermCode = "HK1" | "HK2" | "HK3";
export type TermKind = "MAIN" | "SUMMER";
export type RoundKind = "ENROL" | "WISH_COLLECT" | "WISH_ENROL" | "WITHDRAW";
export type SectionStatus = "DRAFT" | "OPEN" | "CANCELLED";
export type MeetingKind = "LT" | "TH" | "TN";
export type ExamKind = "MIDTERM" | "FINAL";
/** SQLite flags come back as 0/1. */
export type Flag = boolean | number;

export interface Period { no: number; starts: string; ends: string }

export interface RoundNotice { text?: string; reason_required?: boolean; min_credits_after?: number }
export interface TrainingRound {
  id: string; term_id: string; kind: RoundKind; planned_from: string; planned_to: string; opened_at?: string | null;
  closed_at?: string | null; notice?: RoundNotice; label?: string; is_open?: boolean;
}
export interface TrainingTerm {
  id: string; year_id: string; code: TermCode | string; name: string; kind: TermKind; starts_on: string; ends_on?: string;
  year_code?: string;
  teaching_weeks: number; exam_weeks: number; period_set: string; status: TermStatus; published_at?: string | null;
  /** Year week number of the term's first week (week 1 = the week of the year's first Monday). */
  first_week?: number;
  /** ISO date -> note, for the days off inside the term. */
  day_notes?: Record<string, string>;
  rounds?: TrainingRound[]; revision?: number;
}
export interface Decision { id: string; kind: "SUMMER_TERM" | "SPECIAL_SCHEDULE"; term_id?: string | null; section_id?: string | null; note: string; decided_by?: string; decided_at?: string }
export interface TrainingYear {
  id: string; code: string; name: string; starts_on: string; week1_monday: string; status: YearStatus;
  submitted_by?: string | null; submitted_at?: string | null; decided_by?: string | null; decided_at?: string | null; decision_note?: string | null;
  terms?: TrainingTerm[]; revision?: number;
  /** The approved version this draft adjusts; `decision_note` holds the reason until the board decides again. */
  amends_id?: string | null;
  // approvals only
  findings?: TrainingFinding[]; can_decide?: boolean; self_submitted?: boolean; decisions?: Decision[];
}
export interface Department { id?: string; code: string; name: string; faculty_code?: string | null; simulated?: Flag }
export interface TrainingCourse {
  id: string; code: string; name: string; credits: number; department_code?: string | null; counts_toward_credits: Flag;
  hours?: { lt?: number; th?: number; tn?: number }; room_kind?: string; special?: Flag; revision?: number;
}
export interface CurriculumItem {
  id: string; curriculum_id?: string; semester_no: number; course_code: string; course_name?: string | null; credits: number;
  required?: Flag; prerequisites: string[]; priors: string[]; corequisites: string[]; source_page?: string | number | null;
  counts_toward_credits?: Flag;
}
export interface Curriculum {
  id: string; program_code: string; cohort: string; name?: string; degree: string; semesters: number; total_credits: number;
  simulated?: Flag; source_catalog_id?: string | null; items?: CurriculumItem[];
}
/** A teaching plan of the document store that can be imported. */
export interface PlanDocument { id: string; major: string; cohort: string }
/** One line read from the KHGD PDF (`rows` of the import preview); `new_course` = not yet in the course catalog. */
export interface ImportRow {
  semester_no: number; course_code: string; course_name: string; credits: number; source_page: number | string;
  counts_toward_credits?: Flag; new_course?: boolean;
}
/** The preview merges the plan's view (`rows`, `semester_totals`, `total_credits`) into the response; `view` is accepted too. */
export interface ImportPreview extends TrainingPreview {
  rows?: ImportRow[]; semester_totals?: number[]; total_credits?: number;
  view?: { rows?: ImportRow[]; semester_totals?: number[]; total_credits?: number };
}
/** The rows, per-semester credit totals and the total of an import preview, wherever the API put them. */
export function importView(preview: ImportPreview): { rows: ImportRow[]; semesterTotals: number[]; totalCredits: number | null } {
  return {
    rows: preview.rows ?? preview.view?.rows ?? [],
    semesterTotals: preview.semester_totals ?? preview.view?.semester_totals ?? [],
    totalCredits: preview.total_credits ?? preview.view?.total_credits ?? null,
  };
}
export interface Meeting {
  id: string; section_id: string; code: string; weekday: number; period_from: number; period_to: number; room_code: string;
  /** Year week numbers. */
  weeks: number[]; kind: MeetingKind;
}
export interface ExamRoom { room_code: string; seats: number }
export interface Exam { id: string; section_id: string; kind: ExamKind; starts_at: string; ends_at: string; rooms: ExamRoom[]; note?: string }
export interface TrainingSection {
  id: string; term_id: string; course_id?: string; course_code: string; course_name: string; credits?: number; department_code?: string | null;
  section_code: string; capacity: number; active?: number; seats_left?: number; /** Students in line for a seat. */ waiting?: number; delivery: "ONSITE" | "ONLINE"; concentrated: Flag;
  target_classes: string[]; lecturer_subject_id?: string | null; lecturer_name?: string | null; status: SectionStatus;
  from_wishes?: Flag; meetings?: Meeting[]; exams?: Exam[]; revision?: number;
}
export type GridBy = "room" | "lecturer" | "class" | "course";
export interface GridItem {
  section_id: string; section_code: string; course_code: string; course_name: string; day: string; weekday: number;
  starts_at: string; ends_at: string; room_code: string; lecturer_name?: string | null; kind: MeetingKind; classes?: string[];
  meeting_id?: string; meeting_key?: string; period_from?: number | null; period_to?: number | null; findings?: TrainingFinding[];
  /** Cancelled for the shown week after the term was finalized; it can be restored. */
  cancelled?: boolean; cancel_reason?: string | null;
  /** Held here instead of its own week (`planned_week`), because that session was called off. */
  made_up?: boolean; planned_week?: number;
}
export interface TrainingGrid {
  term_id: string; term?: string; by: GridBy; week: number; period_set?: string;
  /** The seven dates (Monday first) of the shown week. */
  days: string[];
  groups: { key: string; items: GridItem[] }[];
  periods?: Period[];
  findings?: TrainingFinding[];
}
export interface FreeRoom { room_code: string; capacity: number; kind: string; free: boolean; busy_weeks: number[] }
export type WithdrawalStatus = "PENDING" | "APPROVED" | "REJECTED";
export interface Withdrawal {
  id: string; enrolment_id: string; reason: string; status: WithdrawalStatus; note?: string | null; decided_at?: string | null;
  created_at?: string; course_code: string; student_code?: string; term_id?: string; section_code?: string;
  display_name?: string; class_code?: string;
}
export interface WishSummary { course_code: string; course_name?: string | null; status: "OPEN" | "FULFILLED" | "DECLINED"; n: number }
export type ReportKind = "BELOW_MIN" | "NOT_REGISTERED";
/** A student whose registration for a term is stopped because the tuition fee came in late (QĐ 1486 Điều 19.4). */
export interface RegistrationHold { id: string; student_code: string; display_name?: string; class_code?: string; note: string; created_at: string }
export interface RoundReport {
  term_id: string; kind: ReportKind; count: number; unknown_program?: number;
  items: (TrainingFinding & { student_code: string; display_name?: string; class_code?: string })[];
}
/** One day off of the business calendar inside a term (GET /terms/{id}/days-off); `week` is the year week number. */
export interface DayOff { date: string; name: string; week: number; weekday: number }
export interface TermDaysOff { term_id: string; starts_on: string; ends_on: string; items: DayOff[]; source?: string;
  /** Years of the term whose public holidays nobody has entered yet: no mark there does not mean no day off. */
  undeclared_years?: number[] }
/** What the outbox did right after a finalization or a change: counts, or `deferred` when the background job takes over. */
export interface OutboxResult { materialized?: number; notified?: number; retry?: number; deferred?: boolean }
export interface FinalizeResult extends WriteResult { outbox?: OutboxResult }
export interface MeetingChangeBody { weeks: number[]; cancel?: boolean; weekday?: number; period_from?: number; period_to?: number; room_code?: string; reason: string }
export interface SyncState { term_id: string; pending: Record<string, number>; total: number; errors: string[] }
/** One weekly slot a lecturer teaches this term, in any department. */
export interface LecturerBusy {
  section_id: string; section_code: string; course_code: string; department_code?: string | null; meeting_id: string; weekday: number;
  period_from: number; period_to: number; starts: string; ends: string; weeks: number[]; room_code: string; kind: MeetingKind;
}
export interface Lecturer {
  subject_id: string; display_name: string; department_code?: string | null;
  /** Sections taught this term, teaching hours (50-minute class hours, QĐ 1486 Điều 3.2a) and the weekly slots, all departments. */
  sections?: number; teaching_hours?: number; busy?: LecturerBusy[];
}
export interface Assignments {
  term_id: string; term?: string; term_status?: TermStatus; scope?: "MEMBER" | "ALL"; departments?: string[]; department_names?: Record<string, string>;
  /** The first week that is not over, in a term that is final (1 otherwise): only from there a class can change hands. */
  from_week?: number; sections: TrainingSection[]; lecturers: Lecturer[];
}

// ------------------------------------------------------------------------------------------------------ calls
const T = "/v1/training";
const id = encodeURIComponent;
const qs = (params: Record<string, string | number | undefined | null>) => {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") search.set(k, String(v)); });
  const text = search.toString();
  return text ? `?${text}` : "";
};
type List<R> = R[] | { items?: R[] };
const list = async <R,>(path: string) => items(await trainingRequest<List<R>>("GET", path));
const get = <R,>(path: string) => trainingRequest<R>("GET", path);

export interface YearBody { code: string; name: string; starts_on: string; week1_monday: string }
export interface TermBody { code: TermCode; name: string; starts_on: string; teaching_weeks: number; exam_weeks: number; period_set: string }
export interface SectionBody { course_code: string; section_code: string; capacity: number; delivery: "ONSITE" | "ONLINE"; concentrated: boolean; target_classes: string[] }
export interface MeetingBody { code: string; weekday: number; period_from: number; period_to: number; room_code: string; weeks: number[]; kind: MeetingKind }
export interface ExamBody { kind: ExamKind; starts_at: string; ends_at: string; rooms: ExamRoom[]; note?: string }

export const trainingApi = {
  // Phòng QLĐT: year, terms, rounds
  years: () => list<TrainingYear>(`${T}/years`),
  createYear: (body: YearBody) => writeAction("POST", `${T}/years`, { ...body }),
  updateYear: (yearId: string, body: Partial<Omit<YearBody, "code">>) => writeAction("PUT", `${T}/years/${id(yearId)}`, body),
  submitYear: (yearId: string) => writeAction("POST", `${T}/years/${id(yearId)}:submit`),
  /** Takes an approved plan back to a draft, to be corrected and approved again. */
  amendYear: (yearId: string, reason: string) => writeAction("POST", `${T}/years/${id(yearId)}:amend`, { reason }),
  /** A draft that was never approved and has no terms left. */
  deleteYear: (yearId: string) => writeAction("DELETE", `${T}/years/${id(yearId)}`),
  terms: (yearId: string) => list<TrainingTerm>(`${T}/years/${id(yearId)}/terms`),
  createTerm: (yearId: string, body: TermBody) => writeAction("POST", `${T}/years/${id(yearId)}/terms`, { ...body }),
  updateTerm: (termId: string, body: Partial<Omit<TermBody, "code">>) => writeAction("PUT", `${T}/terms/${id(termId)}`, body),
  /** A term of a draft plan without classes or an opened round. */
  deleteTerm: (termId: string) => writeAction("DELETE", `${T}/terms/${id(termId)}`),
  rounds: (termId: string) => list<TrainingRound>(`${T}/terms/${id(termId)}/rounds`),
  createRound: (termId: string, body: { kind: RoundKind; planned_from: string; planned_to: string; notice?: RoundNotice }) =>
    writeAction("POST", `${T}/terms/${id(termId)}/rounds`, { ...body }),
  /** Both need a draft year plan and a round that was never opened. */
  updateRound: (roundId: string, body: { planned_from?: string; planned_to?: string; notice?: RoundNotice }) => writeAction("PUT", `${T}/rounds/${id(roundId)}`, body),
  deleteRound: (roundId: string) => writeAction("DELETE", `${T}/rounds/${id(roundId)}`),
  openRound: (roundId: string, notice?: RoundNotice) => writeAction("POST", `${T}/rounds/${id(roundId)}:open`, notice ? { notice } : {}),
  closeRound: (roundId: string) => writeAction("POST", `${T}/rounds/${id(roundId)}:close`),
  // catalog
  courses: () => list<TrainingCourse>(`${T}/courses`),
  createCourse: (body: { code: string; name: string; credits: number; department_code: string; counts_toward_credits: boolean; room_kind?: string; special?: boolean }) =>
    writeAction("POST", `${T}/courses`, { ...body }),
  updateCourse: (courseId: string, body: { name?: string; credits?: number; department_code?: string; room_kind?: string; counts_toward_credits?: boolean; special?: boolean }) =>
    writeAction("PUT", `${T}/courses/${id(courseId)}`, body),
  deleteCourse: (courseId: string) => writeAction("DELETE", `${T}/courses/${id(courseId)}`),
  departments: () => list<Department>(`${T}/departments`),
  createDepartment: (body: { code: string; name: string; faculty_code?: string }) => writeAction("POST", `${T}/departments`, { ...body }),
  curricula: async () => {
    const answer = await trainingRequest<List<Curriculum> & { documents?: PlanDocument[] }>("GET", `${T}/curricula`);
    return { items: items(answer), documents: answer.documents ?? [] };
  },
  /** Reads a KHGD PDF of the document catalog; nothing is saved until `importCurriculum`. */
  importCurriculumPreview: (body: { catalog_id: string; program_code: string; cohort: string; name?: string; degree?: string }) =>
    trainingRequest<ImportPreview>("POST", `${T}/curricula:import-preview`, body),
  importCurriculum: (previewId: string, idempotencyKey = newIdempotencyKey()) =>
    trainingRequest<WriteResult>("POST", `${T}/curricula:import`, { preview_id: previewId }, { "Idempotency-Key": idempotencyKey }),
  deleteCurriculum: (curriculumId: string) => writeAction("DELETE", `${T}/curricula/${id(curriculumId)}`),
  updateCurriculumItem: (curriculumId: string, itemId: string, body: { prerequisites: string[]; priors: string[]; corequisites: string[]; source_page: string }) =>
    writeAction("PUT", `${T}/curricula/${id(curriculumId)}/items/${id(itemId)}`, { ...body }),
  // sections, meetings, exams
  sections: (termId: string) => list<TrainingSection>(`${T}/terms/${id(termId)}/sections`),
  createSection: (termId: string, body: SectionBody) => writeAction("POST", `${T}/terms/${id(termId)}/sections`, { ...body }),
  updateSection: (sectionId: string, body: Partial<Omit<SectionBody, "course_code" | "section_code">>) => writeAction("PUT", `${T}/sections/${id(sectionId)}`, body),
  cancelSection: (sectionId: string, reason: string) => writeAction("DELETE", `${T}/sections/${id(sectionId)}`, { reason }),
  enrolClass: (sectionId: string, classCode: string) => writeAction("POST", `${T}/sections/${id(sectionId)}/enrol-class`, { class_code: classCode }),
  createMeeting: (sectionId: string, body: MeetingBody) => writeAction("POST", `${T}/sections/${id(sectionId)}/meetings`, { ...body }),
  updateMeeting: (meetingId: string, body: Partial<MeetingBody>) => writeAction("PUT", `${T}/meetings/${id(meetingId)}`, body),
  deleteMeeting: (meetingId: string) => writeAction("DELETE", `${T}/meetings/${id(meetingId)}`),
  /** One week (year week number) of the term, grouped by room, lecturer, class or course. */
  grid: (termId: string, by: GridBy, week: number) => get<TrainingGrid>(`${T}/terms/${id(termId)}/grid${qs({ by, week })}`),
  /** `weeks` (year week numbers, teaching weeks only) limits the check to the meeting's own week pattern; `moving` is the meeting to be moved, which does not hold its room against itself. */
  freeRooms: ({ weeks, ...q }: { term: string; weekday: number; from: number; to: number; kind?: string; capacity?: number; weeks?: number[]; moving?: string }) =>
    list<FreeRoom>(`${T}/rooms/free${qs({ ...q, weeks: weeks?.length ? weeks.join(",") : undefined })}`),
  daysOff: (termId: string) => get<TermDaysOff>(`${T}/terms/${id(termId)}/days-off`),
  createExam: (sectionId: string, body: ExamBody) => writeAction("POST", `${T}/sections/${id(sectionId)}/exams`, { ...body }),
  updateExam: (examId: string, body: Partial<Omit<ExamBody, "kind">>) => writeAction("PUT", `${T}/exams/${id(examId)}`, body),
  deleteExam: (examId: string) => writeAction("DELETE", `${T}/exams/${id(examId)}`),
  // publish, finalize (finalize: phase 5 of the plan)
  publishTerm: (termId: string) => writeAction("POST", `${T}/terms/${id(termId)}:publish`),
  /** Chốt danh sách lớp (action `term.finalize`); the confirmation carries `outbox`. */
  finalizeTerm: (termId: string) => writeAction<FinalizeResult>("POST", `${T}/terms/${id(termId)}:finalize`),
  /** Điều chỉnh buổi sau khi chốt (action `meeting.change`): other room or time, cancel (cancel: true) or restore (cancel: false) for the weeks given. */
  changeMeeting: (meetingId: string, body: MeetingChangeBody) =>
    writeAction<FinalizeResult>("POST", `${T}/meetings/${id(meetingId)}/changes`, { ...body }),
  // withdrawals, wishes, close-of-round lists, sync
  withdrawals: (q: { status?: WithdrawalStatus; term?: string } = {}) => list<Withdrawal>(`${T}/withdrawals${qs(q)}`),
  decideWithdrawal: (withdrawalId: string, decision: "APPROVED" | "REJECTED", note: string) =>
    writeAction("POST", `${T}/withdrawals/${id(withdrawalId)}:decide`, { decision, note }),
  wishes: (termId: string) => list<WishSummary>(`${T}/terms/${id(termId)}/wishes`),
  declineWishes: (termId: string, courseCode: string, reason: string) =>
    writeAction("POST", `${T}/terms/${id(termId)}/wishes:decline`, { course_code: courseCode, reason }),
  openSectionFromWishes: (termId: string, body: SectionBody) => writeAction("POST", `${T}/terms/${id(termId)}/wishes:open-section`, { ...body }),
  holds: (termId: string) => list<RegistrationHold>(`${T}/terms/${id(termId)}/holds`),
  setHolds: (termId: string, studentCodes: string[], note: string) => writeAction("POST", `${T}/terms/${id(termId)}/holds`, { student_codes: studentCodes, note }),
  liftHold: (holdId: string) => writeAction("DELETE", `${T}/holds/${id(holdId)}`),
  report: (termId: string, kind: ReportKind) => get<RoundReport>(`${T}/terms/${id(termId)}/reports/${id(kind)}`),
  sync: (termId: string) => get<SyncState>(`${T}/terms/${id(termId)}/sync`),
  // Ban Giám hiệu
  approvals: () => list<TrainingYear>(`${T}/approvals`),
  approveYear: (yearId: string, note: string) => writeAction("POST", `${T}/years/${id(yearId)}:approve`, { note }),
  returnYear: (yearId: string, note: string) => writeAction("POST", `${T}/years/${id(yearId)}:return`, { note }),
  createDecision: (body: { kind: Decision["kind"]; term_id?: string; section_code?: string; note: string }) => writeAction("POST", `${T}/decisions`, { ...body }),
  // trưởng bộ môn
  /** Without `termId` the API picks the current or next term of an approved year and says which in `term_id`, `term_status`. */
  assignments: (termId?: string) => get<Assignments>(`${T}/assignments${qs({ term: termId })}`),
  /** `reason` is needed once the term is final: the class is running and people are told why it changes hands. */
  assign: (sectionId: string, lecturerSubjectId: string, reason?: string) =>
    writeAction("POST", `${T}/sections/${id(sectionId)}/assignment`, { lecturer_subject_id: lecturerSubjectId, ...(reason ? { reason } : {}) }),
  // everyone
  publishedTerm: (termId: string) => get<TrainingTerm & { sections: TrainingSection[] }>(`${T}/published/terms/${id(termId)}`),
};

// ------------------------------------------------------------------------------------------------ period sets
// The periods of a term come from the API (`periods` of the grid); the client keeps no copy of the period tables. Only the
// labels of the sets the year form offers live here.
export const PERIOD_SET_LABEL: Record<string, string> = {
  HUCE_15: "15 tiết mỗi ngày",
  DEMO_CA4: "4 ca mỗi ngày (mô phỏng)",
};

/** "HH:MM" in Vietnam time of an ISO datetime. */
export function hhmm(isoDateTime: string): string {
  const d = new Date(isoDateTime);
  if (Number.isNaN(d.getTime())) return isoDateTime.slice(11, 16);
  return d.toLocaleTimeString("en-GB", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hour12: false });
}

/** The periods a time span covers (any overlap), as [from, to]; null when it touches none. */
export function spanPeriods(periods: Period[], starts: string, ends: string): [number, number] | null {
  const hit = periods.filter(p => p.starts < ends && starts < p.ends).map(p => p.no);
  return hit.length ? [Math.min(...hit), Math.max(...hit)] : null;
}

// ------------------------------------------------------------------------------------------------------ labels
/** "2027-2028" as people write it; the code itself keeps the hyphen. */
export const yearText = (code: string) => code.replace(/^(\d{4})-(\d{4})$/, "$1–$2");
/** A term's name with its year. Names typed by hand can leave the year out, and two years then read alike. */
export const termName = (term: Pick<TrainingTerm, "name" | "year_code">) =>
  /\d{4}/.test(term.name) || !term.year_code ? term.name : `${term.name} năm học ${yearText(term.year_code)}`;
export const YEAR_STATUS_LABEL: Record<YearStatus, string> = { DRAFT: "Bản nháp", SUBMITTED: "Đã trình, chờ duyệt", APPROVED: "Đã duyệt" };
export const TERM_STATUS_LABEL: Record<TermStatus, string> = { PLANNING: "Đang lập", PUBLISHED: "Đã công bố", FINALIZED: "Đã chốt" };
export const TERM_CODE_LABEL: Record<TermCode, string> = { HK1: "Học kỳ 1", HK2: "Học kỳ 2", HK3: "Học kỳ phụ" };
export const ROUND_KIND_LABEL: Record<RoundKind, string> = {
  ENROL: "Đăng ký học phần", WISH_COLLECT: "Lấy nguyện vọng mở lớp", WISH_ENROL: "Đăng ký lớp nguyện vọng", WITHDRAW: "Rút bớt học phần",
};
export const SECTION_STATUS_LABEL: Record<SectionStatus, string> = { DRAFT: "Bản nháp", OPEN: "Mở", CANCELLED: "Đã hủy" };
export const MEETING_KIND_LABEL: Record<MeetingKind, string> = { LT: "Lý thuyết", TH: "Thực hành", TN: "Thí nghiệm" };
export const EXAM_KIND_LABEL: Record<ExamKind, string> = { MIDTERM: "Giữa kỳ", FINAL: "Cuối kỳ" };
export const WITHDRAWAL_STATUS_LABEL: Record<WithdrawalStatus, string> = { PENDING: "Chờ xử lý", APPROVED: "Đã chấp nhận", REJECTED: "Không chấp nhận" };
export const WISH_STATUS_LABEL = { OPEN: "Đang chờ", FULFILLED: "Đã mở lớp", DECLINED: "Không mở" } as const;
/** Teaching room kinds of ops_rooms (access_matrix.TEACHING_ROOM_KINDS). */
export const ROOM_KIND_LABEL: Record<string, string> = { lecture: "Phòng học", lab: "Phòng thí nghiệm", hall: "Hội trường", studio: "Xưởng, studio" };
export const WEEKDAY_LABEL = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
export const GRID_BY_LABEL: Record<GridBy, string> = { room: "Phòng", lecturer: "Giảng viên", class: "Lớp", course: "Học phần" };

/** The rules of the training office by name (domain/training/rules.py RULES): what people read instead of the code. */
export const FINDING_LABEL: Record<string, string> = {
  TERM_WEEKS_TOO_FEW: "Học kỳ thiếu tuần", TWO_MAIN_TERMS: "Số học kỳ chính", SUMMER_TERM_NEEDS_DECISION: "Học kỳ phụ chưa có quyết định",
  YEAR_PLAN_LATE: "Kế hoạch năm học trễ hạn", TIMETABLE_LATE: "Thời khóa biểu trễ hạn", NOT_SPREAD: "Lịch học chưa trải đều", OUTSIDE_TEACHING_HOURS: "Ngoài khung giờ giảng dạy", CONCENTRATED_LOAD: "Học tập trung quá tải",
  SPECIAL_NEEDS_DECISION: "Cần quyết định riêng", ONLINE_SHARE: "Tỷ lệ học trực tuyến", ROOM_CLASH: "Trùng phòng", ROOM_TOO_SMALL: "Phòng không đủ chỗ",
  ROOM_KIND: "Sai loại phòng", ON_DAY_OFF: "Rơi vào ngày nghỉ", LECTURER_CLASH: "Giảng viên trùng giờ", LECTURER_OUTSIDE_DEPARTMENT: "Giảng viên khác bộ môn",
  SECTION_UNASSIGNED: "Chưa có giảng viên", SECTION_FULL: "Lớp đã đủ chỗ", SECTION_NOT_OFFERED: "Lớp không mở cho bạn", STUDENT_CLASH: "Trùng giờ", DUPLICATE_COURSE: "Đã có lớp của học phần này",
  CREDITS_ABOVE_MAX: "Vượt số tín chỉ tối đa", CREDITS_BELOW_MIN: "Dưới số tín chỉ tối thiểu", NOT_REGISTERED: "Chưa đăng ký học", TUITION_HOLD: "Đang dừng đăng ký do học phí", ROUND_CLOSED: "Ngoài thời gian mở đợt",
  COREQUISITE_MISSING: "Thiếu học phần song hành", COREQUISITE_DROP: "Vướng học phần song hành", PREREQUISITE_MISSING: "Thiếu học phần tiên quyết", PREREQUISITE_PENDING: "Học phần tiên quyết chưa có điểm", PRIOR_MISSING: "Thiếu học phần học trước",
  FINAL_OUTSIDE_EXAM_WEEKS: "Thi ngoài tuần thi", EXAM_STUDENT_CLASH: "Sinh viên trùng lịch thi", EXAM_SEATS: "Phòng thi thiếu chỗ",
  MEETING_OUTSIDE_TERM: "Buổi học ngoài học kỳ", MIDTERM_OUTSIDE_TERM: "Thi giữa kỳ ngoài học kỳ", EXAM_CLASS_CLASH: "Thi trùng giờ học", ROOM_OUT_OF_SERVICE: "Phòng tạm ngừng sử dụng",
  COURSE_CREDITS_DIFFER: "Số tín chỉ lệch danh mục", CREDITS_CHANGED: "Đổi số tín chỉ", NO_RULE: "Chưa có quy định",
  RELATION_ORDER: "Sai thứ tự học phần", ROUND_OFF_PLAN: "Mở đợt ngoài kế hoạch", CLASS_GRADED: "Bảng điểm đã gửi", CLASS_RECORDED: "Đã có điểm danh hoặc điểm", WITHDRAW_BELOW_NOTICE: "Rút xuống dưới mức tín chỉ tối thiểu",
};
/** A rule without a name here (a newer server) is still said by its message; the heading stays general. */
/** A finding without a clause behind it carries a dash; the screens then leave the "Căn cứ" line out. */
export const hasBasis = (basis?: string) => !!basis && !/^[\s—–-]*$/.test(basis);
export const findingLabel = (code: string) => FINDING_LABEL[code] ?? "Vướng quy định";

export function roundState(round: Pick<TrainingRound, "opened_at" | "closed_at">): "PLANNED" | "OPEN" | "CLOSED" {
  return round.closed_at ? "CLOSED" : round.opened_at ? "OPEN" : "PLANNED";
}
/** Still open after the last day of its plan: nothing closes a round but an officer. */
export const roundLate = (round: Pick<TrainingRound, "opened_at" | "closed_at" | "planned_to">) => roundState(round) === "OPEN" && round.planned_to < vnToday();
export const ROUND_STATE_LABEL = { PLANNED: "Chưa mở", OPEN: "Đang mở", CLOSED: "Đã đóng" } as const;

/** dd/mm/yyyy of an ISO date or datetime (Vietnam time), or the input when it is not a date. */
export function viDate(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value.length === 10 ? `${value}T00:00:00+07:00` : value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric" });
}
/** Hour and minute in Vietnam time, e.g. "09:00": the end of a slot that starts on the same day. */
export function viTime(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hour12: false });
}

export function viDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** The year week today falls in, kept inside `weeks`: the first before they start, the last once they are over. */
export function weekOfToday(weeks: number[], week1Monday: string | undefined, now: number = Date.now()): number {
  if (!week1Monday) return weeks[0] ?? 1;
  const today = Math.floor((now - Date.parse(`${week1Monday.slice(0, 10)}T00:00:00+07:00`)) / (7 * 86_400_000)) + 1;
  return weeks.includes(today) ? today : today > weeks[weeks.length - 1] ? weeks[weeks.length - 1] : weeks[0] ?? 1;
}

/** Year week numbers of the term (teaching weeks, then exam weeks). */
export function termWeeks(term: Pick<TrainingTerm, "first_week" | "starts_on" | "teaching_weeks" | "exam_weeks">, week1Monday?: string) {
  const first = term.first_week ?? (week1Monday ? Math.floor((Date.parse(term.starts_on) - Date.parse(week1Monday)) / (7 * 86_400_000)) + 1 : 1);
  const range = (from: number, n: number) => Array.from({ length: n }, (_, i) => from + i);
  return { first, teaching: range(first, term.teaching_weeks), exam: range(first + term.teaching_weeks, term.exam_weeks) };
}
