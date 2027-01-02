"use client";

import React, { useState } from "react";
import { Download, TriangleAlert } from "lucide-react";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import { useT } from "@/lib/i18n";
import { whenIn } from "@/lib/vn-date";

// Parts of the "Thêm tài liệu" and "Nguồn tự động" pages that tell what the background worker does and what it read from a file.

export type WorkerState = { running: boolean | null; state: string; label: string; seen_at: string | null };

/** Says why nothing moves: the worker is a process of its own, and a page that only shows "Đang xử lý" hides that it is off. */
export function WorkerNotice({ worker }: { worker?: WorkerState }) {
  const t = useT();
  if (!worker?.label) return null;
  return <div role="status" className="campus-alert" data-tone="warning"><TriangleAlert size={18} aria-hidden="true" /><p>{worker.label}
    {!worker.running && worker.seen_at && <> Lần cuối hoạt động: {whenIn(worker.seen_at, t)}.</>}</p></div>;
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

/** The two things a reviewer compares: the file as it was sent, and the words the assistant will quote from it. */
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

  return <>
    <button type="button" className="campus-text-button" disabled={busy} aria-expanded={pages !== null} onClick={() => pages ? setPages(null) : void show()}>{pages ? "Đóng bản đọc được" : "Xem chữ hệ thống đọc được"}</button>
    <button type="button" className="campus-text-button" disabled={busy} onClick={() => void download()}><Download size={16} aria-hidden="true" />Tải tệp gốc</button>
    {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
    {pages && <div className="kb-reading"><div tabIndex={0} role="region" aria-label={`Chữ đọc được từ ${filename}`}>
      {!pages.some(page => page.text.trim()) ? <p>Không có chữ nào.</p> : pages.map((page, index) => <section key={index}>
        {page.page !== null && <h4>Trang {page.page}{page.read_by ? ` · chữ do máy nhận dạng${page.ocr_confidence ? `, độ tin cậy ${Math.round(page.ocr_confidence * 100)}%` : ""}` : ""}</h4>}
        <p>{page.text.trim() || (page.unclear ? "(trang quá mờ, hệ thống không lấy chữ)" : "(trang không có chữ)")}</p>
      </section>)}
    </div></div>}
  </>;
}

type Difference = { against: { filename: string; serving: boolean; created_at: string } | null; changes: Array<{ removed: string[]; added: string[] }>; cut: number };

/** What a new version says differently, so that nobody has to read both files side by side. */
export function DocumentChanges({ versionId, title }: { versionId: string; title: string }) {
  const t = useT();
  const [difference, setDifference] = useState<Difference | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function show() {
    setBusy(true); setError("");
    try { setDifference(await (await open(`documents/${versionId}/changes`)).json()); }
    catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  }

  return <>
    <button type="button" className="campus-text-button" disabled={busy} aria-expanded={difference !== null} onClick={() => difference ? setDifference(null) : void show()}>
      {difference ? "Đóng phần so sánh" : "Xem thay đổi so với bản trước"}</button>
    {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
    {difference && <div className="kb-reading kb-changes"><div tabIndex={0} role="region" aria-label={`Thay đổi của ${title}`}>
      {!difference.against ? <p>Chưa có bản trước để so sánh.</p> : <>
        <p>So với {difference.against.serving ? "bản trợ lý đang dùng" : "bản trước"}: {difference.against.filename}, thêm {whenIn(difference.against.created_at, t)}.</p>
        {!difference.changes.length && <p>Phần chữ giống hệt bản trước.</p>}
        <ul>{difference.changes.map((change, index) => <li key={index}>
          {!!change.removed.length && <p><strong data-tone="danger">Bỏ: </strong><del>{change.removed.join("\n")}</del></p>}
          {!!change.added.length && <p><strong data-tone="success">Thêm: </strong><ins>{change.added.join("\n")}</ins></p>}
        </li>)}</ul>
        {difference.cut > 0 && <p>Còn {difference.cut} chỗ khác chưa hiện: hãy đối chiếu cả tệp.</p>}
      </>}
    </div></div>}
  </>;
}
