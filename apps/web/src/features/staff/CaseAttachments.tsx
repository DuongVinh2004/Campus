"use client";

import React, { useState } from "react";
import { Paperclip } from "lucide-react";
import {
  ATTACHMENT_ACCEPT,
  ATTACHMENT_MAX_BYTES,
  attachmentHref,
  uploadTicketAttachment,
  type TicketAttachment,
} from "@/lib/campus-ops-api";

const when = (iso: string) => {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
};

/** Files on a case (both sides see them) and, when the server allows it, a picker to add one. */
export function CaseAttachments({ ticketId, items, canAttach, onAdded }: {
  ticketId: string; items: TicketAttachment[]; canAttach: boolean; onAdded: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  if (!items.length && !canAttach) return null;

  const send = async (file?: File) => {
    if (!file) return;
    if (file.size > ATTACHMENT_MAX_BYTES) { setMessage({ ok: false, text: "Tệp lớn hơn 10 MB." }); return; }
    setBusy(true); setMessage(null);
    try {
      await uploadTicketAttachment(ticketId, file);
      setMessage({ ok: true, text: `Đã gửi tệp ${file.name}.` });
      onAdded();
    } catch (error) {
      setMessage({ ok: false, text: error instanceof Error ? error.message : "Không gửi được tệp." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2" data-testid="staff-attachments">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">Tệp đính kèm</h3>
      {items.length ? (
        <ul className="space-y-1.5">
          {items.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-2 text-sm">
              <Paperclip className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" aria-hidden="true" />
              <a href={attachmentHref(a.download_url)} target="_blank" rel="noopener noreferrer"
                className="break-all font-medium text-[var(--color-primary)] hover:underline">{a.filename}</a>
              <span className="text-xs text-[var(--text-secondary)]">
                {Math.max(1, Math.round(a.byte_size / 1024))} KB · {a.uploader_display} ({a.uploader_role_label}) · {when(a.created_at)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm italic text-[var(--text-secondary)]">Chưa có tệp nào.</p>
      )}
      {canAttach && (
        <div className="space-y-1">
          <label htmlFor="staff-attach-input" className="block text-xs text-[var(--text-secondary)]">
            Gửi tệp cho sinh viên (PDF, PNG hoặc JPEG, tối đa 10 MB; được quét virus trước khi lưu)
          </label>
          <input id="staff-attach-input" data-testid="staff-attach-input" type="file" accept={ATTACHMENT_ACCEPT} disabled={busy}
            onChange={(e) => { void send(e.target.files?.[0]); e.target.value = ""; }} className="block w-full text-sm" />
          {busy && <p role="status" className="text-xs text-[var(--text-secondary)]">Đang gửi tệp…</p>}
          {message && (
            <p role={message.ok ? "status" : "alert"} className={`text-xs ${message.ok ? "text-[var(--text-secondary)]" : "text-[var(--color-danger)]"}`}>
              {message.text}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
