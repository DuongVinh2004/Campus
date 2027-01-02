"use client";
import React, { useId, useState } from "react";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { ApiClient, ApiClientError } from "../../lib/api/client";
import { underOneKey } from "../../lib/one-key";

/** Must match CONSENT_VERSION in services/api/.../gap_reports.py; a different value is refused by the server. */
export const GAP_CONSENT_VERSION = "p2-2026-12-22";
const MAX_QUESTION = 500;

type Receipt = { delete_code: string; question: string | null; text_kept: boolean; expires_at: string };
type Status = { reported_at: string; expires_at: string; decision: { action: string; at: string } | null };
const STATES = new Set(["NEEDS_SOURCE", "SOURCE_OUTDATED", "OUT_OF_SCOPE", "RESOLVED"]);
const day = (iso: string) => new Date(iso).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });

/** A report sent earlier, found again by its code: what staff did about it, and the delete the consent text promises. */
function ReportLookup({ client }: { client: Pick<ApiClient, "post"> }) {
  const t = useT();
  const id = useId();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState<Status | null>(null);
  const [deleted, setDeleted] = useState(false);
  const call = async (work: () => Promise<void>, failure: MessageKey) => {
    setBusy(true); setError("");
    try { await work(); }
    catch (caught) { setError(t(caught instanceof ApiClientError && caught.problem.status === 404 ? "gapx.lookupNotFound" : failure)); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => { setStatus(null); setDeleted(false); setStatus(await client.post<Status>("/v1/answer-gap-reports/status", { delete_code: code.trim() })); }, "gapx.lookupError");
  const remove = () => call(async () => { await client.post("/v1/answer-gap-reports/delete", { delete_code: code.trim() }); setDeleted(true); setStatus(null); }, "gapx.deleteError");
  const action = status?.decision?.action;
  return <div className="chat-lookup" data-testid="gap-report-lookup">
    <label htmlFor={`${id}-code`}>{t("gapx.lookupCode")}</label>
    <div>
      <input id={`${id}-code`} className="fluent-input" value={code} maxLength={100} disabled={busy} autoComplete="off" onChange={(event) => setCode(event.target.value)} />
      <button type="button" className="fluent-btn-secondary" disabled={busy || code.trim().length < 8} onClick={() => void look()}>{t("gapx.lookup")}</button>
    </div>
    {error && <p role="alert" className="campus-field-error">{error}</p>}
    {deleted && <p role="status" className="campus-done">{t("gapx.deleted")}</p>}
    {status && <div role="status">
      <p><strong>{t(action && STATES.has(action) ? (`gapx.state.${action}` as MessageKey) : "gapx.state.WAITING")}</strong></p>
      <p>{t("gapx.lookupSent", { at: day(status.reported_at), until: day(status.expires_at) })}</p>
      <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void remove()}>{t("gapx.delete")}</button>
    </div>}
  </div>;
}

/** "Report missing information": the student chooses to send one question, after reading what happens to it (P2). */
// variant "abstain": under a refusal, where a missing source is most likely, the trigger is a labelled button rather than a small link.
export function GapReport({ question, client = new ApiClient(), variant = "inline" }: { question: string; client?: Pick<ApiClient, "post">; variant?: "inline" | "abstain" }) {
  const t = useT();
  const titleId = useId();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(question);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [deleted, setDeleted] = useState(false);
  const [lookup, setLookup] = useState(false);

  const close = () => { if (busy) return; setOpen(false); setAgreed(false); setError(""); setLookup(false); };
  const send = async () => {
    setBusy(true); setError("");
    try {
      setReceipt(await underOneKey(["gap-report", text], key => client.post<Receipt>("/v1/answer-gap-reports",
        { question: text, consent: true, consent_version: GAP_CONSENT_VERSION }, { "Idempotency-Key": key })));
    } catch (caught) {
      setError(t(caught instanceof ApiClientError && caught.status === 429 ? "gapx.limit" : "gapx.error"));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!receipt) return;
    setBusy(true); setError("");
    try {
      await client.post("/v1/answer-gap-reports/delete", { delete_code: receipt.delete_code });
      setDeleted(true);
    } catch {
      setError(t("gapx.deleteError"));
    } finally {
      setBusy(false);
    }
  };

  return <>
    <button type="button" data-testid={`gap-report-${variant}`}
      className={variant === "abstain" ? "fluent-btn-secondary" : "chat-act"} data-wide={variant === "inline" || undefined}
      onClick={() => { setText(question); setReceipt(null); setDeleted(false); setOpen(true); }}>{t(variant === "abstain" ? "gapx.abstain" : "gapx.open")}</button>
    <AccessibleDialog closeOnBackdrop={false} open={open} onClose={close} preventClose={busy} labelledBy={titleId} className="campus-sheet">
      <div className="chat-report">
        <header className="campus-sheet-head"><h2 id={titleId}>{t("gapx.title")}</h2></header>
        {!receipt ? <>
          <label className="campus-field"><span>{t("gapx.question")}</span>
            <textarea rows={3} maxLength={MAX_QUESTION} value={text} disabled={busy} onChange={(event) => setText(event.target.value)} />
          </label>
          <p>{t("gapx.intro")}</p>
          <ul>
            <li>{t("gapx.purpose")}</li><li>{t("gapx.who")}</li><li>{t("gapx.keep")}</li><li>{t("gapx.withdraw")}</li><li>{t("gapx.warning")}</li>
          </ul>
          <label className="campus-check"><input type="checkbox" checked={agreed} disabled={busy} onChange={(event) => setAgreed(event.target.checked)} /><span>{t("gapx.agree")}</span></label>
          {error && <p role="alert" className="campus-field-error">{error}</p>}
          {lookup ? <ReportLookup client={client} />
            : <button type="button" className="campus-text-button" onClick={() => setLookup(true)}>{t("gapx.lookupOpen")}</button>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={close}>{t("gapx.cancel")}</button>
            <button type="button" className="fluent-btn-primary" disabled={busy || !agreed || text.trim().length < 3} onClick={() => void send()}>{busy ? t("gapx.sending") : t("gapx.send")}</button>
          </div>
        </> : <>
          <p role="status" className="campus-done">{deleted ? t("gapx.deleted") : t(receipt.text_kept ? "gapx.sent" : "gapx.sentNoText")}</p>
          {!deleted && <>
            {receipt.text_kept && <p>{t("gapx.kept")} <q>{receipt.question}</q></p>}
            <p>{t("gapx.code")}</p>
            <p className="chat-code-line"><code>{receipt.delete_code}</code></p>
            {error && <p role="alert" className="campus-field-error">{error}</p>}
            <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void remove()}>{t("gapx.delete")}</button>
          </>}
          <div className="campus-sheet-foot"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={close}>{t("gapx.close")}</button></div>
        </>}
      </div>
    </AccessibleDialog>
  </>;
}
