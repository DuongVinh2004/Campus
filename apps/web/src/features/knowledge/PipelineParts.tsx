"use client";

import React, { useState } from "react";
import { AlertTriangle, Download } from "lucide-react";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";

// Parts of the "Thêm tài liệu" and "Nguồn tự động" pages that tell what the background worker does and what it read from a file.

export type WorkerState = { running: boolean | null; state: string; label: string; seen_at: string | null };

/** Says why nothing moves: the worker is a process of its own, and a page that only shows "Đang xử lý" hides that it is off. */
export function WorkerNotice({ worker }: { worker?: WorkerState }) {
  if (!worker?.label) return null;
  return <p role="status" className="campus-alert text-sm" data-tone="warning"><AlertTriangle size={14} className="inline" aria-hidden="true" /> {worker.label}
    {!worker.running && worker.seen_at && <> Lần cuối hoạt động: {new Date(worker.seen_at).toLocaleString("vi-VN")}.</>}</p>;
}

type Page = { page: number | null; text: string; read_by?: string; ocr_confidence?: number | null; unclear?: boolean };

async function open(path: string) {
  const response = await fetch(`/v1/knowledge/platform/${path}`, { credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body.detail === "string" ? body.detail : `Không mở được (${response.status}).`);
  }
  return response;
}

/** The two things a reviewer compares: the file as it was sent, and the words the chatbot will quote from it. */
export function DocumentReading({ versionId, filename }: { versionId: string; filename: string }) {
  const [pages, setPages] = useState<Page[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(work: () => Promise<void>) {
    setBusy(true); setError("");
    try { await work(); } catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  }
  const show = () => run(async () => { setPages((await (await open(`versions/${versionId}/rendition?part=text`)).json()).pages ?? []); });
  const download = () => run(async () => {
    const url = URL.createObjectURL(await (await open(`versions/${versionId}/original`)).blob());
    const link = document.createElement("a"); link.href = url; link.download = filename; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 60000);
  });

  return <div className="space-y-2">
    <div className="flex flex-wrap gap-2">
      <button type="button" className="fluent-btn-secondary" disabled={busy} aria-expanded={pages !== null} onClick={() => pages ? setPages(null) : void show()}>{pages ? "Đóng bản đọc được" : "Xem chữ hệ thống đọc được"}</button>
      <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void download()}><Download size={14} aria-hidden="true" /> Tải tệp gốc</button>
    </div>
    {error && <p role="alert" className="text-xs text-[var(--color-danger)]">{error}</p>}
    {pages && <div tabIndex={0} role="region" aria-label={`Chữ đọc được từ ${filename}`} className="max-h-96 overflow-auto rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 text-sm">
      {!pages.some(page => page.text.trim()) ? <p>Không có chữ nào.</p> : pages.map((page, index) => <section key={index} className="mb-4">
        {page.page !== null && <h3 className="mb-1 text-xs font-semibold text-[var(--text-secondary)]">Trang {page.page}{page.read_by ? ` · chữ do máy nhận dạng${page.ocr_confidence ? `, độ tin cậy ${Math.round(page.ocr_confidence * 100)}%` : ""}` : ""}</h3>}
        <p className="whitespace-pre-wrap break-words">{page.text.trim() || (page.unclear ? "(trang quá mờ, hệ thống không lấy chữ)" : "(trang không có chữ)")}</p>
      </section>)}
    </div>}
  </div>;
}

type Difference = { against: { filename: string; serving: boolean; created_at: string } | null; changes: Array<{ removed: string[]; added: string[] }>; cut: number };

/** What a new version says differently, so that nobody has to read both files side by side. */
export function DocumentChanges({ versionId, title }: { versionId: string; title: string }) {
  const [difference, setDifference] = useState<Difference | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function show() {
    setBusy(true); setError("");
    try { setDifference(await (await open(`documents/${versionId}/changes`)).json()); }
    catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  }

  return <div className="space-y-2">
    <button type="button" className="fluent-btn-secondary" disabled={busy} aria-expanded={difference !== null} onClick={() => difference ? setDifference(null) : void show()}>
      {difference ? "Đóng phần so sánh" : "Xem thay đổi so với bản trước"}</button>
    {error && <p role="alert" className="text-xs text-[var(--color-danger)]">{error}</p>}
    {difference && <div tabIndex={0} role="region" aria-label={`Thay đổi của ${title}`} className="max-h-96 space-y-3 overflow-auto rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 text-sm">
      {!difference.against ? <p>Chưa có bản trước để so sánh.</p> : <>
        <p className="text-xs text-[var(--text-secondary)]">So với {difference.against.serving ? "bản chatbot đang dùng" : "bản trước"}: {difference.against.filename}, thêm ngày {new Date(difference.against.created_at).toLocaleDateString("vi-VN")}.</p>
        {!difference.changes.length && <p>Phần chữ giống hệt bản trước.</p>}
        <ul className="space-y-3">{difference.changes.map((change, index) => <li key={index} className="space-y-1 break-words">
          {!!change.removed.length && <p className="whitespace-pre-wrap"><span className="font-semibold text-[var(--color-danger)]">Bỏ: </span><del>{change.removed.join("\n")}</del></p>}
          {!!change.added.length && <p className="whitespace-pre-wrap"><span className="font-semibold text-[var(--color-success)]">Thêm: </span><ins className="no-underline">{change.added.join("\n")}</ins></p>}
        </li>)}</ul>
        {difference.cut > 0 && <p className="text-xs text-[var(--text-secondary)]">Còn {difference.cut} chỗ khác chưa hiện: hãy đối chiếu cả tệp.</p>}
      </>}
    </div>}
  </div>;
}
