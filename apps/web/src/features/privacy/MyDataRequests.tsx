"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AlertTriangle, CheckCircle2, Download } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { useLanguage, useT, type MessageKey } from "@/lib/i18n";
import { problemMessage } from "@/lib/campus-ops-api";
import { privacyApi, type MyPrivacyRequest, type PrivacyRequestStatus, type PrivacyRequestType } from "@/lib/privacy-api";

const KIND: Record<PrivacyRequestType, MessageKey> = { EXPORT: "privx.kindExport", CORRECTION: "privx.kindCorrection", DELETION: "privx.kindDeletion" };
const STATUS: Record<PrivacyRequestStatus, { label: MessageKey; tone: string }> = {
  RECEIVED: { label: "privx.stReceived", tone: "info" }, UNDER_REVIEW: { label: "privx.stReview", tone: "info" },
  COMPLETED: { label: "privx.stCompleted", tone: "success" }, REJECTED: { label: "privx.stRejected", tone: "danger" },
  CANCELLED: { label: "privx.stCancelled", tone: "neutral" },
};

/** A copy of one's own data at once, and the two things a person has to decide: a correction or a deletion. */
export function MyDataRequests() {
  const t = useT();
  const { language } = useLanguage();
  const ask = useConfirm();
  const [items, setItems] = useState<MyPrivacyRequest[] | null>(null);
  const [kind, setKind] = useState<"CORRECTION" | "DELETION">("CORRECTION");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const pending = useRef<{ what: string; id: string } | null>(null);

  const load = useCallback(async () => {
    try { setItems((await privacyApi.mine()).items); }
    catch (caught) { setItems(null); setError(problemMessage(caught, t("privx.reqLoadError"))); }
  }, [t]);
  useEffect(() => { void load(); }, [load]);
  // A notification links here ("/privacy#requests"); the list arrives after the page, so it is brought into view then.
  const arrived = useRef(false);
  useEffect(() => {
    if (!items || arrived.current) return;
    arrived.current = true;
    if (window.location.hash === "#requests") document.getElementById("requests")?.scrollIntoView();
  }, [items]);

  const day = (iso: string) => new Date(iso).toLocaleString(language === "vi" ? "vi-VN" : "en-GB", {
    timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

  const send = async (event: FormEvent) => {
    event.preventDefault();
    const words = text.trim();
    if (kind === "CORRECTION" && words.length < 8) { setError(t("privx.reqTooShort")); return; }
    if (kind === "DELETION" && !(await ask({ title: t("privx.delTitle"), description: t("privx.delBody"), confirmLabel: t("privx.reqSend"), cancelLabel: t("privx.back") }))) return;
    setBusy(true); setError(""); setNotice("");
    const what = `${kind}:${words}`;
    if (pending.current?.what !== what) pending.current = { what, id: privacyApi.newId() };
    try {
      await privacyApi.file(pending.current.id, kind, words);
      pending.current = null;
      setText(""); setNotice(t("privx.reqSent"));
      await load();
    } catch (caught) {
      setError(problemMessage(caught, t("privx.reqSendError")));
    } finally { setBusy(false); }
  };

  const cancel = async (item: MyPrivacyRequest) => {
    if (!(await ask({ title: t("privx.cancelTitle"), description: t("privx.cancelBody"), confirmLabel: t("privx.reqCancel"), cancelLabel: t("privx.back") }))) return;
    setBusy(true); setError(""); setNotice("");
    try { await privacyApi.cancel(item.request_id); setNotice(t("privx.reqCancelled")); }
    catch (caught) { setError(problemMessage(caught, t("privx.reqCancelError"))); }
    finally { setBusy(false); await load(); }
  };

  return (
      <section className="campus-panel" id="requests" aria-labelledby="privacy-requests">
        <h2 id="privacy-requests">{t("privx.reqTitle")}</h2>
        <p>{t("privx.reqBody")}</p>
        <form className="campus-form" onSubmit={(event) => void send(event)} noValidate>
          <div className="campus-field">
            <label htmlFor="privacy-kind">{t("privx.reqKind")}</label>
            <select id="privacy-kind" value={kind} onChange={(event) => { setKind(event.target.value as typeof kind); setError(""); }}>
              <option value="CORRECTION">{t("privx.kindCorrection")}</option>
              <option value="DELETION">{t("privx.kindDeletion")}</option>
            </select>
          </div>
          <div className="campus-field">
            <label htmlFor="privacy-text">{kind === "CORRECTION" ? t("privx.reqWhat") : t("privx.reqWhy")}</label>
            <textarea id="privacy-text" rows={3} maxLength={1000} value={text} onChange={(event) => { setText(event.target.value); setError(""); }} />
            <small>{kind === "CORRECTION" ? t("privx.reqWhatHint") : t("privx.reqWhyHint")}</small>
          </div>
          <div className="campus-form-foot"><button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? t("privx.reqSending") : t("privx.reqSend")}</button></div>
        </form>
        {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
        {error && <div role="alert" className="campus-alert" data-tone="danger"><AlertTriangle size={18} aria-hidden="true" /><p>{error}{" "}
          {!items && <button type="button" className="campus-text-button" onClick={() => { setError(""); void load(); }}>{t("privx.retry")}</button>}</p></div>}
        {items && items.length > 0 && (
          <ul className="campus-entries" aria-label={t("privx.reqList")}>
            {items.map((item) => (
              <li key={item.request_id} className="campus-entry">
                <div className="campus-entry-what">
                  <strong>{t(KIND[item.request_type])}</strong>
                  {(item.correction_summary || item.requester_note) && <span>{item.correction_summary || item.requester_note}</span>}
                  <small>{t("privx.reqAt", { d: day(item.received_at) })}</small>
                  {item.answer ? <span>{t("privx.reqAnswer", { a: item.answer })}</span> : item.next_action && <small>{item.next_action}</small>}
                </div>
                <div className="campus-entry-actions">
                  <span className="campus-pill" data-tone={STATUS[item.status]?.tone ?? "neutral"}>{t(STATUS[item.status]?.label ?? "privx.stReceived")}</span>
                  {item.status === "RECEIVED" && <button type="button" className="campus-text-button" disabled={busy} onClick={() => void cancel(item)}>{t("privx.reqCancel")}</button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
  );
}

/** One file with what the application keeps about the person who is signed in. */
export function DataCopy() {
  const t = useT();
  return (
    <section className="campus-panel" aria-labelledby="privacy-copy">
      <h2 id="privacy-copy">{t("privx.copyTitle")}</h2>
      <p>{t("privx.copyBody")}</p>
      <p><a className="fluent-btn-secondary" href={privacyApi.exportHref} download><Download size={18} aria-hidden="true" />{t("privx.copyButton")}</a></p>
    </section>
  );
}
