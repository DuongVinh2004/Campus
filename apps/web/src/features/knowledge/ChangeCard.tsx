"use client";

import React, { useEffect, useRef } from "react";
import { clock, fullDate } from "@/lib/vn-date";
import { releaseName, type ChangePreview, type PlatformState } from "./platform-model";

const WORDS: Record<string, { title: string; button: string; target: string }> = {
  activate: { title: "Phát hành bản này?", button: "Phát hành", target: "Bản phát hành" },
  rollback: { title: "Quay về bản phát hành này?", button: "Quay về bản này", target: "Bản phát hành" },
  revoke: { title: "Thu hồi tài liệu này?", button: "Thu hồi", target: "Tài liệu" },
};

/**
 * What a change to the published documents will do, before anything happens. It stays in the page rather than in a floating
 * card: the request can come back after the person has moved to another page, and it must not appear over that one.
 */
export function ChangeCard({ preview, state, busy, onConfirm, onClose }: {
  preview: ChangePreview; state: PlatformState; busy: boolean; onConfirm: () => void; onClose: () => void;
}) {
  const card = useRef<HTMLElement>(null);
  useEffect(() => { card.current?.focus({ preventScroll: true }); card.current?.scrollIntoView?.({ block: "nearest" }); }, [preview.preview_id]);
  const { operation, target_id: target, members } = preview.payload;
  const words = WORDS[operation] ?? { title: "Xác nhận thay đổi này?", button: "Xác nhận", target: "Áp dụng cho" };
  const titleOf = (version: string) => {
    const found = state.versions.find(v => v.version_id === version);
    return state.sources.find(s => s.id === found?.source_id)?.title ?? found?.filename;
  };
  const release = state.releases.find(r => r.id === target);
  const revoke = operation === "revoke"; // its members are the one document taken away, not what is left
  const names = members.map(member => titleOf(String((member as { version_id?: string } | null)?.version_id ?? "")));
  const known = names.filter((name): name is string => !!name);
  return (
    <section ref={card} tabIndex={-1} className="kb-change" data-tone={revoke ? "danger" : undefined} aria-label={words.title}>
      <h3>{words.title}</h3>
      <dl className="campus-facts">
        <div><dt>{words.target}</dt><dd>{release ? releaseName(release) : titleOf(target) ?? target}</dd></div>
        <div><dt>Sau thay đổi</dt><dd>{revoke ? "Trợ lý không trả lời từ tài liệu này nữa" : `Trợ lý dùng ${members.length} tài liệu`}</dd></div>
        <div><dt>Cần trả lời trước</dt><dd>{clock(preview.expires_at)}, {fullDate(preview.expires_at)}</dd></div>
      </dl>
      {!revoke && known.length > 0 && <details className="campus-more"><summary>Xem tên các tài liệu</summary>
        <ul className="kb-names">{known.map((name, i) => <li key={i}>{name}</li>)}</ul></details>}
      <p className="campus-note">{revoke ? "Tài liệu đã thu hồi không dùng lại được; muốn dùng lại, hãy gửi và duyệt một bản mới." : "Trợ lý chỉ chuyển sang bộ tài liệu này sau khi hệ thống xác nhận đã nạp xong."}</p>
      <div className="campus-form-foot">
        <button type="button" disabled={busy} className={revoke ? "btn-danger" : "fluent-btn-primary"} onClick={onConfirm}>{words.button}</button>
        <button type="button" disabled={busy} className="fluent-btn-secondary" onClick={onClose}>Quay lại</button>
      </div>
    </section>
  );
}
