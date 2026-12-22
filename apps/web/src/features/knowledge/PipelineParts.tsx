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

type Page = { page: number | null; text: string; read_by?: string; ocr_confidence?: number | null };

async function open(path: string) {
  const response = await fetch(`/v1/knowledge/platform/versions/${path}`, { credentials: "include", cache: "no-store" });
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
  const show = () => run(async () => { setPages((await (await open(`${versionId}/rendition`)).json()).pages ?? []); });
  const download = () => run(async () => {
    const url = URL.createObjectURL(await (await open(`${versionId}/original`)).blob());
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
        <p className="whitespace-pre-wrap break-words">{page.text.trim() || "(trang không có chữ)"}</p>
      </section>)}
    </div>}
  </div>;
}
