import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { ApiClient } from "./api/client";

export type GapAction = "NEEDS_SOURCE" | "SOURCE_OUTDATED" | "OUT_OF_SCOPE" | "RESOLVED";

export interface RatedSource {
  version_id: string; title: string | null; owner_unit: string | null; in_current_release: boolean;
  helpful: number; not_helpful: number; share_not_helpful: number;
}

export interface GapCluster {
  cluster_key: string; reason: string; version_ids: string[]; count: number; count_7d: number; previous_7d: number; is_new_trend: boolean; last_at: string;
  sources: { version_id: string; title: string | null; owner_unit: string | null }[];
  decision: { at: string; action: GapAction; note: string; release_ref: string; actor: string } | null;
}

export interface AnswerQualityReport {
  days: number; minimum_votes: number; ratings: number; sources: RatedSource[];
  gaps: { days: number; minimum_count: number; clusters: GapCluster[] };
}

export interface VerificationReport {
  days: number; statements: number; verbatim: number; semantic: number; rejected: Record<string, number>; rejected_total: number;
  rejected_share: number | null; verbatim_share: number | null; daily_rejected: { day: string; by_reason: Record<string, number> }[];
}

export interface GapDecision { at: string; action: GapAction; note: string; release_ref: string }

export interface StudentGapGroup { question: string; count: number; ids: number[]; last_at: string; decision?: GapDecision | null; open?: boolean }

export interface StudentGapReports {
  /** `recent`: of the last seven days, reports kept without their words included. */
  total: number; recent?: number; samples: { id: number; at: string; expires_at: string; question: string; decision?: GapDecision | null }[];
  groups?: StudentGapGroup[];
}

/** Closed: nothing more to do. NEEDS_SOURCE and SOURCE_OUTDATED are acknowledged but still open. */
export const CLOSED_ACTIONS: readonly GapAction[] = ["OUT_OF_SCOPE", "RESOLVED"];

/** Fired after any gap decision so the loop summary on the same page recounts. */
export const GAP_DECIDED_EVENT = "campus:gap-decided";

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

export const answerQualityApi = {
  report: (days = 30) => client().get<AnswerQualityReport>(`/v1/knowledge/answer-quality?days=${days}`),
  verification: (days = 30) => client().get<VerificationReport>(`/v1/knowledge/answer-quality/verification?days=${days}`),
  studentReports: () => client().get<StudentGapReports>("/v1/knowledge/gap-reports"),
  decideReports: (ids: number[], body: { action: GapAction; note: string; release_ref?: string }) =>
    client().post<{ decided: number; action: GapAction }>("/v1/knowledge/gap-reports/decision", { ids, ...body }),
  /** The release the chatbot is meant to serve now: what a manager names when a gap is resolved. */
  currentRelease: async () => (await client().get<{ desired?: { release_id?: string | null } }>("/v1/knowledge/platform/state")).desired?.release_id ?? null,
  decide: (clusterKey: string, body: { action: GapAction; note: string; release_ref?: string }) =>
    client().post<{ cluster_key: string; action: GapAction }>(`/v1/knowledge/answer-quality/gaps/${encodeURIComponent(clusterKey)}/decision`, body),
};
