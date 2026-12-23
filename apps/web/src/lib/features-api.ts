import { CAMPUS_API_BASE_URL } from "./api/base-url";
import { ApiClient } from "./api/client";
import { takeFirst } from "./first-request";

export interface FeatureSnapshot {
  version: number;
  features: Record<string, boolean | string>;
  /** off | shadow | on per AI agent (host switch); absent on older servers. */
  agents?: Record<string, string>;
}

export interface FeatureAudience { roles?: string[]; subjects?: string[]; percent?: number }

export interface FeatureItem {
  key: string;
  title: string;
  area: string;
  kind: string;
  locked: boolean;
  startup_wired: boolean;
  variants: string[];
  depends_on: string[];
  dependents: string[];
  configured: { value: boolean | string; source: string; expires_at?: string | null; reason?: string; by?: string; at?: string };
  /** A change in force for some people only; `configured` is what everybody else gets. */
  limited?: { value: boolean | string; audience: FeatureAudience; expires_at?: string | null; reason?: string } | null;
  effective_for_all: boolean;
  off_reasons: string[];
  entry_points: { api: string[]; pages: string[]; jobs: string[]; tools: string[] };
  cost: string;
  limitation?: string | null;
}

export interface FeatureAdminList {
  version: number;
  profile: string;
  store_error: boolean;
  items: FeatureItem[];
}

export interface FeaturePreview {
  preview_id: string;
  confirmation_token: string;
  expires_at: string;
  change: { key: string; from: boolean | string; to: boolean | string | null; becomes?: boolean | string; remove: boolean };
  impact: { also_off: string[]; api_prefixes: string[]; pages: string[]; jobs: string[]; restart_required: boolean; data_kept: boolean; limitation?: string | null };
}

export interface FeatureAuditRow {
  id: number;
  at: string;
  by: string;
  by_name?: string | null;
  key: string;
  before: unknown;
  after: { value?: boolean | string; removed?: boolean; expires_at?: string | null; audience?: FeatureAudience };
  reason: string;
}

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

export const featuresApi = {
  snapshot: async (): Promise<FeatureSnapshot> => {
    const first = await takeFirst("features")?.catch(() => null);
    return first?.ok ? first.json() : client().get<FeatureSnapshot>("/v1/features");
  },
  adminList: () => client().get<FeatureAdminList>("/v1/admin/features"),
  audit: (cursor?: number | null) => client().get<{ items: FeatureAuditRow[]; next_cursor: number | null }>(
    "/v1/admin/features/audit" + (cursor ? `?cursor=${cursor}` : "")),
  preview: (key: string, body: { value?: boolean | string; reason: string; expected_version: number; expires_at?: string | null; remove?: boolean; audience?: object }) =>
    client().post<FeaturePreview>(`/v1/admin/features/${encodeURIComponent(key)}/preview`, body),
  confirm: (previewId: string, token: string, idempotencyKey: string) =>
    client().post<{ receipt_id: string; key: string; version: number }>(
      "/v1/admin/features/confirm", { preview_id: previewId, confirmation_token: token }, { "Idempotency-Key": idempotencyKey }),
};
