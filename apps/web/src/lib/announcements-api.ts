import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { ApiClient } from "./api/client";
import { takeAway, tookAway, underOneKey } from "./one-key";

export type AnnouncementPriority = "NORMAL" | "IMPORTANT" | "URGENT";

export interface AnnouncementSummary {
  id: string; code: string; title: string; category: string; priority: AnnouncementPriority; issuer_unit: string; status: string;
  revision: number; expires_at: string; requires_ack: boolean; ack_deadline: string | null; published_at: string | null; row_version: number;
  read?: boolean; acked?: boolean;
  /** Approval queue: a first send, or an edit of a notice already sent. */
  kind?: "PUBLISH" | "REVISION" | "SENT_FIRST";
  revision_pending?: boolean;
  /** The edit that waits for a second person, as its author wrote it. */
  pending_revision?: { title: string; body: string; links: AnnouncementLink[]; expires_at: string; ack_deadline: string | null; change_note: string } | null;
}
export type AnnouncementLink = { label: string; url?: string };
/** What an author sees of their own: the whole text, so a draft can be taken up again. `review_note` says why it came back. */
export interface AuthoredItem extends AnnouncementSummary {
  body: string; links: AnnouncementLink[]; source_ref?: { document_no?: string }; audience: Audience; section_labels?: Record<string, string>; publish_at: string | null; review_note: string;
  /** An urgent notice sent by somebody on duty before the second person read it, and what that person decided since. */
  sent_first?: "WAITING" | "CONFIRMED" | "REFUSED" | null;
}
/** One entry of the approval queue: the whole of what is waiting. `proposed` is the new text of an edit (kind REVISION). */
export interface ApprovalItem extends AnnouncementSummary {
  body: string; links: AnnouncementLink[]; publish_at?: string | null; audience: Audience; section_labels?: Record<string, string>; audience_total: number; injection_flagged?: boolean;
  proposed?: { title: string; body: string; links: AnnouncementLink[]; expires_at: string; ack_deadline: string | null; change_note: string; material: boolean; injection_flagged: boolean };
  /** Kind SENT_FIRST: who on duty sent it, why, and when. */
  sent_first?: { by: string; reason: string; at: string };
}
/** One turn of somebody who may send an urgent notice before the second person has read it. Days are inclusive. */
export interface DutyTurn { id: string; subject_id: string; name: string; starts_on: string; ends_on: string }
/** `until`: the last day the signed-in person is on duty, null when they are not. `people`: whom an administrator may name. */
export interface DutyView { until: string | null; can_manage: boolean; max_days: number; items: DutyTurn[]; people: { subject_id: string; name: string }[] }
export interface AnnouncementDetail extends AnnouncementSummary {
  body: string; links: { label: string; url?: string }[]; source_ref: { document_no?: string };
  viewer: "recipient" | "manager"; needs_ack?: boolean; revisions?: { revision: number; change_note: string; material: number; at: string }[];
}
export interface AudienceGroup { roles?: string[]; faculty_codes?: string[]; cohorts?: string[]; class_codes?: string[]; offering_ids?: string[]; subjects?: string[] }
/** A class section the signed-in lecturer teaches and may write to. */
export interface TaughtSection { id: string; label: string; term: string; students: number }
export interface Audience { groups: AudienceGroup[]; include_guests?: boolean }
export interface AudienceCount { total: number; by_role: { key: string; n: number }[]; by_faculty: { key: string; n: number }[]; by_cohort: { key: string; n: number }[]; warnings: string[]; /** Class or faculty codes nobody has. */ unknown_codes?: string[] }
export interface DraftInput {
  title: string; body: string; category: string; priority: AnnouncementPriority; audience: Audience; expires_at: string;
  publish_at?: string | null; requires_ack?: boolean; ack_deadline?: string | null; links?: AnnouncementLink[]; source_ref?: { document_no?: string };
}
export interface PendingAck { subject_id: string; display_name: string; class_code: string | null }
export interface StatsGroup { key: string; delivered: number; read: number; acked: number }
export interface AnnouncementStats { delivered: number; read: number; acked: number; read_rate: number; by_faculty: StatsGroup[]; by_cohort: StatsGroup[]; timeline: { hour: string; reads: number }[] }
export interface WithdrawPreview { preview_id: string; confirmation_token: string; expires_at: string; summary: { delivered: number; knowledge_revoked: boolean } }
export interface PublishPreview { preview_id: string; confirmation_token: string; summary: { total: number; needs_approval: boolean; sent_first?: boolean; knowledge_sync: boolean; publish_at: string | null }; warnings: string[] }

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

export const announcementsApi = {
  mine: (filter: "active" | "unread" | "all" = "active") => client().get<{ items: AnnouncementSummary[]; next_offset: number | null }>(`/v1/announcements/mine?filter=${filter}`),
  publicList: () => client().get<{ items: AnnouncementSummary[] }>("/v1/announcements/public"),
  get: (id: string) => client().get<AnnouncementDetail>(`/v1/announcements/${encodeURIComponent(id)}`),
  ack: (id: string) => client().post<{ acked: boolean }>(`/v1/announcements/${encodeURIComponent(id)}/ack`),
  sections: () => client().get<{ items: TaughtSection[] }>("/v1/announcements/sections"),
  authored: () => client().get<{ items: AuthoredItem[] }>("/v1/announcements/authored"),
  createDraft: (input: DraftInput) => underOneKey(["announcement", input], key =>
    client().post<{ id: string; row_version: number }>("/v1/announcements/drafts", input, { "Idempotency-Key": key })),
  updateDraft: (id: string, input: DraftInput, rowVersion: number) =>
    client().put<{ id: string; row_version: number }>(`/v1/announcements/${encodeURIComponent(id)}/draft`, { ...input, row_version: rowVersion }),
  deleteDraft: (id: string) => takeAway("announcement", id, () => client().delete<{ id: string }>(`/v1/announcements/${encodeURIComponent(id)}/draft`)),
  unschedule: (id: string) => client().post<{ id: string; status: string }>(`/v1/announcements/${encodeURIComponent(id)}:unschedule`),
  audienceCount: (audience: Audience) => client().post<AudienceCount>("/v1/announcements:audience-preview", { audience }),
  /** `first`: why an urgent notice goes out before the second person has read it; only somebody on duty may. */
  publishPreview: (id: string, first?: string) => client().post<PublishPreview>(`/v1/announcements/${encodeURIComponent(id)}:publish-preview`, first ? { first: true, reason: first } : undefined),
  duty: () => client().get<DutyView>("/v1/announcements/duty"),
  dutyAdd: (subjectId: string, startsOn: string, endsOn: string) => client().post<{ id: string }>("/v1/announcements/duty", { subject_id: subjectId, starts_on: startsOn, ends_on: endsOn }),
  dutyRemove: (id: string) => takeAway("announcement-duty", id, () => client().delete<{ id: string }>(`/v1/announcements/duty/${encodeURIComponent(id)}`)),
  publishConfirm: (previewId: string, token: string, key: string) =>
    client().post<{ id: string; status: string }>("/v1/announcements:publish-confirm", { preview_id: previewId, confirmation_token: token }, { "Idempotency-Key": key }),
  /** Names of people: the server lets only the author and administrators read it, and logs each reading. At most 500 of `total`. */
  pendingAcks: (id: string) => client().get<{ items: PendingAck[]; total: number }>(`/v1/announcements/${encodeURIComponent(id)}/pending-acks`),
  stats: (id: string) => client().get<AnnouncementStats>(`/v1/announcements/${encodeURIComponent(id)}/stats`),
  approvals: () => client().get<{ items: ApprovalItem[] }>("/v1/announcements/approvals"),
  approve: (id: string, note: string, rowVersion: number) => client().post(`/v1/announcements/${encodeURIComponent(id)}:approve`, { note, row_version: rowVersion }),
  reject: (id: string, note: string, rowVersion: number) => client().post(`/v1/announcements/${encodeURIComponent(id)}:reject`, { note, row_version: rowVersion }),
  revisionPreview: (id: string, changes: { title?: string; body?: string; change_note: string; material: boolean }) =>
    client().post<{ preview_id: string; confirmation_token: string; expires_at: string; summary: { material: boolean; revision: number; needs_approval?: boolean }; warnings?: string[] }>(
      `/v1/announcements/${encodeURIComponent(id)}:revision-preview`, changes),
  revisionConfirm: (previewId: string, token: string, key: string) =>
    client().post<{ id: string; revision: number; pending_approval?: boolean }>("/v1/announcements:revision-confirm", { preview_id: previewId, confirmation_token: token }, { "Idempotency-Key": key }),
  withdrawPreview: (id: string, reason: string) => client().post<WithdrawPreview>(`/v1/announcements/${encodeURIComponent(id)}:withdraw-preview`, { reason }),
  withdrawConfirm: (previewId: string, token: string, key: string) =>
    client().post<{ id: string; status: string }>("/v1/announcements:withdraw-confirm", { preview_id: previewId, confirmation_token: token }, { "Idempotency-Key": key })
      .then(answer => { tookAway("announcement", answer.id); return answer; }),
};
