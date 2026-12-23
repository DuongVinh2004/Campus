"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useRef, useState } from "react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { usePreviewImages } from "./use-preview-images";

type Page = { page: number; text: string; expected_page_sha256: string; preview_image_sha256: string };
type Preview = { expected_revision: number; expected_rendition_sha256: string; intake_id: string; pages: Page[] };
type Item = { id: string; created_by: string; proposal_sha256: string; revision: number; version_id: string | null; latest_verdict?: string | null };
type Detail = { correction_id: string; created_by: string; proposal_sha256: string; revision: number; intake_id: string; pages: Page[]; note: string };
const base = "/v1/knowledge/platform";

async function request(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store",
    headers: init.headers });
  if (!response.ok) { const problem = await response.json().catch(() => ({})); throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof problem.detail === "string" ? problem.detail : `Chưa thực hiện được (${response.status}).`); }
  return response;
}
const send = (path: string, key: string, body: unknown) => request(path, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": key }, body: JSON.stringify(body) });

/** Proposing better text for one page next to its picture, and deciding on somebody else's proposal. The original stays. */
export function RenditionCorrection({ versionId, actorId, authorId, onCreated }: {
  versionId: string; actorId: string; authorId: string; onCreated: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [history, setHistory] = useState<Item[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [texts, setTexts] = useState<Record<number, string>>({});
  const [verdict, setVerdict] = useState("REJECTED");
  const { images, cacheImage } = usePreviewImages();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const key = useRef<string | null>(null);
  const forget = () => { key.current = null; };
  async function load() {
    const [a, b] = await Promise.all([request(`${base}/versions/${versionId}/correction-preview`), request(`${base}/versions/${versionId}/corrections`)]);
    setPreview(await a.json()); setHistory((await b.json()).items);
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const page = preview?.pages[pageIndex];
  const propose = (data: FormData, form: HTMLFormElement) => void run(async () => {
    if (!preview || !page) return;
    key.current ||= crypto.randomUUID();
    await (await send(`${base}/versions/${versionId}/corrections`, key.current, { expected_revision: preview.expected_revision, expected_rendition_sha256: preview.expected_rendition_sha256,
      pages: [{ ...page, text: data.get("corrected_text") }], note: data.get("note"), confirmed_source_comparison: data.get("compared") === "on" })).json();
    key.current = null; form.reset(); setTexts(old => { const next = { ...old }; delete next[page.page]; return next; });
    setNotice("Đã gửi đề xuất sửa, cần một người khác đối chiếu. Trợ lý vẫn dùng bản hiện tại."); await load();
  });
  const review = (data: FormData) => void run(async () => {
    if (!detail) return;
    key.current ||= crypto.randomUUID();
    const result = await (await send(`${base}/corrections/${detail.correction_id}/reviews`, key.current, { expected_revision: detail.revision, expected_proposal_sha256: detail.proposal_sha256,
      verdict: data.get("verdict"), coverage: data.get("verdict") === "APPROVED" ? "PROSE_ONLY" : null, note: data.get("note"), confirmed_full_page_and_conditions: data.get("compared") === "on" })).json();
    key.current = null; setDetail(null);
    setNotice(result.version_id ? "Đã tạo phiên bản mới với phần chữ đã sửa. Còn bước xử lý và duyệt trước khi phát hành." : "Đã từ chối đề xuất; quyết định được lưu lại.");
    await load(); if (result.version_id) onCreated(result.version_id);
  });
  const image = (intake: string, number: number) => void run(async () => {
    cacheImage(`${intake}:${number}`, await (await request(`${base}/intakes/${intake}/pages/${number}/preview`)).blob());
  });
  const picture = (intake: string, number: number, alt: string) => images[`${intake}:${number}`]
    ? <img src={images[`${intake}:${number}`]} alt={alt} />
    : <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => image(intake, number)}>Mở ảnh gốc trang {number}</button>;

  if (!open) return <button type="button" className="fluent-btn-secondary kb-tool" onClick={() => { setOpen(true); void run(load); }}>Sửa chữ đọc sai</button>;
  return (
    <section aria-label="Sửa chữ đọc sai" className="kb-workspace">
      <div className="campus-panel-head"><h3>Sửa chữ đọc sai</h3><button type="button" className="campus-text-button" onClick={() => setOpen(false)}>Đóng</button></div>
      <p className="campus-note">Chỉ dùng cho trang văn xuôi, không dùng cho bảng. Tệp gốc, ngày ban hành và ngày hiệu lực giữ nguyên; mỗi lần sửa cần một người khác đối chiếu.</p>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      {preview && actorId === authorId && page && (
        <CheckedForm label="Đề xuất sửa chữ" submit="Gửi đề xuất" busy={busy} onEdit={forget} onSubmit={propose}>
          <Field label="Trang cần sửa"><select value={pageIndex} onChange={event => setPageIndex(Number(event.target.value))}>{preview.pages.map((item, index) => <option key={item.page} value={index}>Trang {item.page}</option>)}</select></Field>
          <div data-wide className="kb-picture">{picture(preview.intake_id, page.page, "Ảnh gốc để đối chiếu toàn trang")}</div>
          <Field label="Toàn bộ chữ của trang sau khi sửa" wide><textarea name="corrected_text" rows={10} value={texts[page.page] ?? page.text}
            onChange={event => setTexts(old => ({ ...old, [page.page]: event.target.value }))} required data-min={20} data-need="Toàn bộ chữ của trang (ít nhất 20 ký tự)" maxLength={200000} /></Field>
          <Field label="Sửa chỗ nào, căn cứ vào đâu" wide><textarea name="note" rows={2} required data-min={10} data-need="Sửa chỗ nào, căn cứ vào đâu (ít nhất 10 ký tự)" maxLength={2000} /></Field>
          <label className="campus-check" data-wide><input type="checkbox" name="compared" required data-need="ô xác nhận đã đối chiếu" /><span>Tôi đã đối chiếu chữ với đúng ảnh của cả trang, giữ nguyên điều kiện và ngoại lệ.</span></label>
        </CheckedForm>
      )}
      {preview && history.length === 0 && actorId !== authorId && <p className="campus-note">Chưa có đề xuất sửa nào. Người gửi tài liệu là người đề xuất, bạn là người đối chiếu.</p>}
      {history.length > 0 && <ul className="campus-entries">{history.map((item, index) => (
        <li key={item.id} className="campus-entry">
          <div className="campus-entry-what"><strong>Đề xuất {history.length - index}</strong><small>{item.version_id ? "Đã duyệt, có phiên bản riêng" : item.latest_verdict === "REJECTED" ? "Đã từ chối" : "Chờ người khác đối chiếu"}</small></div>
          {detail?.correction_id !== item.id && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void run(async () => { setDetail(await (await request(`${base}/corrections/${item.id}`)).json()); forget(); setVerdict("REJECTED"); })}>Mở đề xuất để đối chiếu</button>}
          {detail?.correction_id === item.id && <div className="campus-entry-form">
            <p className="campus-quote"><strong>Người đề xuất ghi:</strong> {detail.note}</p>
            {detail.pages.map(p => <div key={p.page} className="kb-picture">{picture(detail.intake_id, p.page, `Ảnh gốc trang ${p.page} để duyệt bản sửa`)}
              <h4>Chữ sau khi sửa, trang {p.page}</h4><p className="kb-text">{p.text}</p></div>)}
            {detail.created_by === actorId ? <><p className="campus-note">Bạn là người đề xuất nên không tự duyệt được. Cần một người khác có quyền quản lý nguồn tài liệu.</p>
              <button type="button" className="campus-text-button" onClick={() => setDetail(null)}>Đóng đề xuất</button></> : (
              <CheckedForm label="Kết luận về đề xuất" submit="Lưu kết luận" busy={busy} onEdit={forget} onClose={() => setDetail(null)} closeLabel="Đóng đề xuất" onSubmit={review}>
                <Field label="Kết luận" wide><select name="verdict" value={verdict} onChange={event => setVerdict(event.target.value)}><option value="REJECTED">Chưa đạt, từ chối</option><option value="APPROVED">Khớp với ảnh gốc của cả trang</option></select></Field>
                <Field label="Bạn đã đối chiếu những gì" wide><textarea name="note" rows={3} required data-min={10} data-need="Bạn đã đối chiếu những gì (ít nhất 10 ký tự)" maxLength={2000} /></Field>
                <label className="campus-check" data-wide><input name="compared" type="checkbox" required={verdict === "APPROVED"} data-need="ô xác nhận đã đối chiếu" /><span>Tôi đã đối chiếu toàn trang: chỉ có văn xuôi, giữ đủ điều kiện và ngoại lệ.</span></label>
              </CheckedForm>
            )}
          </div>}
        </li>
      ))}</ul>}
    </section>
  );
}
