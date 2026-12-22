"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Pencil, Plus, Trash2 } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { IconButton } from "@/components/shared/IconButton";
import { fillTemplate, problemMessage, staffApi, type ReplyTemplate, type Ticket } from "@/lib/campus-ops-api";

/**
 * Shared reply templates. Picking one puts its text, with the case's placeholders filled, into the reply box; the officer
 * still reads and sends it. The team's templates are managed in a dialog (create, edit, archive; every change is audited).
 */
export function ReplyTemplatePicker({ ticket, onPick, disabled }: {
  ticket: Pick<Ticket, "owner_display" | "code" | "service_label">; onPick: (text: string) => void; disabled?: boolean;
}) {
  const [items, setItems] = useState<ReplyTemplate[] | null>(null);
  const [placeholders, setPlaceholders] = useState<Record<string, string>>({});
  const [manage, setManage] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await staffApi.templates();
      setItems(res.items);
      setPlaceholders(res.placeholders);
    } catch {
      setItems(null); // The reply box works without templates, so a failure here takes nothing else away.
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  if (!items) return null;

  return (
    <div className="desk-templates" data-testid="staff-template-picker">
      {items.length > 0 && (
        <select aria-label="Mẫu trả lời" value="" disabled={disabled}
          onChange={(event) => {
            const picked = items.find((item) => item.id === event.target.value);
            if (picked) onPick(fillTemplate(picked.body, ticket).slice(0, 2000));
          }}>
          <option value="">Chèn mẫu trả lời</option>
          {items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      )}
      <button type="button" className="campus-text-button" onClick={() => setManage(true)}>{items.length > 0 ? "Quản lý mẫu" : "Tạo mẫu trả lời"}</button>
      {manage && <TemplateManager items={items} placeholders={placeholders} onClose={() => setManage(false)} onChanged={load} />}
    </div>
  );
}

type View = { name: "list" } | { name: "form"; item: ReplyTemplate | null } | { name: "archive"; item: ReplyTemplate };

function TemplateManager({ items, placeholders, onClose, onChanged }: {
  items: ReplyTemplate[]; placeholders: Record<string, string>; onClose: () => void; onChanged: () => Promise<void>;
}) {
  const [view, setView] = useState<View>({ name: "list" });
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field?: "title" | "body"; text: string } | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const top = useRef<HTMLHeadingElement>(null);
  const shown = useRef<View["name"]>("list");
  // The button that was pressed leaves with its view, so the reader is put at the start of the new one.
  useEffect(() => {
    if (shown.current === view.name) return;
    shown.current = view.name;
    (view.name === "form" ? document.getElementById("template-title") : top.current)?.focus();
  }, [view]);

  const go = (next: View) => {
    if (next.name === "form") { setTitle(next.item?.title ?? ""); setBody(next.item?.body ?? ""); }
    setError(null);
    setView(next);
  };
  /** Puts a placeholder where the cursor is, so its spelling never has to be typed. */
  const insert = (key: string) => {
    const at = area.current?.selectionStart ?? body.length, end = area.current?.selectionEnd ?? at;
    setBody((text) => `${text.slice(0, at)}${key}${text.slice(end)}`.slice(0, 2000));
    window.requestAnimationFrame(() => { area.current?.focus(); area.current?.setSelectionRange(at + key.length, at + key.length); });
  };
  const run = async (work: () => Promise<unknown>) => {
    try {
      setBusy(true);
      setError(null);
      await work();
      await onChanged();
      go({ name: "list" });
    } catch (err) {
      setError({ text: problemMessage(err) });
    } finally {
      setBusy(false);
    }
  };
  const save = (event: React.FormEvent) => {
    event.preventDefault();
    event.stopPropagation(); // The dialog is a portal inside the reply form: this submit must not reach it.
    if (view.name !== "form") return;
    if (title.trim().length < 3) { setError({ field: "title", text: "Tên mẫu cần ít nhất 3 ký tự." }); return; }
    if (body.trim().length < 10) { setError({ field: "body", text: "Nội dung cần ít nhất 10 ký tự." }); return; }
    void run(() => view.item ? staffApi.updateTemplate(view.item.id, title.trim(), body.trim()) : staffApi.createTemplate(title.trim(), body.trim()));
  };

  const heading = view.name === "list" ? "Mẫu trả lời dùng chung" : view.name === "archive" ? "Lưu trữ mẫu này?" : view.item ? "Sửa mẫu" : "Thêm mẫu";
  return (
    <AccessibleDialog closeOnBackdrop={false} open onClose={onClose} preventClose={busy} labelledBy="template-manager-title" className="campus-sheet desk-manager">
      <div className="campus-sheet-head"><h2 id="template-manager-title" ref={top} tabIndex={-1}>{heading}</h2></div>

      {view.name === "list" && (
        <>
          <p className="campus-sheet-lead">Mọi cán bộ cùng dùng bộ mẫu này. Sửa một mẫu là sửa cho tất cả.</p>
          {items.length === 0 ? <p className="case-none">Chưa có mẫu nào.</p> : (
            <ul className="desk-template-list">
              {items.map((item) => (
                <li key={item.id}>
                  <div><strong>{item.title}</strong><p>{item.body}</p></div>
                  <IconButton label={`Sửa mẫu ${item.title}`} onClick={() => go({ name: "form", item })} icon={<Pencil size={18} />} />
                  <IconButton label={`Lưu trữ mẫu ${item.title}`} onClick={() => go({ name: "archive", item })} icon={<Trash2 size={18} />} />
                </li>
              ))}
            </ul>
          )}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" onClick={onClose}>Đóng</button>
            <button type="button" className="fluent-btn-primary" onClick={() => go({ name: "form", item: null })}><Plus size={18} aria-hidden="true" />Thêm mẫu</button>
          </div>
        </>
      )}

      {view.name === "form" && (
        <form onSubmit={save} noValidate className="campus-form">
          <div className="campus-field">
            <label htmlFor="template-title">Tên mẫu</label>
            <input id="template-title" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={80} placeholder="Ví dụ: Cần bổ sung ảnh thẻ" aria-invalid={error?.field === "title" || undefined} />
            {error?.field === "title" && <p role="alert" className="campus-field-error">{error.text}</p>}
          </div>
          <div className="campus-field">
            <label htmlFor="template-body">Nội dung</label>
            <textarea id="template-body" ref={area} value={body} onChange={(event) => setBody(event.target.value)} maxLength={2000} rows={7} aria-invalid={error?.field === "body" || undefined} />
            {error?.field === "body" && <p role="alert" className="campus-field-error">{error.text}</p>}
          </div>
          {Object.keys(placeholders).length > 0 && (
            <div className="campus-field">
              <small id="template-placeholders">Chèn chỗ trống, khi dùng mẫu sẽ tự điền theo từng hồ sơ:</small>
              <div className="campus-quick" role="group" aria-labelledby="template-placeholders">
                {Object.entries(placeholders).map(([key, label]) => <button key={key} type="button" onClick={() => insert(key)}><Plus size={15} aria-hidden="true" />{label}</button>)}
              </div>
            </div>
          )}
          {error && !error.field && <p role="alert" className="campus-field-error">{error.text}</p>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => go({ name: "list" })}><ArrowLeft size={18} aria-hidden="true" />Danh sách mẫu</button>
            <button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? "Đang lưu…" : view.item ? "Lưu thay đổi" : "Lưu mẫu"}</button>
          </div>
        </form>
      )}

      {view.name === "archive" && (
        <>
          <p className="campus-sheet-lead">Mẫu <strong>{view.item.title}</strong> sẽ không còn trong danh sách chọn của mọi cán bộ. Các trả lời đã gửi không thay đổi.</p>
          {error && <p role="alert" className="campus-field-error">{error.text}</p>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => go({ name: "list" })}>Giữ lại</button>
            <button type="button" className="btn-danger" disabled={busy} onClick={() => void run(() => staffApi.archiveTemplate(view.item.id))}>{busy ? "Đang lưu trữ…" : "Lưu trữ mẫu"}</button>
          </div>
        </>
      )}
    </AccessibleDialog>
  );
}
