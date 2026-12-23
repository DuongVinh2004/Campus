import React from "react";
import { FileText, Upload } from "lucide-react";
import { ATTACHMENT_ACCEPT, attachmentHref, type TicketAttachment } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { whenText } from "@/lib/vn-date";

export type FileMessage = { ok: boolean; text: string } | null;
const sizeText = (bytes: number) => (bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** Files of a case, with one button to add another (the native file field stays underneath for keyboard and readers). */
export function CaseAttachments({ files, canAdd, uploading, message, inputId, onFile }: {
  files: TicketAttachment[]; canAdd: boolean; uploading: boolean; message: FileMessage; inputId: string; onFile: (file?: File) => void;
}) {
  const t = useT();
  return (
    <section className="case-files" data-testid="ticket-attachments">
      <h3>{t("stx.46")}</h3>
      {files.length > 0 && (
        <ul>
          {files.map((file) => (
            <li key={file.id}>
              <FileText size={20} aria-hidden="true" />
              <div>
                <a href={attachmentHref(file.download_url)} target="_blank" rel="noopener noreferrer">{file.filename}</a>
                <small>{sizeText(file.byte_size)} · {file.uploader_display} · {whenText(file.created_at, t)}</small>
              </div>
            </li>
          ))}
        </ul>
      )}
      {files.length === 0 && !canAdd && <p className="case-none">{t("stx.47")}</p>}
      {canAdd && (
        <div className="campus-upload">
          <input id={inputId} data-testid={inputId} type="file" className="sr-only" accept={ATTACHMENT_ACCEPT} disabled={uploading} aria-describedby={`${inputId}-hint`}
            onChange={(event) => { onFile(event.target.files?.[0]); event.target.value = ""; }} />
          <label htmlFor={inputId} data-disabled={uploading || undefined}><Upload size={17} aria-hidden="true" />{uploading ? t("stx.49") : t("case.addFile")}</label>
          <small id={`${inputId}-hint`}>{t("stx.48")}</small>
        </div>
      )}
      {uploading && <p role="status" className="sr-only">{t("stx.49")}</p>}
      {message && <p role={message.ok ? "status" : "alert"} className={message.ok ? "case-ok" : "campus-field-error"}>{message.text}</p>}
    </section>
  );
}
