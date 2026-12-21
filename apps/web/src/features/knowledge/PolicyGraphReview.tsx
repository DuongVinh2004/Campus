"use client";

import React, { useState } from "react";
import { DetailList } from "@/components/shared/DetailList";

export interface GraphSource {
  source_id: string; document_version_id: string; chunk_id: string;
  content_sha256: string; locator: Record<string, unknown>; quote: string;
}
export interface GraphNode {
  id: string; kind: string; label: string; aliases: string[]; source: GraphSource;
  operator: "ALL" | "ANY" | null; members: string[];
  qualifiers: string[]; predicate?: { comparator: string; value: string; unit: string } | null;
}
export interface GraphEdge {
  id: string; from_id: string; to_id: string; relation: string;
  source: GraphSource; scope: { audiences: string[]; faculties: string[]; programs: string[] };
  interval: { status: string; start: string | null; end: string | null };
}
export interface GraphView {
  proposal: { id: string; origin: string; nodes: GraphNode[]; edges: GraphEdge[];
    index_fingerprint: string; source_fingerprint: string };
  reviews: { target: string; verdict: string; note: string; reviewer: string; revision: number }[];
  issues: { target: string; code: string }[]; revision: number;
  publication: Record<string, unknown> | null; raw_proposal: string;
}

export function PolicyGraphReview({ view, onReview, onPreview, onPublish, onExtract }: {
  view: GraphView;
  onReview: (target: string, verdict: string, note: string, revision: number) => Promise<void>;
  onPreview: (revision: number) => Promise<{ confirmation: string; preview: Record<string, unknown> }>;
  onPublish: (revision: number, confirmation: string) => Promise<void>;
  onExtract?: (target: string) => Promise<void>;
}) {
  const [selected, setSelected] = useState(view.proposal.edges[0]?.id || "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<{ confirmation: string; preview: Record<string, unknown> } | null>(null);
  const records = [...view.proposal.nodes, ...view.proposal.edges];
  const record = records.find(r => r.id === selected);
  const edge = view.proposal.edges.find(e => e.id === selected);
  const labels = new Map(view.proposal.nodes.map(n => [n.id, n.label]));
  const latest = new Map(view.reviews.map(r => [r.target, r]));
  const complete = records.every(r => latest.get(r.id)?.verdict === "approved") && view.issues.length === 0;

  async function action(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch { setError("Thao tác chưa hoàn tất. Kiểm tra quyền, nguồn và phiên bản review rồi tải lại."); }
    finally { setBusy(false); }
  }

  return <section aria-label="Review đồ thị quy định" className="space-y-6">
    <header className="space-y-2">
      <h2 className="text-xl font-semibold text-[var(--text-primary)]">Đồ thị quy định</h2>
      <p className="text-sm text-[var(--text-secondary)]">Đối chiếu từng quan hệ với đoạn nguồn trước khi xuất bản. Quan hệ giúp tìm điều khoản; việc cấp hồ sơ vẫn cần kiểm tra và xác nhận riêng.</p>
      <p className="text-xs text-[var(--text-muted)]">{view.proposal.id} · {view.publication ? "Đã xuất bản — phiên bản bất biến" : "Ứng viên chưa xuất bản"} · Review {view.revision}</p>
    </header>
    {error && <p role="alert" className="campus-alert text-sm" data-tone="danger">{error}</p>}
    {onExtract && <button type="button" className="fluent-btn-secondary" disabled={busy || !record} onClick={() => action(async () => {
      setPreview(null); await onExtract(selected);
    })}>Trích xuất ứng viên từ đoạn nguồn đang chọn</button>}
    {view.issues.length > 0 && <div role="alert" className="campus-alert text-sm" data-tone="warning">Cần xử lý: {view.issues.map(i => `${i.target}: ${i.code}`).join(", ")}</div>}
    <div className="grid gap-6 md:grid-cols-[minmax(220px,1fr)_2fr]">
      <div className="space-y-3">
        <label htmlFor="policy-relation" className="block text-sm font-medium text-[var(--text-primary)]">Quan hệ hoặc thực thể</label>
        <select id="policy-relation" className="fluent-input w-full" value={selected} onChange={e => { setSelected(e.target.value); setNote(""); }}>
          <optgroup label="Quan hệ">{view.proposal.edges.map(e => <option key={e.id} value={e.id}>{labels.get(e.from_id)} → {e.relation} → {labels.get(e.to_id)}</option>)}</optgroup>
          <optgroup label="Thực thể">{view.proposal.nodes.map(n => <option key={n.id} value={n.id}>{n.kind}: {n.label}</option>)}</optgroup>
        </select>
        <p className="text-sm">Verdict: {latest.get(selected)?.verdict || "Chưa review"}</p>
        {latest.get(selected) && <p className="text-sm text-[var(--text-secondary)]">{latest.get(selected)?.reviewer}: {latest.get(selected)?.note}</p>}
        {edge && <dl className="space-y-2 text-sm"><dt className="font-medium text-[var(--text-primary)]">Đối tượng / phạm vi</dt><dd className="text-[var(--text-secondary)]">{[...edge.scope.audiences, ...edge.scope.faculties, ...edge.scope.programs].join(" · ")}</dd>
          <dt className="font-medium text-[var(--text-primary)]">Hiệu lực pháp lý</dt><dd className="text-[var(--text-secondary)]">{edge.interval.status === "unknown" ? "Chưa xác minh ngày hiệu lực" : `${edge.interval.start} → ${edge.interval.end || "Chưa xác định ngày kết thúc"}`}</dd></dl>}
        {view.proposal.nodes.filter(n => n.id === selected || n.id === edge?.to_id || n.id === edge?.from_id).map(n => <div key={n.id} className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-3">
          <strong>{n.label}</strong>
          {n.operator && <p className="text-sm text-[var(--text-secondary)]">{n.operator === "ALL" ? "ALL — cần đủ mọi điều kiện" : "ANY — một trong các điều kiện"}: {n.members.map(k => labels.get(k) || k).join("; ")}</p>}
          {n.predicate && <p className="text-sm">{n.predicate.comparator} {n.predicate.value} {n.predicate.unit}</p>}
          {n.qualifiers.map(q => <p key={q} className="text-sm text-[var(--text-secondary)]">{q}</p>)}
        </div>)}
      </div>
      <div className="space-y-3">
        <h3 className="font-semibold text-base">Đoạn nguồn nguyên văn</h3>
        {record && <><DetailList data={{ locator: record.source.locator }} className="text-sm" />
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-4 text-sm">{record.source.quote}</pre>
          <p className="break-all text-xs text-[var(--text-muted)]">Source {record.source.source_id} · Version {record.source.document_version_id}<br/>SHA-256 {record.source.content_sha256}</p></>}
        {!view.publication && <><label htmlFor="policy-review-note" className="block text-sm font-medium text-[var(--text-primary)]">Ghi nhận đối chiếu nguồn, điều kiện và hiệu lực</label>
          <textarea id="policy-review-note" className="fluent-input w-full" value={note} onChange={e => setNote(e.target.value)} />
          <div className="flex flex-wrap gap-2">{[["approved", "Duyệt quan hệ"], ["needs_source", "Thiếu nguồn"], ["conflicting", "Mâu thuẫn"], ["rejected", "Từ chối"]].map(([verdict, label]) =>
            <button type="button" key={verdict} className={verdict === "approved" ? "fluent-btn-primary" : "fluent-btn-secondary"} disabled={busy || !record || note.trim().length < 8 || verdict === "approved" && view.issues.length > 0}
              onClick={() => action(async () => { setPreview(null); await onReview(selected, verdict, note, view.revision); setNote(""); })}>{label}</button>)}</div></>}
      </div>
    </div>
    {!view.publication && <div className="space-y-3 campus-panel">
      <button type="button" className="fluent-btn-secondary" disabled={busy || !complete} onClick={() => action(async () => setPreview(await onPreview(view.revision)))}>Xem trước xuất bản</button>
      {preview && <><p className="text-sm">Xuất bản phiên bản {view.proposal.id} tại review {view.revision}. Các phiên bản trước được giữ lại.</p>
        <button type="button" className="fluent-btn-primary" disabled={busy || !complete} onClick={() => action(async () => { await onPublish(view.revision, preview.confirmation); setPreview(null); })}>Xác nhận xuất bản phiên bản này</button></>}
    </div>}
    <details className="campus-panel"><summary className="cursor-pointer font-medium text-sm">Snapshot và đề xuất nguyên bản</summary><p className="break-all text-xs text-[var(--text-muted)] mt-2">Index {view.proposal.index_fingerprint}<br/>Sources {view.proposal.source_fingerprint}</p><pre className="max-h-72 overflow-auto whitespace-pre-wrap text-xs mt-2">{view.raw_proposal}</pre></details>
  </section>;
}
