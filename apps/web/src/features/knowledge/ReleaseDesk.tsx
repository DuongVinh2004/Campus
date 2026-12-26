"use client";

import React, { useState } from "react";
import { ApiClient } from "@/lib/api/client";
import { CheckedForm, Field } from "@/components/shared/fields";
import { releaseName, type Operation, type PlatformState } from "./platform-model";

type Hit = { chunk_id: string; title: string; content_text: string; page_start: number | null; section_path: string; release_id: string };

/** Choosing a release, asking it a question to see what it finds, and publishing it or going back to it. */
export function ReleaseDesk({ state, releaseId, busy, run, onChoose, onPreview, change }: {
  state: PlatformState; releaseId: string; busy: boolean; run: (action: () => Promise<void>) => Promise<boolean>;
  onChoose: (id: string) => void; onPreview: (operation: Operation, id: string) => void; change?: React.ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [asked, setAsked] = useState("");
  const [missing, setMissing] = useState(false);
  const current = releaseId !== "" && releaseId === state.desired.release_id;
  // A release is built on the one in use; once another has taken its place, the server only lets people go back to it.
  const predecessor = state.releases.find(r => r.id === releaseId)?.predecessor_id;
  const passed = !current && predecessor !== undefined && predecessor !== state.desired.release_id;

  const ask = (operation: Operation) => { setMissing(!releaseId); if (releaseId) onPreview(operation, releaseId); };
  const search = () => {
    if (!releaseId) { setMissing(true); return; }
    void run(async () => {
      const result = await new ApiClient().post<{ items: Hit[] }>("/v1/knowledge/platform/search-preview", { query, release_id: releaseId });
      setHits(result.items); setAsked(query.trim());
    });
  };

  if (state.releases.length === 0) return (
    <section className="campus-panel" aria-label="Phát hành"><h2>Chưa có bản phát hành nào</h2>
      <p className="campus-note">Duyệt một tài liệu rồi chọn “Đưa vào bản phát hành mới”: bản đó hiện ở đây để bạn thử và phát hành.</p></section>
  );
  return (
    <section className="campus-panel" aria-label="Phát hành">
      <h2>Phát hành cho trợ lý</h2>
      <p className="campus-note">Mỗi bản phát hành là một bộ tài liệu. Trợ lý chỉ trả lời từ bộ đang được chọn.</p>
      <div className="campus-field kb-release">
        <label htmlFor="kb-release">Bản phát hành</label>
        <select id="kb-release" value={releaseId} aria-invalid={missing || undefined} aria-describedby={missing ? "kb-release-missing" : undefined}
          onChange={event => { onChoose(event.target.value); setMissing(false); setHits(null); }}>
          <option value="">Chọn một bản</option>
          {state.releases.map(r => <option key={r.id} value={r.id}>{r.id === state.desired.release_id ? "Đang chọn: " : ""}{releaseName(r)}</option>)}
        </select>
        {missing && <p id="kb-release-missing" role="alert" className="campus-field-error">Chọn một bản phát hành trước.</p>}
      </div>
      <CheckedForm label="Tìm thử trong bản phát hành" title="Thử trước khi phát hành" submit="Tìm thử" busy={busy} className="kb-try" onSubmit={search}>
        <Field label="Câu hỏi để thử" wide><input name="q" value={query} maxLength={2000} required data-min={3} placeholder="Ví dụ: Điều kiện xét học bổng" onChange={event => setQuery(event.target.value)} /></Field>
      </CheckedForm>
      {hits && <div className="kb-hits">
        <p role="status" className="campus-note">{hits.length ? `Tìm được ${hits.length} đoạn cho “${asked}”. Hãy đối chiếu nội dung và vị trí trích với tài liệu gốc.` : `Không tìm được đoạn nào cho “${asked}” trong bản này.`}</p>
        {hits.map(hit => <article key={hit.chunk_id}><h4>{hit.title}</h4>
          <p>{[hit.section_path, hit.page_start ? `Trang ${hit.page_start}` : ""].filter(Boolean).join(", ")}</p><blockquote>{hit.content_text}</blockquote></article>)}
      </div>}
      {change ?? (
        <div className="kb-publish">
          {current ? <p className="campus-note">Đây là bản đang được chọn cho trợ lý.</p> : passed ? (
            <>
              <p className="campus-note">Bản này không dựng trên bản đang dùng nên chỉ quay về được. Muốn thêm tài liệu mới, hãy đưa tài liệu vào một bản phát hành mới.</p>
              <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => ask("rollback")}>Quay về bản này</button></div>
            </>
          ) : <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => ask("activate")}>Phát hành bản này</button></div>}
        </div>
      )}
    </section>
  );
}
