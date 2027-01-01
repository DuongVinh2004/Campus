"use client";

import React, { useState } from "react";
import { AlertCircle, FileText } from "lucide-react";
import { SearchField } from "@/components/shared/fields";
import { LIBRARY_GROUPS, jobText, isWorking, hasFailed, searchKey, versionStatus, versionText, type LibraryGroup, type PlatformState } from "./platform-model";

const PAGE = 30;

/** Every document of the store with where it stands, by group and by name. */
export function VersionList({ state, selected, busy, onChoose, onAdd }: {
  state: PlatformState; selected: string; busy: boolean; onChoose: (id: string) => void; onAdd: () => void;
}) {
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState<LibraryGroup>("all");
  const [limit, setLimit] = useState(PAGE);
  const rows = state.versions.map(version => {
    const job = state.jobs.find(j => j.version_id === version.version_id);
    const source = state.sources.find(s => s.id === version.source_id);
    return { version, job, source, status: versionStatus(version, job) };
  });
  const count = (key: LibraryGroup) => { const { has } = LIBRARY_GROUPS.find(g => g.key === key)!; return rows.filter(r => has(r.version, r.job)).length; };
  const { has } = LIBRARY_GROUPS.find(g => g.key === group)!;
  const wanted = searchKey(query.trim());
  const found = rows.filter(r => has(r.version, r.job) && (!wanted || versionText(r.version, r.source, r.status.text).includes(wanted)));

  if (rows.length === 0) return (
    <section className="campus-panel" aria-label="Danh sách tài liệu">
      <div className="campus-empty-state"><FileText aria-hidden="true" /><h2>Kho chưa có tài liệu</h2><p>Tài liệu bạn gửi ở phần Tiếp nhận sẽ hiện ở đây để đối chiếu và duyệt.</p>
        <button type="button" className="fluent-btn-primary" onClick={onAdd}>Tiếp nhận tài liệu</button></div>
    </section>
  );
  return <>
    <div className="kb-find">
      <SearchField label="Tìm tài liệu" value={query} placeholder="Tên, tệp hoặc trạng thái" onChange={value => { setQuery(value); setLimit(PAGE); }} />
      <div className="campus-quick" role="group" aria-label="Lọc theo trạng thái">
        {LIBRARY_GROUPS.filter(g => g.key === "all" || g.key === group || count(g.key) > 0).map(g => (
          <button key={g.key} type="button" aria-pressed={group === g.key} onClick={() => { setGroup(g.key); setLimit(PAGE); }}>{g.label} <small>{count(g.key)}</small></button>
        ))}
      </div>
    </div>
    <section className="campus-panel kb-list" aria-label="Danh sách tài liệu">
      {found.length === 0 && <p role="status" className="campus-note">Không có tài liệu nào khớp. <button type="button" className="campus-text-button" onClick={() => { setQuery(""); setGroup("all"); }}>Bỏ lọc</button></p>}
      <ul>{found.slice(0, limit).map(({ version: v, job, source, status }) => (
        <li key={v.version_id}>
          <button type="button" disabled={busy} aria-pressed={selected === v.version_id} onClick={() => onChoose(v.version_id)}>
            <strong>{source?.title || v.filename}</strong>
            <span>{v.filename}</span>
            <em className="campus-pill" data-tone={status.tone}>{status.text}</em>
            {job && (isWorking(job) || hasFailed(job)) && jobText(job, true) && <small>{jobText(job, true)}</small>}
            {!v.effective_from && !v.is_historical && !v.revoked_at && <small className="campus-warn"><AlertCircle size={16} aria-hidden="true" />Chưa có ngày hiệu lực nên chưa phát hành được</small>}
          </button>
        </li>
      ))}</ul>
      {found.length > limit && <button type="button" className="fluent-btn-secondary" onClick={() => setLimit(n => n + PAGE)}>Xem thêm {Math.min(PAGE, found.length - limit)} tài liệu</button>}
    </section>
  </>;
}
