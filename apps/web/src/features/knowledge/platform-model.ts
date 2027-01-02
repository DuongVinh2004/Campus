// What the knowledge store returns, and the words the pages use for it.
import { fullDate } from "@/lib/vn-date";
import { jobStageLabel, knowledgeErrorLabel, knowledgeErrorWords, knowledgeStateLabel } from "@/lib/knowledge-errors";

export type Version = { version_id: string; source_id: string; filename: string; created_by: string; revision: number;
  review_state: string; publication_state: string; original_sha256: string; rendition_sha256: string | null;
  revoked_at: string | null; index_version: string | null; effective_from: string | null; effective_until?: string | null;
  applicability_basis?: string | null; is_in_desired_release?: boolean; is_historical?: boolean; review_note?: string | null; created_at?: string };
export type Job = { id: string; version_id: string; state: string; stage: string; progress: number; attempts: number;
  error_code: string | null; cancel_requested: boolean };
export type Source = { id: string; title: string; canonical_uri: string; owner_unit?: string;
  disposition?: { category: string; note: string; related_source_id: string | null } };
export type Release = { id: string; document_count: number; membership_sha256: string; created_at?: string; predecessor_id?: string | null };
export type PlatformState = { mode: string; environment?: string; correction_history_available?: boolean; edition_decisions_available?: boolean;
  session_schedules_available?: boolean; sources: Source[]; versions: Version[]; jobs: Job[];
  desired: { release_id: string | null; generation: number; policy_generation: number }; is_serving: boolean;
  serving: Array<{ instance_id: string; release_id: string; generation: number; valid_until: string }>;
  runtime: Array<{ instance_id: string; error_code: string | null; live: boolean }>; releases: Release[] };
export type Operation = "activate" | "revoke" | "rollback";
export type ChangePreview = { preview_id: string; confirmation_token: string; expires_at: string;
  payload: { operation: string; target_id: string; generation: number; members: unknown[] } };

export type Tone = "success" | "warning" | "danger" | "info" | "neutral";
const WORKING = ["QUEUED", "RUNNING", "RETRY_WAIT"];
export const isWorking = (job?: Job): boolean => !!job && WORKING.includes(job.state);
export const hasFailed = (job?: Job): boolean => !!job && ["FAILED", "CANCELLED"].includes(job.state);

/** Where a document stands, as the one thing its reader needs to know; the raw states stay searchable. */
export function versionStatus(version: Version, job?: Job): { text: string; tone: Tone } {
  if (version.revoked_at) return { text: "Đã thu hồi", tone: "neutral" };
  if (job && isWorking(job)) return { text: `Đang xử lý ${job.progress}%`, tone: "info" };
  if (job && hasFailed(job)) return { text: job.state === "CANCELLED" ? "Đã hủy xử lý" : "Xử lý lỗi", tone: "danger" };
  if (version.is_in_desired_release) return { text: "Trong bản phát hành", tone: "success" };
  if (version.is_historical) return { text: "Bản cũ", tone: "neutral" };
  if (version.review_state === "APPROVED") return { text: version.publication_state === "PUBLISHED" ? "Đã phát hành" : "Đã duyệt, chưa phát hành", tone: "info" };
  if (version.review_state === "NEEDS_REVIEW") return { text: "Cần duyệt", tone: "warning" };
  return { text: knowledgeStateLabel(version.review_state), tone: version.review_state === "REJECTED" ? "danger" : "neutral" };
}

/** `words`: in a list the error without its code. */
export const jobText = (job: Job, words = false): string => [
  jobStageLabel(job.stage), job.error_code ? (words ? knowledgeErrorWords : knowledgeErrorLabel)(job.error_code) : "",
].filter(Boolean).join(". ");

/** The groups a person looks for in the list. Old versions are only in their own group. */
export const LIBRARY_GROUPS = [
  { key: "all", label: "Tất cả", has: (v: Version) => !v.is_historical },
  { key: "review", label: "Cần duyệt", has: (v: Version, j?: Job) => !v.is_historical && !v.revoked_at && v.review_state === "NEEDS_REVIEW" && !isWorking(j) && !hasFailed(j) },
  { key: "waiting", label: "Chưa phát hành", has: (v: Version) => !v.is_historical && !v.revoked_at && v.review_state === "APPROVED" && !v.is_in_desired_release },
  { key: "published", label: "Trong bản phát hành", has: (v: Version) => !!v.is_in_desired_release },
  { key: "working", label: "Đang xử lý", has: (v: Version, j?: Job) => isWorking(j) },
  { key: "failed", label: "Xử lý lỗi", has: (v: Version, j?: Job) => hasFailed(j) },
  { key: "old", label: "Bản cũ", has: (v: Version) => !!v.is_historical },
] as const;
export type LibraryGroup = (typeof LIBRARY_GROUPS)[number]["key"];

/** Search without accents: "quy che" finds "Quy chế". */
export const searchKey = (text: string): string => text.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d");

export const versionText = (version: Version, source: Source | undefined, status: string): string => searchKey([
  source?.title, version.filename, version.review_state, version.publication_state, knowledgeStateLabel(version.review_state),
  knowledgeStateLabel(version.publication_state), status,
].join(" "));

/** "Từ 01/08/2026 đến 31/07/2027", or what is not known yet. */
export function effectiveText(version: Pick<Version, "effective_from" | "effective_until">): string {
  if (!version.effective_from) return "Chưa xác minh ngày hiệu lực";
  return `Từ ${fullDate(version.effective_from)}${version.effective_until ? ` đến ${fullDate(version.effective_until)}` : ", chưa ghi ngày kết thúc"}`;
}

/** A release has no name of its own: its day, its size and the end of its code. */
export function releaseName(release: Release): string {
  return `${release.created_at ? `Bản ngày ${fullDate(release.created_at)}, ` : ""}${release.document_count} tài liệu (mã …${release.id.slice(-6)})`;
}
