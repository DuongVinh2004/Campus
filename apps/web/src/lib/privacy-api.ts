import { ApiClient } from "./api/client";
import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { assistantClientId } from "./assistant-state-service";
import { takeAway } from "./one-key";

export type PrivacyRequestType = "EXPORT" | "CORRECTION" | "DELETION";
export type PrivacyRequestStatus = "RECEIVED" | "UNDER_REVIEW" | "COMPLETED" | "REJECTED" | "CANCELLED";
export interface MyPrivacyRequest {
  request_id: string; request_type: PrivacyRequestType; status: PrivacyRequestStatus; received_at: string; updated_at: string;
  next_action: string | null; correction_summary: string | null; requester_note: string | null; answer: string | null;
}
export interface PrivacyDeskRow {
  id: string; request_type: PrivacyRequestType; status: PrivacyRequestStatus; correction_summary: string | null; requester_note: string | null;
  answer: string | null; received_at: string; updated_at: string; closed_at: string | null; row_version: number;
  requester_name: string; requester_code: string; requester_roles: string[]; handler_name: string | null;
  mine: boolean; own_request: boolean; can_handle: boolean;
}
export type PrivacyDeskAction = "TAKE" | "COMPLETE" | "REJECT";

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

export const privacyApi = {
  /** One id for one request: sending it again after a lost answer does not file it twice. */
  newId: assistantClientId,
  mine: () => client().get<{ items: MyPrivacyRequest[] }>("/v1/privacy/requests"),
  file: (id: string, type: "CORRECTION" | "DELETION", text: string) =>
    client().post<{ request_id: string }>("/v1/privacy/requests", {
      request_type: type, client_id: id, ...(type === "CORRECTION" ? { correction_summary: text } : text ? { requester_note: text } : {}) }),
  cancel: (id: string) => takeAway("privacy-request", id, () => client().post<{ id: string; status: string }>(`/v1/privacy/requests/${encodeURIComponent(id)}:cancel`, {}),
    async refused => { if ((await privacyApi.mine()).items.find(one => one.request_id === id)?.status !== "CANCELLED") throw refused; return { id, status: "CANCELLED" }; }),
  exportHref: `${CAMPUS_API_BASE_URL}/v1/privacy/export`,
  desk: (status: "OPEN" | "CLOSED") => client().get<{ items: PrivacyDeskRow[]; total: number }>(`/v1/privacy/desk?status=${status}`),
  handle: (row: PrivacyDeskRow, action: PrivacyDeskAction, answer?: string) =>
    client().post<{ id: string; status: string }>(`/v1/privacy/desk/${encodeURIComponent(row.id)}`, { action, row_version: row.row_version, ...(answer ? { answer } : {}) }),
};
