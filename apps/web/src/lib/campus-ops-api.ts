// Typed client for the durable campus operations API (rooms, timetable, notifications, tickets, staff, admin).
// All calls use the same-origin entry point and the session cookie; state-changing calls that must not be
// repeated carry an Idempotency-Key.
import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { takeAway, underOneKey } from "./one-key";
import { ApiClient, ApiClientError, SESSION_EXPIRED_MESSAGE } from "./api/client";

export { ApiClientError };

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });
const newKey = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `k-${Date.now()}-${Math.random().toString(16).slice(2)}`);

export function problemMessage(error: unknown, fallback = "Không thực hiện được. Hãy thử lại."): string {
  // The error's message is the API detail, except for a 401, where it is the sign-in text instead of the raw English.
  if (error instanceof ApiClientError) return error.message || fallback;
  return fallback;
}

// ---------------------------------------------------------------- rooms
export type RoomKind = "lecture" | "lab" | "meeting" | "study" | "hall" | "studio";
export interface Room {
  id: string; room_code: string; display_name: string; building: string; floor: number; capacity: number;
  kind: RoomKind; features: string[]; status: "ACTIVE" | "MAINTENANCE"; source: string;
  // How the signed-in person may take it (UAM): BOOK = confirmed at once, REQUEST = waits for approval, null = not allowed.
  booking_mode?: "BOOK" | "REQUEST" | null;
}
export interface BookingLimits { open: string; close: string; min_minutes: number; max_minutes: number; step_minutes: number; horizon_days: number; max_active_bookings: number; closed_weekdays?: number[]; closed_on_holidays?: boolean }
export interface RoomList { items: Room[]; buildings: string[]; source: string; limits: BookingLimits }
export interface BusyInterval { starts_at: string; ends_at: string; type: "BOOKING" | "CLASS" | "EXAM"; label: string }
export interface Availability { room: Room; date: string; open: string; close: string; busy: BusyInterval[]; limits: BookingLimits; closed?: string | null }
export interface AvailabilityBatch { date: string; open: string; close: string; limits: BookingLimits; items: { room: Room; busy: BusyInterval[] }[]; missing: string[]; closed?: string | null }
export const MAX_AVAILABILITY_BATCH = 60;
export interface BookingPreviewRequest { room_id: string; date: string; start: string; end: string; purpose: string; attendees: number }
export interface BookingAlternative { room_id: string; room_code: string; room_name: string; building: string; date: string; start: string; end: string; reason: string }
export interface BookingPreview {
  preview_id: string; can_confirm: boolean; problems: string[]; conflicts: BusyInterval[]; expires_at: string; notice: string;
  alternatives?: BookingAlternative[]; approval_required?: boolean;
  summary: { room_id: string; room_code: string; room_name: string; starts_at: string; ends_at: string; purpose: string; attendees: number };
}
export interface Booking {
  id: string; booking_id: string; code: string; room_id: string; room_code: string; room_name: string; building: string;
  starts_at: string; ends_at: string; purpose: string; attendees: number; status: "CONFIRMED" | "CANCELLED" | "PENDING" | "REJECTED" | "EXPIRED";
  created_at: string; cancelled_at: string | null; can_cancel: boolean; replayed?: boolean;
  owner_display?: string; decided_by_display?: string | null; decided_at?: string | null; decision_note?: string | null; cancel_reason?: string | null; room_status?: string | null;
}
/** What a change of a room's status leaves to do: bookings to come, and classes or exams of the booking window, still in it. */
export interface RoomStatusChange { room: Room; changed: boolean; bookings: number; lessons: number }
export interface RoomRequest extends Booking { conflicts?: BusyInterval[]; can_decide?: boolean }

export const roomsApi = {
  list: (params: { building?: string; kind?: string; min_capacity?: number; q?: string } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== "" && v !== 0) qs.set(k, String(v)); });
    return client().get<RoomList>(`/v1/rooms${qs.size ? `?${qs}` : ""}`);
  },
  availability: (roomId: string, date: string) => client().get<Availability>(`/v1/rooms/${encodeURIComponent(roomId)}/availability?date=${encodeURIComponent(date)}`),
  // Every listed room's busy times for one day in one request (at most MAX_AVAILABILITY_BATCH ids).
  availabilityMany: (roomIds: string[], date: string) =>
    client().get<AvailabilityBatch>(`/v1/rooms/availability?date=${encodeURIComponent(date)}&room_ids=${roomIds.map(encodeURIComponent).join(",")}`),
  preview: (body: BookingPreviewRequest) => client().post<BookingPreview>("/v1/rooms/book/preview", body),
  // The key is per confirmation attempt; reuse the same key when retrying after a network failure.
  confirm: (previewId: string, idempotencyKey: string = newKey()) =>
    client().post<Booking>("/v1/rooms/book", { preview_id: previewId }, { "Idempotency-Key": idempotencyKey }),
  mine: () => client().get<{ items: Booking[] }>("/v1/rooms/bookings/mine"),
  cancel: (bookingId: string, reason = "") => client().post<Booking>(`/v1/rooms/bookings/${encodeURIComponent(bookingId)}/cancel`, { reason }),
  // For the officers who manage rooms (403 for everyone else): PENDING = teaching rooms to answer, CONFIRMED = everyone's
  // bookings still to come, which an officer may take back with a reason.
  requests: (status: "PENDING" | "CONFIRMED" | "REJECTED" = "PENDING") =>
    client().get<{ items: RoomRequest[] }>(`/v1/rooms/requests?status=${status}`),
  decide: (bookingId: string, decision: "APPROVE" | "REJECT", note = "") =>
    client().post<Booking>(`/v1/rooms/requests/${encodeURIComponent(bookingId)}/decision`, { decision, note }),
  setStatus: (roomId: string, status: Room["status"], reason = "") =>
    client().post<RoomStatusChange>(`/v1/rooms/${encodeURIComponent(roomId)}/status`, { status, reason }),
  newKey,
};

// ------------------------------------------------------------- schedule
export type ScheduleKind = "CLASS" | "EXAM" | "PERSONAL";
export interface ScheduleItem {
  id: string; kind: ScheduleKind; course_code: string; course_name: string; starts_at: string; ends_at: string;
  location_label: string; instructor_display_name: string; note: string; source_system: string; editable: boolean;
  /** Held at another time than the timetable of the term said: when it was planned for. */
  planned_at?: string; /** Called off and made up, not only moved. */ made_up?: boolean;
  /** The place of a session that is not held when it was planned: where it is held instead, null when nowhere yet. Only in `not_held`. */
  not_held?: true; held?: { starts_at: string; ends_at: string; location_label: string } | null;
}
export interface ScheduleResponse { not_held?: ScheduleItem[]; items: ScheduleItem[]; page: { next_cursor: string | null; has_more: boolean; limit: number }; sources: string[]; holidays?: { date: string; name: string; approved: boolean }[]; view?: "STUDY" | "TEACHING" }
export interface PersonalEventInput { title: string; starts_at: string; ends_at: string; location?: string; note?: string }

/** The reader's timetable as a calendar file (the feature `schedule.ics`). */
export const scheduleIcsHref = (fromIso: string, toIso: string) =>
  `${CAMPUS_API_BASE_URL}/v1/students/me/schedule.ics?from=${encodeURIComponent(fromIso)}&to=${encodeURIComponent(toIso)}`;

export const scheduleApi = {
  list: (fromIso: string, toIso: string) =>
    client().get<ScheduleResponse>(`/v1/students/me/schedule?from=${encodeURIComponent(fromIso)}&to=${encodeURIComponent(toIso)}`),
  create: (body: PersonalEventInput) => underOneKey(["event", body], key => client().post<ScheduleItem>("/v1/students/me/schedule/events", body, { "Idempotency-Key": key })),
  update: (id: string, body: PersonalEventInput) => client().put<ScheduleItem>(`/v1/students/me/schedule/events/${encodeURIComponent(id)}`, body),
  remove: (id: string) => takeAway("event", id, () => client().delete<{ id: string; deleted: boolean }>(`/v1/students/me/schedule/events/${encodeURIComponent(id)}`)),
};

// -------------------------------------------------------- notifications
/** `link` is null when its page belongs to a feature that is switched off (the notice itself stays). */
export interface AppNotification { id: string; kind: string; title: string; body: string; link: string | null; created_at: string; read: boolean }
export interface NotificationList { items: AppNotification[]; unread_count: number }

export interface PushConfig { enabled: boolean; public_key: string | null; subscriptions: number; reason: string | null; privacy?: string }

export const notificationsApi = {
  list: (opts: { unreadOnly?: boolean; limit?: number } = {}) =>
    client().get<NotificationList>(`/v1/notifications?unread_only=${opts.unreadOnly ? "true" : "false"}&limit=${opts.limit ?? 50}`),
  markRead: (id: string) => client().post<{ updated: number }>(`/v1/notifications/${encodeURIComponent(id)}/read`, {}),
  markAllRead: () => client().post<{ updated: number }>("/v1/notifications/read-all", {}),
  pushConfig: () => client().get<PushConfig>("/v1/notifications/push/config"),
  pushSubscribe: (subscription: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    client().post<PushConfig>("/v1/notifications/push/subscriptions", subscription),
  pushUnsubscribe: (endpoint: string) => client().post<PushConfig & { removed: number }>("/v1/notifications/push/subscriptions:remove", { endpoint }),
  pushCheck: (endpoint: string) => client().post<{ mine: boolean }>("/v1/notifications/push/subscriptions:check", { endpoint }),
};

// -------------------------------------------------------------- tickets
export type TicketStatus = "SUBMITTED" | "IN_REVIEW" | "NEED_INFO" | "RESOLVED" | "REJECTED" | "CANCELLED";
export type ServiceKind = "STUDENT_CERTIFICATE" | "GRADE_APPEAL" | "GENERAL_SUPPORT";
/** The office's own words; what a student reads is ticket.status.* in the dictionaries. */
export const TICKET_STATUS_LABEL: Record<TicketStatus, string> = {
  SUBMITTED: "Chờ tiếp nhận", IN_REVIEW: "Đang xử lý", NEED_INFO: "Chờ sinh viên bổ sung",
  RESOLVED: "Đã giải quyết", REJECTED: "Từ chối", CANCELLED: "Đã hủy",
};
export const SERVICE_KIND_LABEL: Record<ServiceKind, string> = {
  STUDENT_CERTIFICATE: "Giấy xác nhận sinh viên đang học", GRADE_APPEAL: "Phúc khảo kết quả học tập", GENERAL_SUPPORT: "Hỗ trợ thủ tục học vụ",
};
export interface Ticket {
  id: string; code: string; service_kind: ServiceKind; service_label: string; title: string; summary: string;
  fields: Record<string, string>; status: TicketStatus; priority: string; owner_display: string; owner_code: string;
  assignee_display: string | null; created_at: string; updated_at: string; due_at: string | null; overdue: boolean; sla_paused?: boolean; replayed?: boolean;
  unit?: string; unit_label?: string; sla_basis?: "WORKING_DAYS_APPROVED" | "WORKING_DAYS_DEMO" | "CALENDAR_DAYS";
}
export interface TicketAttachment {
  id: string; filename: string; media_type: string; byte_size: number; created_at: string; uploader_display: string;
  uploader_role_label: string; is_mine: boolean; download_url: string;
}
export interface TicketRating { score: number; comment: string; created_at: string }
export const ATTACHMENT_ACCEPT = "application/pdf,image/png,image/jpeg";
export const ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024;
export interface TicketEvent { id: string; kind: "CREATED" | "CLAIMED" | "STAFF_REPLY" | "STUDENT_REPLY" | "STATUS_CHANGE" | "NOTE" | "ATTACHMENT" | "TRANSFER" | "STUDENT_NUDGE"; actor_role: string; actor_role_label?: string; actor_kind?: "student" | "staff" | "system"; is_mine?: boolean; actor_display: string; body: string; visibility: "PUBLIC" | "INTERNAL"; created_at: string }
export type TicketAction = "claim" | "takeover" | "reply" | "status" | "note" | "cancel" | "reopen" | "attach" | "transfer" | "nudge" | "rate";
export interface TicketDetail extends Ticket {
  events: TicketEvent[]; allowed_actions: TicketAction[];
  attachments?: TicketAttachment[]; rating?: TicketRating | null; units?: Record<string, string> | null;
  /** To the desk: why closing this case by hand leaves something undone. */
  caution?: string;
}
export interface SubmitTicketInput { service_kind: ServiceKind; title?: string; summary: string; fields?: Record<string, string> }
/** `own_units`: the offices whose cases this officer sees; null for all of them. */
export interface StaffQueue { items: Ticket[]; counts: Record<TicketStatus, number>; overdue: number; own_units?: string[] | null; units?: { key: string; label: string; open: number }[] }
export interface ReplyTemplate { id: string; title: string; body: string; created_by_display: string; updated_at: string }

/** Upload one file to a case as the raw request body (the server sniffs the real type and scans it). */
export const uploadTicketAttachment = (ticketId: string, file: File) =>
  underOneKey(["file", ticketId, file.name, file.size, file.lastModified], key => sendTicketFile(ticketId, file, key));
async function sendTicketFile(ticketId: string, file: File, key: string): Promise<TicketAttachment> {
  const response = await fetch(`${CAMPUS_API_BASE_URL}/v1/tickets/${encodeURIComponent(ticketId)}/attachments`, {
    method: "POST", credentials: "include", cache: "no-store", body: file,
    headers: { "Content-Type": file.type || "application/octet-stream", "X-File-Name": encodeURIComponent(file.name), "Idempotency-Key": key },
  });
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = response.status === 401 ? SESSION_EXPIRED_MESSAGE : value && typeof value.detail === "string" ? value.detail : "Không gửi được tệp. Hãy thử lại.";
    throw new Error(detail);
  }
  return value as TicketAttachment;
}
export const attachmentHref = (path: string) => `${CAMPUS_API_BASE_URL}${path}`;

/** Fill the placeholders of a reply template from the case. */
export function fillTemplate(body: string, ticket: Pick<Ticket, "owner_display" | "code" | "service_label">): string {
  return body.replaceAll("{ho_ten}", ticket.owner_display).replaceAll("{ma_ho_so}", ticket.code).replaceAll("{loai_thu_tuc}", ticket.service_label);
}

export const ticketsApi = {
  mine: () => client().get<{ items: Ticket[] }>("/v1/tickets"),
  detail: (id: string) => client().get<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}`),
  submit: (body: SubmitTicketInput, idempotencyKey: string = newKey()) => client().post<Ticket>("/v1/tickets", body, { "Idempotency-Key": idempotencyKey }),
  /** `key` stays the same while the same text is sent again, so a reply whose answer was lost is not kept twice. */
  reply: (id: string, text: string) => underOneKey(["reply", id, text], key =>
    client().post<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}/reply`, { body: text }, { "Idempotency-Key": key })),
  cancel: (id: string, reason = ""): Promise<TicketDetail> => takeAway("ticket", id, () => client().post<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}/cancel`, { reason }),
    async refused => { const now = await ticketsApi.detail(id); if (now.status !== "CANCELLED") throw refused; return now; }),
  reopen: (id: string, text: string) => client().post<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}/reopen`, { body: text }),
  nudge: (id: string) => client().post<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}/nudge`, {}),
  rate: (id: string, score: number, comment = "") => client().post<TicketDetail>(`/v1/tickets/${encodeURIComponent(id)}/rating`, { score, comment }),
  newKey,
};

export const staffApi = {
  queue: (opts: { status?: string; mine?: boolean; q?: string; unit?: string } = {}) => {
    const qs = new URLSearchParams();
    if (opts.status) qs.set("status", opts.status);
    if (opts.unit) qs.set("unit", opts.unit);
    if (opts.mine) qs.set("mine", "true");
    if (opts.q) qs.set("q", opts.q);
    return client().get<StaffQueue>(`/v1/staff/tickets${qs.size ? `?${qs}` : ""}`);
  },
  detail: (id: string) => client().get<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}`),
  claim: (id: string) => client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/claim`, {}),
  takeover: (id: string, reason: string) => client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/takeover`, { reason }),
  /** `lastEvent` is the newest line the officer had read: the server does not decide a case over something newer from the student. */
  reply: (id: string, text: string, setStatus?: "IN_REVIEW" | "NEED_INFO" | "RESOLVED" | "REJECTED", lastEvent?: string) =>
    underOneKey(["staff-reply", id, text, setStatus], key => client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/reply`,
      { body: text, ...(setStatus ? { set_status: setStatus } : {}), ...(lastEvent ? { last_event: lastEvent } : {}) }, { "Idempotency-Key": key })),
  setStatus: (id: string, status: "IN_REVIEW" | "NEED_INFO" | "RESOLVED" | "REJECTED", reason: string) =>
    client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/status`, { status, reason }),
  note: (id: string, text: string) => underOneKey(["note", id, text], key =>
    client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/note`, { body: text }, { "Idempotency-Key": key })),
  transfer: (id: string, unit: string, reason: string) => client().post<TicketDetail>(`/v1/staff/tickets/${encodeURIComponent(id)}/transfer`, { unit, reason }),
  templates: () => client().get<{ items: ReplyTemplate[]; placeholders: Record<string, string> }>("/v1/staff/reply-templates"),
  createTemplate: (title: string, body: string) => underOneKey(["template", title, body], key =>
    client().post<ReplyTemplate>("/v1/staff/reply-templates", { title, body }, { "Idempotency-Key": key })),
  updateTemplate: (id: string, title: string, body: string) => client().put<ReplyTemplate>(`/v1/staff/reply-templates/${encodeURIComponent(id)}`, { title, body }),
  archiveTemplate: (id: string) => takeAway("template", id, () => client().delete<{ id: string; archived: boolean }>(`/v1/staff/reply-templates/${encodeURIComponent(id)}`)),
  agentBrief: (id: string) => client().post<AgentBrief>(`/v1/staff/tickets/${encodeURIComponent(id)}/agent-brief`, {}),
};

/** AG5 case brief: facts by code, the verified answer for the case, and a checked draft (or null). Nothing is sent. */
export interface AgentBrief {
  ticket_id: string;
  facts: string[];
  rules: { response_class: string; text: string; citations: { source_title: string; locator?: { section_path?: string | null; page_start?: number | null; page_end?: number | null } }[] };
  draft_reply: string | null;
  note: string;
}

// ---------------------------------------------------------------- admin
export interface AdminOverview {
  tickets: { by_status: Partial<Record<TicketStatus, number>>; overdue: number; total: number };
  bookings: { by_status: Record<string, number>; upcoming: number };
  rooms: { by_status: Record<string, number>; total: number };
  schedule_entries: number;
  recent_audit: Array<{ at: string; actor: string; action: string; resource: string }>;
  data_sources: { rooms: string; timetable: string; note: string };
  kpis?: ServiceKpis;
}
export interface BusinessCalendarView {
  calendar_id: string; version: string; approval_status: string; approved: boolean; resolution_working_days: number;
  weekly_windows: { weekday: number; label: string; start: string; end: string }[]; holidays: { date: string; name: string }[];
  rooms: { closed_weekdays: number[]; closed_weekday_labels: string[]; closed_on_holidays: boolean }; notes: string;
}
export interface ServiceKpis {
  sla_on_time: { numerator: number; denominator: number; rate: number | null };
  /** Cases still open past their due time: not part of the figure above, which is about closed cases. */
  open_past_due?: number;
  csat: { count: number; average: number | null; distribution: Record<string, number> };
  first_response_hours_median: { value: number | null; cases: number };
  reopened_cases: number; calendar: BusinessCalendarView | null; note: string;
}
export interface AuditEntry { id: number; at: string; actor: string; actor_id: string; action: string; resource: string; resource_id: string; detail: Record<string, unknown> }
export interface AuditPage { items: AuditEntry[]; next_before_id: number | null; actions: string[] }
export interface AuditFilters { actor?: string; action?: string; resource?: string; from?: string; to?: string }
export interface AdminAccount {
  subject_id: string; display_name: string; username: string; roles: string[]; code: string; source: string; class_code?: string | null;
  locked: boolean; lock_reason: string | null; lockable: boolean; editable?: boolean; can_reset?: boolean;
}
/** One try at the sign-in form. A name nobody owns comes without a subject: a person may have typed a password there. */
export interface SignInEntry {
  at: string; cursor: number; outcome: "OK" | "WRONG" | "THROTTLED" | "LOCKED" | "WRONG_CODE" | "CODE_ASKED";
  subject_id: string | null; display_name: string | null; network: string; admin: boolean;
}
export interface AdminRecord {
  kind: string; kind_label: string; id: string; code: string; title: string; note: string;
  deleted_at: string | null; deleted_by?: string; reason?: string;
}
/** `deletable`: false for the training office's records, which are deleted on its own pages and restored here. */
export interface AdminRecordKind { kind: string; label: string; deletable: boolean }
const auditQuery = (filters: AuditFilters, extra: Record<string, string> = {}) => {
  const qs = new URLSearchParams();
  Object.entries({ ...filters, ...extra }).forEach(([k, v]) => { if (v) qs.set(k, v); });
  return qs.size ? `?${qs}` : "";
};
export const adminApi = {
  overview: () => client().get<AdminOverview>("/v1/admin/overview"),
  audit: (filters: AuditFilters = {}, beforeId?: number) =>
    client().get<AuditPage>(`/v1/admin/audit${auditQuery(filters, beforeId ? { before_id: String(beforeId) } : {})}`),
  auditCsvHref: (filters: AuditFilters = {}) => `${CAMPUS_API_BASE_URL}/v1/admin/audit.csv${auditQuery(filters)}`,
  accounts: (q = "", role = "") => client().get<{ items: AdminAccount[]; total: number; roles: string[]; note: string }>(`/v1/admin/accounts${auditQuery({}, { q, role })}`),
  signIns: (before?: number) => client().get<{ items: SignInEntry[]; next: number | null }>(`/v1/admin/sign-ins${before ? `?before=${before}` : ""}`),
  setLock: (subjectId: string, locked: boolean, reason = "") =>
    client().post<{ subject_id: string; locked: boolean }>(`/v1/admin/accounts/${encodeURIComponent(subjectId)}/lock`, { locked, reason }),
  records: (state: "live" | "deleted", kind = "", q = "") =>
    client().get<{ items: AdminRecord[]; more: boolean; kinds: AdminRecordKind[] }>(`/v1/admin/records${auditQuery({}, { state, kind, q })}`),
  deleteRecord: (kind: string, id: string, reason: string) =>
    client().post<{ deleted: boolean }>(`/v1/admin/records/${kind}/${encodeURIComponent(id)}:delete`, { reason }),
  restoreRecord: (kind: string, id: string) =>
    client().post<{ restored: boolean; warnings: { code: string; message: string }[] }>(`/v1/admin/records/${kind}/${encodeURIComponent(id)}:restore`, {}),
};

const AUDIT_LABELS: Record<string, string> = {
  "training.import_demo": "Nạp dữ liệu đào tạo mô phỏng", "training.link_existing": "Nối dữ liệu có sẵn với Phòng Đào tạo",
  "training.materialize": "Đưa lịch đã phát hành vào thời khóa biểu",
  // Every write of the training office is logged as training.<action> (ACTIONS in application/training/service.py).
  "training.year.create": "Tạo kế hoạch năm học", "training.year.update": "Sửa kế hoạch năm học", "training.year.delete": "Bỏ kế hoạch năm học",
  "training.year.submit": "Trình kế hoạch năm học", "training.year.amend": "Điều chỉnh kế hoạch năm học đã duyệt",
  "training.year.approve": "Duyệt kế hoạch năm học", "training.year.return": "Trả lại kế hoạch năm học",
  "training.decision.create": "Ra quyết định của Ban Giám hiệu", "training.term.create": "Thêm học kỳ",
  "training.term.update": "Sửa học kỳ", "training.term.delete": "Bỏ học kỳ khỏi kế hoạch", "training.round.create": "Thêm đợt đăng ký", "training.round.update": "Sửa đợt đăng ký", "training.round.delete": "Bỏ đợt đăng ký", "training.round.open": "Mở đợt đăng ký",
  "training.round.close": "Đóng đợt đăng ký", "training.department.create": "Thêm bộ môn", "training.course.create": "Thêm học phần",
  "training.course.update": "Sửa học phần", "training.course.delete": "Xóa học phần",
  "training.curriculum.import": "Nhập kế hoạch giảng dạy", "training.curriculum.delete": "Xóa chương trình đào tạo", "training.curriculum.restore": "Khôi phục chương trình đào tạo",
  "training.curriculum.item_update": "Sửa học phần trong chương trình",
  "training.section.create": "Mở lớp học phần", "training.section.update": "Sửa lớp học phần",
  "training.section.cancel": "Hủy lớp học phần", "training.section.enrol_class": "Ghi danh theo lớp hành chính",
  "training.section.assign": "Phân công giảng viên", "training.meeting.create": "Thêm buổi học", "training.meeting.update": "Sửa buổi học",
  "training.meeting.delete": "Xóa buổi học", "training.exam.create": "Xếp lịch thi", "training.exam.update": "Sửa lịch thi",
  "training.exam.delete": "Xóa lịch thi", "training.term.publish": "Công bố thời khóa biểu",
  "training.term.finalize": "Chốt danh sách lớp và phát hành lịch", "training.meeting.change": "Điều chỉnh buổi học sau khi chốt",
  "training.wishes.open_section": "Mở lớp theo nguyện vọng", "training.withdrawal.decide": "Xử lý yêu cầu rút bớt học phần",
  "training.enrol.create": "Đăng ký học phần", "training.enrol.cancel": "Hủy đăng ký học phần",
  "training.enrol.swap": "Đổi lớp học phần", "training.queue.join": "Vào danh sách chờ", "training.queue.leave": "Rời danh sách chờ", "training.queue.place": "Xếp chỗ từ danh sách chờ",
  "training.withdrawal.create": "Gửi yêu cầu rút bớt học phần", "training.wish.create": "Gửi nguyện vọng mở lớp",
  "training.withdrawal.retract": "Rút lại yêu cầu rút bớt học phần", "training.wish.retract": "Rút lại nguyện vọng mở lớp",
  "training.wishes.decline": "Không mở lớp theo nguyện vọng",
  "training.hold.set": "Dừng đăng ký do học phí", "training.hold.lift": "Cho đăng ký trở lại",
  "room.book": "Đặt phòng", "room.cancel": "Hủy đặt phòng", "room.expire": "Yêu cầu phòng hết hạn", "ticket.submit": "Gửi hồ sơ", "ticket.claim": "Nhận xử lý hồ sơ",
  "ticket.takeover": "Nhận thay hồ sơ", "ticket.status": "Đổi trạng thái hồ sơ", "ticket.staff_reply": "Cán bộ phản hồi", "ticket.student_reply": "Sinh viên phản hồi",
  "ticket.cancel": "Hủy hồ sơ", "ticket.reopen": "Mở lại hồ sơ", "ticket.note": "Ghi chú nội bộ", "ticket.attach": "Đính kèm tệp",
  "ticket.attachment_read": "Mở tệp đính kèm", "ticket.nudge": "Đề nghị đẩy nhanh", "ticket.rate": "Đánh giá hồ sơ",
  "ticket.transfer": "Chuyển đơn vị", "template.create": "Tạo mẫu trả lời", "template.update": "Sửa mẫu trả lời",
  "template.archive": "Lưu trữ mẫu trả lời", "account.lock": "Khóa tài khoản", "account.unlock": "Mở khóa tài khoản",
  "account.create": "Tạo tài khoản", "account.import": "Tạo tài khoản từ tệp", "account.update": "Sửa tài khoản", "account.reset_second_step": "Gỡ xác thực hai bước", "account.second_step_on": "Bật xác thực hai bước", "account.second_step_off": "Tắt xác thực hai bước", "account.recovery_codes": "Đổi mã dự phòng", "account.recovery_code_used": "Đăng nhập bằng mã dự phòng", "account.reset_password": "Cấp mật khẩu tạm",
  "account.clear_contact": "Xóa thông tin liên hệ của một người", "account.password": "Tự đổi mật khẩu", "account.profile": "Sửa thông tin liên hệ của mình", "account.sessions_closed": "Đăng xuất thiết bị khác",
  "classes.export": "Tải danh sách lớp", "classes.sample_data": "Nạp dữ liệu lớp học mô phỏng", "attendance.save": "Ghi điểm danh", "attendance.export": "Tải bảng điểm danh",
  "leave.create": "Gửi đơn xin nghỉ", "leave.cancel": "Hủy đơn xin nghỉ", "leave.decide": "Trả lời đơn xin nghỉ",
  "grades.scheme": "Đặt cơ cấu điểm", "grades.save": "Nhập điểm", "grades.share": "Cho xem điểm quá trình", "grades.recognise": "Ghi công nhận tín chỉ", "grades.submit": "Gửi duyệt bảng điểm",
  "grades.approve": "Duyệt bảng điểm", "grades.return": "Trả lại bảng điểm", "grades.publish": "Công bố điểm", "grades.due": "Đặt hạn gửi điểm", "grades.export": "Tải bảng điểm",
  "grades.change_propose": "Đề nghị sửa điểm", "grades.change_decide": "Trả lời đề nghị sửa điểm", "grades.change_apply": "Áp dụng điểm đã sửa", "grades.change_withdraw": "Rút đề nghị sửa điểm", "grades.publish_many": "Công bố điểm nhiều lớp", "student_record.view": "Mở hồ sơ sinh viên",
  "advising.assign": "Phân công cố vấn học tập",
  "advising.end": "Thôi phân công cố vấn",
  "advising.contact": "Lưu cách liên hệ",
  "assignment.save": "Lưu bài tập",
  "assignment.cancel": "Hủy bài tập",
  "assignment.submit": "Nộp bài",
  "assignment.mark": "Lưu điểm bài tập",
  "assignment.return": "Trả bài",
  "exam_list.build": "Lập danh sách dự thi",
  "exam_list.move": "Chuyển phòng thi",
  "exam_list.proctors": "Phân công giám thị",
  "exam_list.publish": "Công bố danh sách dự thi",
  "exam_list.presence": "Ghi vắng thi",
  "exam_request.create": "Gửi đơn hoãn thi",
  "exam_request.cancel": "Hủy đơn hoãn thi",
  "exam_request.decide": "Trả lời đơn hoãn thi",
  "grades.appeal_assign": "Phân công người chấm phúc khảo",
  "grades.appeal_change": "Gửi đề nghị sửa điểm sau phúc khảo",
  "grades.appeal_keep": "Gửi đề nghị giữ nguyên điểm",
  "grades.appeal_confirm": "Trả lời đề nghị giữ nguyên điểm",
  "training.teaching.request": "Gửi đơn xin nghỉ dạy",
  "training.teaching.retract": "Rút đơn xin nghỉ dạy",
  "training.teaching.decide": "Trả lời đơn xin nghỉ dạy",
  "training.makeup.set": "Xếp buổi dạy bù",
  "training.makeup.cancel": "Hủy buổi dạy bù",
  "advising.class": "Mở lớp cố vấn",
  "advising.student": "Mở hồ sơ học tập của sinh viên",
  "advising.warnings": "Mở danh sách chạm điều kiện cảnh báo",
  "advising.export": "Tải danh sách chạm điều kiện cảnh báo",
  "assignment.file_refused": "Tệp bài nộp bị từ chối",
  "assignment.file": "Gửi tệp bài tập",
  "assignment.file_read": "Mở tệp bài nộp",
  "exam_list.export": "Tải danh sách dự thi",
  "ticket.closed_from_records": "Đóng hồ sơ phúc khảo từ bảng điểm",
  "audit.export": "Xuất nhật ký", "source.read": "Mở nguồn trích dẫn", "push.subscribe": "Bật thông báo trên máy", "push.unsubscribe": "Tắt thông báo trên máy",
  "push.release": "Gỡ thông báo trên máy của tài khoản trước",
  "reminders.preferences": "Cài đặt nhắc nhở",
  "schedule.create": "Thêm lịch cá nhân", "schedule.update": "Sửa lịch cá nhân", "schedule.delete": "Xóa lịch cá nhân",
  "seed.rooms": "Nạp dữ liệu phòng mô phỏng", "seed.timetable": "Nạp thời khóa biểu mô phỏng", "seed.tickets": "Nạp hồ sơ mô phỏng",
  "seed.timetable.align": "Căn thời khóa biểu theo học kỳ", "room.request": "Gửi yêu cầu mượn phòng", "room.approve": "Duyệt yêu cầu mượn phòng",
  "room.reject": "Từ chối yêu cầu mượn phòng", "ticket.close": "Đóng hồ sơ", "ticket.create": "Tạo hồ sơ", "ticket.update": "Cập nhật hồ sơ",
  "ticket.handover": "Chuyển giao hồ sơ", "ticket.delete": "Xóa hồ sơ", "ticket.restore": "Khôi phục hồ sơ",
  "room.maintenance": "Báo phòng bảo trì", "room.reopen": "Mở lại phòng", "room.delete": "Xóa phòng", "room.restore": "Khôi phục phòng", "room.booking_delete": "Xóa lượt đặt phòng",
  "room.booking_restore": "Khôi phục lượt đặt phòng", "template.restore": "Khôi phục mẫu trả lời",
  "training.course.restore": "Khôi phục học phần", "training.meeting.restore": "Khôi phục buổi học", "training.exam.restore": "Khôi phục lịch thi",
  "privacy.request": "Gửi yêu cầu về dữ liệu cá nhân", "privacy.request_cancel": "Hủy yêu cầu về dữ liệu cá nhân",
  "privacy.take": "Nhận xử lý yêu cầu dữ liệu cá nhân", "privacy.complete": "Thực hiện yêu cầu dữ liệu cá nhân",
  "privacy.reject": "Không thực hiện yêu cầu dữ liệu cá nhân", "privacy.export": "Tải bản sao dữ liệu của mình",
  // Guided procedures write PROCEDURE_<state> (application/procedures/service.py).
  PROCEDURE_STARTED: "Bắt đầu thủ tục", PROCEDURE_COLLECTING: "Điền thông tin thủ tục", PROCEDURE_BLOCKED: "Thủ tục chưa đủ điều kiện",
  PROCEDURE_READY_FOR_PREVIEW: "Thủ tục đủ thông tin", PROCEDURE_PREVIEWED: "Xem trước hồ sơ thủ tục",
  PROCEDURE_SUBMITTED: "Gửi hồ sơ từ thủ tục", PROCEDURE_CANCELLED: "Hủy thủ tục", PROCEDURE_EXPIRED: "Thủ tục hết hạn",
  PROCEDURE_RECHECKED: "Kiểm lại thủ tục theo bản mới",
  // Official announcements (application/announcements/service.py).
  ANNOUNCEMENT_CREATED: "Tạo thông báo", ANNOUNCEMENT_UPDATED: "Sửa bản nháp thông báo", ANNOUNCEMENT_DRAFT_HIDDEN: "Xóa bản nháp thông báo",
  ANNOUNCEMENT_SUBMITTED: "Xác nhận gửi thông báo", ANNOUNCEMENT_APPROVED: "Duyệt thông báo", ANNOUNCEMENT_REJECTED: "Từ chối thông báo",
  ANNOUNCEMENT_SENT_FIRST: "Gửi thông báo khẩn trước khi duyệt", ANNOUNCEMENT_FIRST_CONFIRMED: "Xem lại thông báo khẩn đã gửi", ANNOUNCEMENT_FIRST_REFUSED: "Thu hồi thông báo khẩn sau khi xem lại",
  ANNOUNCEMENT_DUTY_ADDED: "Phân công người trực gửi thông báo khẩn", ANNOUNCEMENT_DUTY_REMOVED: "Bỏ lịch trực gửi thông báo khẩn",
  ANNOUNCEMENT_UNSCHEDULED: "Hủy lịch gửi thông báo", ANNOUNCEMENT_PUBLISH_STARTED: "Bắt đầu gửi thông báo",
  ANNOUNCEMENT_PUBLISHED: "Gửi thông báo đến người nhận", ANNOUNCEMENT_EXPIRED: "Thông báo hết hạn", ANNOUNCEMENT_RECONCILED: "Bổ sung người nhận thông báo",
  ANNOUNCEMENT_REVISED: "Sửa thông báo đã gửi", ANNOUNCEMENT_WITHDRAWN: "Thu hồi thông báo",
  ANNOUNCEMENT_REVISION_SUBMITTED: "Gửi bản sửa thông báo đi duyệt", ANNOUNCEMENT_REVISION_REJECTED: "Từ chối bản sửa thông báo",
  ANNOUNCEMENT_REVISION_DISCARDED: "Bỏ bản sửa thông báo chờ duyệt",
  ANNOUNCEMENT_PENDING_ACKS_VIEWED: "Xem ai chưa xác nhận đã đọc", ANNOUNCEMENT_DELETED: "Xóa thông báo", ANNOUNCEMENT_RESTORED: "Khôi phục thông báo",
};
export function auditActionLabel(action: string): string {
  if (AUDIT_LABELS[action]) return AUDIT_LABELS[action];
  if (action.startsWith("schedule.")) return "Lịch cá nhân";
  if (action.startsWith("PROCEDURE_")) return "Thủ tục";
  if (action.startsWith("ANNOUNCEMENT_")) return "Thông báo nhà trường";
  // A new action the list does not know yet still reads as words.
  const area: Record<string, string> = { room: "Phòng học", ticket: "Hồ sơ", seed: "Nạp dữ liệu mô phỏng", template: "Mẫu trả lời", account: "Tài khoản",
    knowledge: "Nguồn tài liệu", learning: "Học liệu", push: "Thông báo trên máy", policy: "Quy chế",
    training: "Đào tạo", privacy: "Dữ liệu cá nhân", classes: "Lớp học", attendance: "Điểm danh", leave: "Đơn xin nghỉ", grades: "Điểm",
    advising: "Cố vấn học tập", assignment: "Bài tập", exam_list: "Danh sách dự thi", exam_request: "Đơn hoãn thi" };
  const prefix = action.split(".")[0];
  return area[prefix] ? `${area[prefix]}: ${action.slice(prefix.length + 1).replace(/[._]/g, " ")}` : action;
}

export const OPS_ENABLED = process.env.NEXT_PUBLIC_CAMPUS_OPERATIONS === "true";
