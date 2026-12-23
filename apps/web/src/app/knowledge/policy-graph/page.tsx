"use client";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

import React, { useCallback, useEffect, useState } from "react";
import { Waypoints } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { Field } from "@/components/shared/fields";
import { AppShell } from "../../../components/AppShell";
import { ApiClient } from "../../../lib/api/client";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { PolicyGraphReview, type GraphView } from "../../../features/knowledge/PolicyGraphReview";

const baseUrl = CAMPUS_API_BASE_URL;

export default function PolicyGraphPage() {
  const [view, setView] = useState<GraphView | null>(null);
  const [error, setError] = useState("");
  const [off, setOff] = useState(false);
  const [loading, setLoading] = useState(true);
  const [ids, setIds] = useState<string[]>([]);
  const load = useCallback(async (id?: string) => {
    setError(""); setOff(false); setLoading(true);
    try {
      const client = new ApiClient({ baseUrl });
      const list = await client.get<{ items: { id: string }[] }>("/v1/policy-graph/versions");
      setIds(list.items.map(i => i.id));
      const chosen = id || list.items[0]?.id;
      setView(chosen ? await client.get<GraphView>(`/v1/policy-graph/versions/${encodeURIComponent(chosen)}`) : null);
    } catch (caught) {
      setView(null);
      const { status } = caught as { status?: number };
      if (status === 404) setOff(true);
      else setError(status === 401 || status === 403 ? "Bạn cần đăng nhập bằng tài khoản quản trị tri thức để xem đồ thị quy chế."
        : "Chưa tải được đồ thị quy chế. Hãy thử lại sau ít phút.");
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const path = view ? `/v1/policy-graph/versions/${encodeURIComponent(view.proposal.id)}` : "";
  return (
    <AppShell activeNav="knowledge" title="Đồ thị quy chế" userRole="admin">
      <KnowledgeArea current="policy-graph" title="Đồ thị quy chế" description="Thủ tục, điều kiện và điều khoản nối với nhau thế nào, mỗi mối nối kèm đoạn quy chế làm căn cứ.">
        {ids.length > 1 && (
          <div className="campus-panel"><Field label="Phiên bản đang xem"><select value={view?.proposal.id || ""} onChange={(e) => void load(e.target.value)}>
            {ids.map((id) => <option key={id}>{id}</option>)}</select></Field></div>
        )}
        {!view && (error || loading) && <div className="campus-panel"><AsyncState status={error ? "error" : "loading"} errorMessage={error} loadingMessage="Đang tải đồ thị quy chế…" onRetry={() => void load()} /></div>}
        {!view && !error && !loading && <div className="campus-panel"><div className="campus-empty-state"><Waypoints aria-hidden="true" />
          <h2>{off ? "Đồ thị quy chế chưa dùng được" : "Chưa có phiên bản nào để đối chiếu"}</h2><p>{off ? "Phần này chưa nối với dữ liệu đang chạy của hệ thống nên chưa có gì để đối chiếu." : "Khi có đề xuất mới từ quy chế đã phát hành, nó sẽ hiện ở đây."}</p></div></div>}
        {view && (
          <PolicyGraphReview
            key={view.proposal.id}
            view={view}
            onExtract={async (target) => {
              const result = await new ApiClient({ baseUrl }).post<{ candidate_id: string }>(
                `${path}:extract-candidate`,
                { target_ids: [target] }
              );
              await load(result.candidate_id);
            }}
            onReview={async (target, verdict, note, revision) => {
              await new ApiClient({ baseUrl }).post(`${path}/reviews`, {
                target,
                verdict,
                note,
                expected_revision: revision,
              });
              await load(view.proposal.id);
            }}
            onPreview={async (revision) =>
              new ApiClient({ baseUrl }).post(`${path}:publish-preview`, {
                expected_revision: revision,
              })
            }
            onPublish={async (revision, confirmation) => {
              await new ApiClient({ baseUrl }).post(`${path}:publish`, {
                expected_revision: revision,
                confirmation,
                confirmed: true,
              });
              await load(view.proposal.id);
            }}
          />
        )}
      </KnowledgeArea>
    </AppShell>
  );
}
