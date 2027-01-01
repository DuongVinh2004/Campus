"use client";

import React, { useState } from "react";
import { AlertCircle, ArrowLeft, Star } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { ATTACHMENT_MAX_BYTES, problemMessage, ticketsApi, uploadTicketAttachment, type TicketDetail } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { useDeskDrafts } from "@/features/staff/desk-drafts";
import { ApiClientError } from "@/lib/api/client";
import { fieldLabel } from "@/lib/ticket-labels";
import { whenIn } from "@/lib/vn-date";
import { CaseAttachments, type FileMessage } from "./CaseAttachments";
import { CaseProgress, CaseStatus, isOpenStatus } from "./CaseStatus";
import { Code } from "@/components/shared/Code";
import { CaseThread } from "./CaseThread";

const MAX_TEXT = 2000;

const oneLine = (text: string) => text.replace(/\s+/g, " ").trim();

/** What the student sent, as name and value. The summary is written as "Mục đích: …" lines, so a field is not said twice. */
export function caseFacts(detail: Pick<TicketDetail, "summary" | "fields" | "title">): { rows: [string, string][]; text: string } {
  const lines = detail.summary.split("\n").map((line) => line.trim()).filter(Boolean);
  const pairs = lines.map((line) => /^([^:]{2,30}):\s+(.+)$/.exec(line));
  const labelled = lines.length > 0 && pairs.every(Boolean);
  const rows: [string, string][] = labelled ? pairs.map((pair) => [pair![1], pair![2]]) : [];
  // A field already in the summary, whole ("MI2020" in "Xác suất thống kê (MI2020)"), is not said again.
  // The stored field is one line and may be cut short, so it is compared with the summary as one line too.
  const said = [detail.title, ...(labelled ? rows.map(([, value]) => value) : [oneLine(detail.summary)])];
  for (const [key, value] of Object.entries(detail.fields ?? {})) if (value && !said.some((text) => text.includes(oneLine(value)))) rows.push([fieldLabel(key), value]);
  return { rows, text: labelled ? "" : detail.summary };
}

/** One case, for the student who sent it. Mount it with key={detail.id}: what is typed belongs to one case. */
export function TicketDetailView({ detail, onChange, onReload, onBack }: { detail: TicketDetail; onChange: (next: TicketDetail) => void; onReload: () => Promise<void>; onBack: () => void }) {
  const t = useT();
  const [fileMessage, setFileMessage] = useState<FileMessage>(null);
  const [uploading, setUploading] = useState(false);
  const [nudgeBusy, setNudgeBusy] = useState(false);
  const [nudgeMessage, setNudgeMessage] = useState<FileMessage>(null);
  const can = (action: TicketDetail["allowed_actions"][number]) => detail.allowed_actions?.includes(action) ?? false;
  const open = isOpenStatus(detail.status);
  const facts = caseFacts(detail);
  const events = (detail.events || []).filter((event) => event.visibility === "PUBLIC");
  const waiting = detail.status === "NEED_INFO";

  const addFile = async (file?: File) => {
    if (!file) return;
    if (file.size > ATTACHMENT_MAX_BYTES) { setFileMessage({ ok: false, text: t("stx.50") }); return; }
    try {
      setUploading(true);
      setFileMessage(null);
      await uploadTicketAttachment(detail.id, file);
      setFileMessage({ ok: true, text: t("stx.51", { name: file.name }) });
      await onReload();
    } catch (err) {
      setFileMessage({ ok: false, text: err instanceof Error ? err.message : problemMessage(err) });
    } finally {
      setUploading(false);
    }
  };

  const nudge = async () => {
    try {
      setNudgeBusy(true);
      setNudgeMessage(null);
      onChange(await ticketsApi.nudge(detail.id));
      setNudgeMessage({ ok: true, text: t("stx.54") });
    } catch (err) {
      setNudgeMessage({ ok: false, text: problemMessage(err) });
    } finally {
      setNudgeBusy(false);
    }
  };

  const reply = can("reply") && <ReplyForm detail={detail} onChange={onChange} />;

  return (
    <article data-testid="ticket-detail" className="campus-panel case-detail" aria-labelledby="case-title">
      <button type="button" className="case-back" onClick={onBack}><ArrowLeft size={18} aria-hidden="true" />{t("case.all")}</button>
      <header>
        <CaseStatus status={detail.status} />
        <h2 id="case-title">{detail.title}</h2>
        <p className="case-meta">
          <span><Code>{detail.code}</Code></span>
          <span>{t("case.sentAt", { when: whenIn(detail.created_at, t) })}</span>
          {detail.assignee_display && <span>{t("stx.10")} {detail.assignee_display}</span>}
        </p>
      </header>

      <div className="case-columns">
        <div className="case-main">
          <CaseProgress status={detail.status}
            taken={detail.status !== "CANCELLED" || !!detail.assignee_display || detail.events.some(event => event.kind === "CLAIMED" || event.kind === "STAFF_REPLY")} />

          {open && detail.due_at && (
            <div className="case-due" data-late={detail.overdue || undefined}>
              <p>{t("stx.14")} <strong>{whenIn(detail.due_at, t)}</strong>{detail.overdue && <span className="campus-pill" data-tone="danger">{t("stx.15")}</span>}</p>
              {detail.sla_basis && detail.sla_basis !== "WORKING_DAYS_APPROVED" && <small data-testid="ticket-due-provisional">{t("stx.45")}</small>}
              {detail.sla_paused && <small data-testid="ticket-sla-paused">{t("stx.38")}</small>}
              {can("nudge") && <><small>{t("stx.52")}</small><button type="button" data-testid="ticket-nudge" className="fluent-btn-secondary" disabled={nudgeBusy} onClick={() => void nudge()}>{t("stx.53")}</button></>}
            </div>
          )}
          {nudgeMessage && <p role={nudgeMessage.ok ? "status" : "alert"} className={nudgeMessage.ok ? "case-ok" : "campus-field-error"}>{nudgeMessage.text}</p>}

          {waiting && <p className="campus-alert" data-tone="warning"><AlertCircle size={18} aria-hidden="true" /><span>{t("stx.25")}</span></p>}

          <section>
            <h3>{t("stx.18")}</h3>
            <CaseThread events={events} />
            {reply}
          </section>

          {can("rate") && <RatingForm detail={detail} onChange={onChange} />}
          {detail.rating && <p data-testid="ticket-rating" className="case-rated"><Star size={18} aria-hidden="true" />{t("stx.59", { score: detail.rating.score })}</p>}
        </div>
        <aside className="case-side" aria-label={t("case.about")}>
          {(facts.rows.length > 0 || facts.text) && (
            <section>
              <h3>{t("stx.16")}</h3>
              {facts.text && <p className="case-summary">{facts.text}</p>}
              {facts.rows.length > 0 && <dl className="campus-facts">{facts.rows.map(([label, value], index) => <div key={index}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
            </section>
          )}

          {(Boolean(detail.attachments?.length) || can("attach")) && (
            <CaseAttachments files={detail.attachments ?? []} canAdd={can("attach")} uploading={uploading} message={fileMessage} inputId="ticket-attach-input" onFile={(file) => void addFile(file)} />
          )}

          {can("reopen") && <ReopenForm detail={detail} onChange={onChange} />}
          {can("cancel") && <CancelCase detail={detail} onChange={onChange} />}
        </aside>
      </div>
    </article>
  );
}

type FormProps = { detail: TicketDetail; onChange: (next: TicketDetail) => void };
const caseLine = (detail: TicketDetail) => `${detail.code} · ${detail.title}`;
const changed = () => window.dispatchEvent(new Event("campus:notifications-changed"));

function ReplyForm({ detail, onChange }: FormProps) {
  const t = useT();
  const confirm = useConfirm();
  // Waits in this tab, under one's own account, while another case is looked at.
  const [drafts, setDraft] = useDeskDrafts(), mine = `own:${detail.id}`, text = drafts[mine] ?? "";
  const setText = (value: string) => setDraft(mine, value);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!text.trim() || text.length > MAX_TEXT) return;
    if (!(await confirm({ title: t("case.replyAsk"), description: t("case.replyNote"), details: [{ label: t("case.case"), value: caseLine(detail) }], confirmLabel: t("case.send") }))) return;
    try {
      setBusy(true);
      setError(null);
      onChange(await ticketsApi.reply(detail.id, text.trim()));
      setText("");
      changed();
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="campus-form case-reply" onSubmit={(event) => void submit(event)}>
      <div className="campus-field">
        <label htmlFor="ticket-reply-input">{t("stx.24")}</label>
        <textarea id="ticket-reply-input" data-keeps-text="reload" data-testid="ticket-reply-input" value={text} onChange={(event) => setText(event.target.value)} maxLength={MAX_TEXT} rows={3} placeholder={t("stx.26")} />
      </div>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      <div className="case-send">
        <small>{text.length > MAX_TEXT * 0.8 && t("stx.37", { n: text.length })}</small>
        <button type="submit" data-testid="ticket-reply-submit" className="fluent-btn-primary" disabled={busy || !text.trim()}>{busy ? t("stx.27") : t("stx.28")}</button>
      </div>
    </form>
  );
}

function RatingForm({ detail, onChange }: FormProps) {
  const t = useT();
  const [score, setScore] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (score < 1) return;
    try {
      setBusy(true);
      setError(null);
      onChange(await ticketsApi.rate(detail.id, score, comment.trim()));
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(event) => void submit(event)} data-testid="ticket-rating-form" className="case-rating">
      <fieldset>
        <legend>{t("stx.55")}</legend>
        <div className="case-stars">
          {[1, 2, 3, 4, 5].map((n) => (
            <label key={n} data-on={n <= score || undefined}>
              <input type="radio" name="ticket-score" value={n} checked={score === n} onChange={() => setScore(n)} className="sr-only" />
              <span className="sr-only">{t("stx.60", { score: n })}</span>
              <Star size={28} aria-hidden="true" />
            </label>
          ))}
        </div>
      </fieldset>
      {/* The rest of the form appears once a score is chosen: one tap is already an answer worth sending. */}
      <div hidden={score === 0} className="campus-form">
        <div className="campus-field">
          <label htmlFor="ticket-rating-comment">{t("stx.57")}</label>
          <textarea id="ticket-rating-comment" value={comment} onChange={(event) => setComment(event.target.value)} maxLength={600} rows={2} />
        </div>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <button type="submit" data-testid="ticket-rating-submit" className="fluent-btn-primary" disabled={busy || score < 1}>{t("stx.58")}</button>
      </div>
    </form>
  );
}

function ReopenForm({ detail, onChange }: FormProps) {
  const t = useT();
  const confirm = useConfirm();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (text.trim().length < 5) return;
    if (!(await confirm({ title: t("case.reopenAsk"), description: t("case.reopenNote"), details: [{ label: t("case.case"), value: caseLine(detail) }], confirmLabel: t("case.reopen") }))) return;
    try {
      setBusy(true);
      setError(null);
      onChange(await ticketsApi.reopen(detail.id, text.trim()));
      changed();
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="campus-more">
      <summary>{t("stx.39")}</summary>
      <form onSubmit={(event) => void submit(event)} className="campus-form">
        <div className="campus-field">
          <label htmlFor="ticket-reopen-input">{t("case.reopenLabel")}</label>
          <textarea id="ticket-reopen-input" data-testid="ticket-reopen-input" value={text} onChange={(event) => setText(event.target.value)} maxLength={MAX_TEXT} rows={3} placeholder={t("stx.42")} />
          <small>{t("stx.41")}</small>
        </div>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <button type="submit" data-testid="ticket-reopen-submit" className="fluent-btn-secondary" disabled={busy || text.trim().length < 5}>{busy ? t("stx.43") : t("stx.40")}</button>
      </form>
    </details>
  );
}

/** Cancelling is final, so it is asked in its own dialog that says what happens and takes the reason. */
function CancelCase({ detail, onChange }: FormProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [moved, setMoved] = useState<TicketDetail | null>(null); // the case as it stands, when it could not be cancelled any more
  const close = () => { setOpen(false); setError(null); if (moved) { onChange(moved); changed(); } };
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      setBusy(true);
      setError(null);
      const updated = await ticketsApi.cancel(detail.id, reason.trim());
      setOpen(false);
      onChange(updated);
      changed();
    } catch (err) {
      setError(problemMessage(err));
      if (err instanceof ApiClientError && err.status === 409) setMoved(await ticketsApi.detail(detail.id).catch(() => null));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="case-cancel">
      <button type="button" data-testid="ticket-cancel-button" className="campus-text-button" data-tone="danger" onClick={() => setOpen(true)}>{t("stx.29")}</button>
      <AccessibleDialog closeOnBackdrop={false} open={open} onClose={close} preventClose={busy} labelledBy="case-cancel-title" describedBy="case-cancel-note" className="campus-sheet">
        <form onSubmit={(event) => void submit(event)}>
          <div className="campus-sheet-head"><h2 id="case-cancel-title">{t("stx.30")}</h2></div>
          <p id="case-cancel-note" className="campus-sheet-lead">{t("stx.31")}</p>
          <p className="case-cancel-what"><strong>{detail.title}</strong><span><Code>{detail.code}</Code></span></p>
          <div className="campus-field">
            <label htmlFor="ticket-cancel-reason">{t("stx.32")}</label>
            <input id="ticket-cancel-reason" data-autofocus value={reason} onChange={(event) => setReason(event.target.value)} maxLength={500} />
          </div>
          {error && <p role="alert" className="campus-field-error mt-3">{error}</p>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={close}>{t("stx.35")}</button>
            <button type="submit" data-testid="ticket-cancel-confirm" className="btn-danger" disabled={busy}>{busy ? t("stx.33") : t("stx.34")}</button>
          </div>
        </form>
      </AccessibleDialog>
    </div>
  );
}
