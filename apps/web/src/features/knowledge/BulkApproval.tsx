"use client";

import React, { useState } from "react";
import { useConfirm } from "@/components/shared/ConfirmProvider";

export type Waiting = { version_id: string; title: string; canonical_uri: string; can_approve: boolean; note?: string; facts?: string };

const SHOWN = 8; // titles in the question; more would push its buttons off a phone screen

/** A crawl brings many short notices at once. A person still picks each one here; only the clicks in between are saved.
 *  A document with something to look at (text a machine read from a scan, possible personal data) is approved on its own. */
export function BulkApproval({ items, busy, approve, onDone }: { items: Waiting[]; busy: boolean; approve: (versionId: string) => Promise<unknown>; onDone: () => Promise<void> }) {
  const [chosen, setChosen] = useState<string[]>([]);
  const [progress, setProgress] = useState("");
  const [failed, setFailed] = useState<string[]>([]);
  const confirm = useConfirm();
  const waiting = items.filter(item => item.can_approve);
  const ready = waiting.filter(item => !item.note);
  if (waiting.length < 2 && !failed.length && !progress) return null;
  const picked = ready.filter(item => chosen.includes(item.version_id));

  async function run() {
    const ok = await confirm({ title: `Duyệt và phát hành ${picked.length} tài liệu?`, description: "Duyệt xong, hệ thống tự phát hành và chatbot dùng các tài liệu này.",
      details: [...picked.slice(0, SHOWN).map((item, index) => ({ label: `${index + 1}`, value: item.title })), ...(picked.length > SHOWN ? [{ label: "…", value: `và ${picked.length - SHOWN} tài liệu khác` }] : [])], confirmLabel: `Duyệt ${picked.length} tài liệu`, destructive: false });
    if (!ok) return;
    const problems: string[] = [];
    for (const [index, item] of picked.entries()) {
      setProgress(`Đang duyệt ${index + 1}/${picked.length}…`);
      try { await approve(item.version_id); } catch (failure) { problems.push(`${item.title}: ${(failure as Error).message}`); }
    }
    await onDone();
    setProgress(""); setFailed(problems); setChosen([]);
  }

  return <details className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] px-4 py-2">
    <summary className="min-h-[44px] cursor-pointer content-center text-sm font-medium">Duyệt nhiều tài liệu cùng lúc ({waiting.length} đang chờ)</summary>
    <fieldset disabled={busy || !!progress} className="space-y-2 pb-2">
      <legend className="sr-only">Chọn tài liệu để duyệt</legend>
      <p className="text-xs text-[var(--text-secondary)]">Chỉ chọn tài liệu bạn đã đọc. Tài liệu cần đối chiếu chữ hoặc có phần giống dữ liệu cá nhân thì duyệt riêng ở danh sách bên dưới.</p>
      <ul className="max-h-80 space-y-1 overflow-auto">{waiting.map(item => <li key={item.version_id}>
        <label className="flex min-h-[44px] items-start gap-2 py-1 text-sm"><input type="checkbox" className="mt-1" disabled={!!item.note} checked={!item.note && chosen.includes(item.version_id)}
          onChange={event => setChosen(old => event.target.checked ? [...old, item.version_id] : old.filter(id => id !== item.version_id))} />
          <span className="min-w-0"><span className="block">{item.title}</span><span className="block break-all text-xs text-[var(--text-secondary)]">{item.note || item.canonical_uri}</span>{!item.note && item.facts && <span className="block text-xs text-[var(--color-warning)]">Lưu ý: {item.facts}</span>}</span></label></li>)}</ul>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="fluent-btn-primary" disabled={!picked.length} onClick={() => void run()}>{progress || `Duyệt ${picked.length} tài liệu đã chọn`}</button>
        <button type="button" className="fluent-btn-secondary" disabled={!ready.length} onClick={() => setChosen(picked.length === ready.length ? [] : ready.map(item => item.version_id))}>{picked.length === ready.length && ready.length ? "Bỏ chọn hết" : "Chọn hết"}</button>
      </div>
    </fieldset>
    {!!failed.length && <div role="alert" className="pb-2 text-xs text-[var(--color-danger)]"><p>Chưa duyệt được:</p><ul>{failed.map(text => <li key={text}>{text}</li>)}</ul></div>}
  </details>;
}
