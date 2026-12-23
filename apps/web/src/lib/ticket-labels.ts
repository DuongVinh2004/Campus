import type { TicketStatus } from "./campus-ops-api";

/** Vietnamese labels for ticket form fields. A key with no label is shown as it is, never hidden. */
export const FIELD_LABELS: Record<string, string> = {
  purpose: "Mục đích sử dụng",
  recipient: "Đơn vị nhận",
  course: "Học phần",
  course_code: "Mã học phần",
  course_name: "Học phần",
  reason: "Nội dung / lý do",
};

export function fieldLabel(key: string): string {
  return FIELD_LABELS[key] ?? key;
}

/** The colour of a case status, the same on every page: orange waits for the student, green is finished, red is refused. */
export const TICKET_TONE: Record<TicketStatus, "info" | "warning" | "success" | "danger" | undefined> = {
  SUBMITTED: "info", IN_REVIEW: "info", NEED_INFO: "warning", RESOLVED: "success", REJECTED: "danger", CANCELLED: undefined,
};
