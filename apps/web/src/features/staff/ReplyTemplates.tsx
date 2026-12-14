"use client";

import React, { useCallback, useEffect, useState } from "react";
import { FileText, Pencil, Trash2 } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { fillTemplate, problemMessage, staffApi, type ReplyTemplate, type Ticket } from "@/lib/campus-ops-api";

/**
 * Shared reply templates. Picking one puts its text, with the case's placeholders filled, into the reply box; the officer
 * still reads and sends it. The team's templates are managed in a dialog (create, edit, archive; every change is audited).
 */
export function ReplyTemplatePicker({ ticket, onPick, disabled }: {
  ticket: Pick<Ticket, "owner_display" | "code" | "service_label">; onPick: (text: string) => void; disabled?: boolean;
}) {
  const [items, setItems] = useState<ReplyTemplate[]>([]);
  const [placeholders, setPlaceholders] = useState<Record<string, string>>({});
  const [failed, setFailed] = useState(false);
  const [manage, setManage] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await staffApi.templates();
      setItems(res.items); setPlaceholders(res.placeholders); setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  if (failed) return null;

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="staff-template-picker">
      <label htmlFor="staff-template-select" className="text-xs text-[var(--text-secondary)]">Mẫu trả lời:</label>
      <select id="staff-template-select" value="" disabled={disabled || !items.length}
        onChange={(e) => {
          const chosen = items.find((it) => it.id === e.target.value);
          if (chosen) onPick(fillTemplate(chosen.body, ticket).slice(0, 2000));
        }}
        className="min-h-[44px] max-w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-3 text-sm">
        <option value="">{items.length ? "Chọn mẫu để điền vào ô phản hồi…" : "Chưa có mẫu"}</option>
        {items.map((it) => <option key={it.id} value={it.id}>{it.title}</option>)}
      </select>
      <button type="button" onClick={() => setManage(true)} className="min-h-[44px] rounded-lg px-3 text-xs underline">
        Quản lý mẫu
      </button>
      {manage && (
        <TemplateManager items={items} placeholders={placeholders} onClose={() => setManage(false)} onChanged={load} />
      )}
    </div>
  );
}

function TemplateManager({ items, placeholders, onClose, onChanged }: {
  items: ReplyTemplate[]; placeholders: Record<string, string>; onClose: () => void; onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<ReplyTemplate | null>(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmArchive, setConfirmArchive] = useState<ReplyTemplate | null>(null);

  const startEdit = (it: ReplyTemplate | null) => {
    setEditing(it); setTitle(it?.title ?? ""); setBody(it?.body ?? ""); setError(null);
  };
  const valid = title.trim().length >= 3 && title.trim().length <= 80 && body.trim().length >= 10 && body.trim().length <= 2000;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true); setError(null);
    try {
      if (editing) await staffApi.updateTemplate(editing.id, title.trim(), body.trim());
      else await staffApi.createTemplate(title.trim(), body.trim());
      await onChanged();
      startEdit(null);
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const archive = async (it: ReplyTemplate) => {
    setBusy(true); setError(null);
    try {
      await staffApi.archiveTemplate(it.id);
      await onChanged();
      if (editing?.id === it.id) startEdit(null);
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false); setConfirmArchive(null);
    }
  };

  return (
    <AccessibleDialog open onClose={onClose} labelledBy="template-manager-title"
      className="relative max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 text-[var(--text-primary)] shadow-lg">
      <h3 id="template-manager-title" className="text-lg font-semibold">Mẫu trả lời dùng chung</h3>
      <p className="mt-1 text-xs text-[var(--text-secondary)]">
        Mọi cán bộ thấy cùng bộ mẫu. Chỗ trống tự điền: {Object.entries(placeholders).map(([k, v]) => `${k} = ${v}`).join("; ")}.
      </p>
      <ul className="mt-4 divide-y divide-[var(--border-color)] rounded-lg border border-[var(--border-color)]">
        {items.map((it) => (
          <li key={it.id} className="flex items-start justify-between gap-3 p-3">
            <div className="min-w-0">
              <p className="text-sm font-medium">{it.title}</p>
              <p className="line-clamp-2 text-xs text-[var(--text-secondary)]">{it.body}</p>
            </div>
            <div className="flex shrink-0 gap-1">
              <button type="button" onClick={() => startEdit(it)} aria-label={`Sửa mẫu ${it.title}`} className="min-h-9 min-w-9 rounded p-2 hover:bg-[var(--surface-subtle)]">
                <Pencil className="h-4 w-4" aria-hidden="true" />
              </button>
              <button type="button" onClick={() => setConfirmArchive(it)} aria-label={`Lưu trữ mẫu ${it.title}`} className="min-h-9 min-w-9 rounded p-2 hover:bg-[var(--surface-subtle)]">
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </li>
        ))}
        {!items.length && <li className="p-3 text-sm text-[var(--text-secondary)]">Chưa có mẫu nào.</li>}
      </ul>
      {confirmArchive && (
        <div role="alertdialog" aria-label="Xác nhận lưu trữ mẫu" className="mt-3 rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 text-sm">
          <p>Lưu trữ mẫu “{confirmArchive.title}”? Mẫu sẽ không còn hiện trong danh sách chọn; lịch sử sửa đổi vẫn ở nhật ký.</p>
          <div className="mt-2 flex gap-2">
            <button type="button" disabled={busy} onClick={() => void archive(confirmArchive)} className="btn-danger rounded-lg px-3 py-1.5 text-sm">Lưu trữ</button>
            <button type="button" onClick={() => setConfirmArchive(null)} className="fluent-btn-secondary">Không</button>
          </div>
        </div>
      )}
      <form onSubmit={save} className="mt-4 space-y-2" aria-label={editing ? "Sửa mẫu" : "Thêm mẫu"}>
        <h4 className="flex items-center gap-2 text-sm font-semibold"><FileText className="h-4 w-4" aria-hidden="true" />{editing ? `Sửa: ${editing.title}` : "Thêm mẫu mới"}</h4>
        <label className="block text-xs text-[var(--text-secondary)]">Tên mẫu (3–80 ký tự)
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} className="campus-input mt-1 w-full" />
        </label>
        <label className="block text-xs text-[var(--text-secondary)]">Nội dung (10–2000 ký tự)
          <textarea value={body} onChange={(e) => setBody(e.target.value)} maxLength={2000} rows={5} className="campus-input mt-1 w-full" />
        </label>
        {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
        <div className="flex justify-end gap-2">
          {editing && <button type="button" onClick={() => startEdit(null)} className="fluent-btn-secondary">Bỏ sửa</button>}
          <button type="button" onClick={onClose} className="fluent-btn-secondary">Đóng</button>
          <button type="submit" disabled={busy || !valid} className="fluent-btn-primary">{editing ? "Lưu thay đổi" : "Thêm mẫu"}</button>
        </div>
      </form>
    </AccessibleDialog>
  );
}
