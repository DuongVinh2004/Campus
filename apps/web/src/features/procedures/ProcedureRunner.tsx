"use client";

import Link from "@/components/shared/PageLink";
import { DoneMark } from "@/components/brand/DoneMark";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { OpenRequestNotice } from "../tickets/OpenRequestNotice";
import { caseFacts } from "../tickets/TicketDetailView";
import { proceduresApi, type ProcedureField, type ProcedureInfo, type ProcedurePreview, type ProcedureRun } from "../../lib/procedures-api";
import { ApiClientError } from "../../lib/api/client";
import { ArrowRight } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DateInput } from "@/components/shared/DateInput";
import { useT } from "@/lib/i18n";
import { useSaveOver } from "@/lib/one-key";

export const EXTRACTED_KEY = (runId: string) => `procedure-extracted:${runId}`;
/** Values read from a chat question, kept until the student opens that procedure from the assistant's own link. */
export const PENDING_KEY = (procedureId: string) => `procedure-pending:${procedureId}`;
/** Fired after a run changes state, so "Thủ tục của tôi" on the same page shows it without a reload. */
export const PROCEDURES_CHANGED = "campus247:procedures-changed";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Không thực hiện được.";
}

function readExtracted(runId: string): Record<string, unknown> {
  try { return JSON.parse(window.sessionStorage.getItem(EXTRACTED_KEY(runId)) ?? "{}"); } catch { return {}; }
}

/** The run started from the assistant's link takes over what the student already said in the chat. */
function claimPending(procedureId: string, runId: string) {
  try {
    const pending = window.sessionStorage.getItem(PENDING_KEY(procedureId));
    if (!pending) return;
    window.sessionStorage.removeItem(PENDING_KEY(procedureId));
    window.sessionStorage.setItem(EXTRACTED_KEY(runId), pending);
  } catch { /* storage is optional */ }
}

/** Whether a field is asked, by the answers so far (`only_if` of the playbook; the server decides again). */
const asked = (field: ProcedureField, values: Record<string, unknown>) => {
  const only = field.only_if;
  if (!only) return true;
  const said = values[only.field];
  if (said === undefined) return false;
  return only.op === "in" ? Array.isArray(only.value) && only.value.includes(said) : only.op === "!=" ? said !== only.value : said === only.value;
};

/** The fields a refused save names (`errors: [{ field, code }]`). */
function wrongFields(e: unknown): string[] {
  const errors: unknown[] = e instanceof ApiClientError ? e.problem.errors ?? [] : [];
  return errors.flatMap(x => typeof (x as { field?: unknown })?.field === "string" ? [(x as { field: string }).field] : []);
}

/** A run of this procedure that was opened and left empty: it is taken up again, so that looking in twice does not list two. */
async function untouchedRun(procedureId: string): Promise<ProcedureRun | null> {
  try { return (await proceduresApi.list()).items.find(r => r.procedure_id === procedureId && r.state === "STARTED" && Object.keys(r.fields).length === 0) ?? null; }
  catch { return null; }
}

function announce() {
  try { window.dispatchEvent(new Event(PROCEDURES_CHANGED)); } catch { /* no window in some tests */ }
}

function FieldInput({ field, value, assistant, wrong, onChange }: { field: ProcedureField; value: unknown; assistant: boolean; wrong: boolean; onChange: (v: unknown) => void }) {
  const t = useT();
  const id = `proc-${field.key}`;
  const numeric = field.type === "integer" || field.type === "number";
  const text = value === undefined ? "" : String(value);
  const range = numeric && field.min != null && field.max != null ? t("proc.range", { min: field.min, max: field.max }) : field.hint || null;
  const common = { id, required: field.required, "aria-invalid": wrong || undefined, "aria-describedby": assistant || range ? `${id}-hint` : undefined };
  return (
    <div className="campus-field">
      <label htmlFor={id}>{field.label}{!field.required && <small> {t("proc.optional")}</small>}</label>
      {field.type === "enum" ? (
        <select {...common} value={text} onChange={e => onChange(e.target.value || undefined)}>
          <option value="">{t("proc.choose")}</option>
          {field.values.map(v => <option key={v} value={v}>{field.value_labels?.[v] ?? v}</option>)}
        </select>
      ) : field.type === "date" ? (
        <DateInput {...common} value={text} onChange={e => onChange(e.target.value || undefined)} />
      ) : field.type === "text" ? (
        <textarea {...common} rows={4} minLength={field.min || undefined} maxLength={field.max || undefined} value={text} onChange={e => onChange(e.target.value === "" ? undefined : e.target.value)} />
      ) : (
        <input {...common} type={numeric ? "number" : "text"} inputMode={numeric ? "numeric" : undefined} min={field.min ?? undefined} max={field.max ?? undefined}
          value={text} onChange={e => onChange(e.target.value === "" ? undefined : e.target.value)} />
      )}
      {(assistant || range) && <small id={`${id}-hint`}>{assistant ? t("proc.assisted") : range}</small>}
    </div>
  );
}

/** Opened without a procedure: list what can be done here instead of a dead end. */
function Picker({ items }: { items: ProcedureInfo[] }) {
  const t = useT();
  return (
    <section aria-labelledby="proc-pick" className="campus-panel">
      <h2 id="proc-pick">{t("proc.pick")}</h2>
      <ul className="campus-choices">
        {items.map(p => (
          <li key={p.id}>
            <a href={`/services/procedures?procedure=${encodeURIComponent(p.id)}`}>
              <span><strong>{p.title}</strong>{p.description ? <small>{p.description}</small> : null}</span><ArrowRight size={18} aria-hidden="true" />
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Guides one procedure run: fill, preview, explicit confirm. The assistant never submits; only the confirm button does.
 *  `onRun` gets the id of a run this component started, so the page can put it in the address: a reload then resumes it
 *  instead of starting another run. */
export function ProcedureRunner({ runId, procedureId, onRun }: { runId?: string; procedureId?: string; onRun?: (id: string) => void }) {
  const t = useT();
  const [run, setRun] = useState<ProcedureRun | null>(null);
  const [info, setInfo] = useState<ProcedureInfo | null>(null);
  const [catalog, setCatalog] = useState<ProcedureInfo[] | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [assisted, setAssisted] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<ProcedurePreview | null>(null);
  const ask = useConfirm();
  const saveOver = useSaveOver<ProcedureRun>();
  const [error, setError] = useState<string | null>(null);
  const [wrong, setWrong] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const idempotency = useRef<string>("");

  const adopt = useCallback((next: ProcedureRun, catalogItems: ProcedureInfo[]) => {
    setRun(next);
    setInfo(catalogItems.find(p => p.id === next.procedure_id) ?? null);
    const fromRun = next.fields ?? {};
    const extracted = readExtracted(next.id);
    setValues({ ...extracted, ...fromRun });
    setAssisted(new Set(Object.keys(extracted).filter(k => !(k in fromRun))));
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const listed = await proceduresApi.catalog();
        if (!alive) return;
        setCatalog(listed.items);
        if (!runId && !procedureId) return;
        const current = runId ? await proceduresApi.get(runId) : await untouchedRun(procedureId as string) ?? await proceduresApi.start(procedureId as string);
        if (!alive) return;
        if (!runId) {
          claimPending(procedureId as string, current.id);
          // A reload of ?procedure= started another run each time; the address now names this run.
          if (onRun) onRun(current.id);
          else try { window.history.replaceState(null, "", `/services/procedures?run=${encodeURIComponent(current.id)}`); } catch { /* optional */ }
          announce();
        }
        adopt(current, listed.items);
      } catch (e) { if (alive) setError(message(e)); }
    })();
    return () => { alive = false; };
  }, [runId, procedureId, adopt]);  // eslint-disable-line react-hooks/exhaustive-deps -- onRun is a navigation callback

  const act = async (action: () => Promise<void>) => {
    setBusy(true); setError(null); setWrong([]);
    try { await action(); announce(); } catch (e) { setError(message(e)); setWrong(wrongFields(e)); } finally { setBusy(false); }
  };

  // One button carries the student on: it saves what was typed and, once nothing is missing, opens the preview.
  const next = () => act(async () => {
    if (!run || !info) return;
    const clean: Record<string, unknown> = {};
    for (const f of info.fields) if (values[f.key] === undefined || !asked(f, values)) { if (f.key in run.fields) clean[f.key] = null; }  // cleared: say so, or the old value would stay
      else clean[f.key] = f.type === "integer" || f.type === "number" ? Number(values[f.key]) : values[f.key];
    const read = [...assisted].filter(k => k in clean);
    const saved = await saveOver(run.id, [clean, read], before => proceduresApi.putFields(run.id, clean, (before ?? run).row_version, read));
    setRun(saved); setAssisted(new Set()); setPreview(null);
    try { window.sessionStorage.removeItem(EXTRACTED_KEY(run.id)); } catch { /* storage is optional */ }
    if (saved.state === "READY_FOR_PREVIEW" || saved.state === "PREVIEWED") setPreview(await proceduresApi.preview(saved.id));
  });
  const confirm = async () => {
    if (!run || !preview) return;
    if (!(await ask({ title: t("proc.sendAsk"), description: t("osw.12"),
      details: [{ label: t("proc.procedure"), value: info?.title ?? "" }], confirmLabel: t("osw.38") }))) return;
    await submitRun();
  };
  const submitRun = () => act(async () => {
    if (!run || !preview) return;
    if (!idempotency.current) idempotency.current = crypto.randomUUID();
    setRun(await proceduresApi.confirm(preview.preview_id, preview.confirmation_token, idempotency.current));
    setPreview(null);
  });
  const cancel = async () => {
    if (!run) return;
    if (!(await ask({ title: t("proc.stopAsk"), description: t("proc.stopNote"),
      details: [{ label: t("proc.procedure"), value: info?.title ?? "" }], confirmLabel: t("proc.stop"), cancelLabel: t("proc.keep"), destructive: true }))) return;
    await act(async () => {
      try { setRun(await proceduresApi.cancel(run.id)); }
      catch (refused) { if (refused instanceof ApiClientError && refused.status === 409) await proceduresApi.get(run.id).then(setRun, () => {}); throw refused; }
    });
  };

  if (error && !run) return <div role="alert" className="campus-panel campus-empty-state"><p>{error}</p><a className="fluent-btn-secondary" href="/services/procedures">{t("proc.other")}</a></div>;
  if (catalog && !runId && !procedureId) return <Picker items={catalog} />;
  if (!run || !info) return <div role="status" className="campus-panel case-placeholder"><span className="sr-only">{t("stx.5")}</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /><span className="campus-skeleton case-skeleton" data-tall aria-hidden="true" /></div>;
  const editable = ["STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED"].includes(run.state);
  const labelOf = (key: string) => info.fields.find(f => f.key === key)?.label ?? key;

  if (run.state === "SUBMITTED") return (
    <section className="campus-panel campus-done" role="status">
      <DoneMark size={64} />
      <h2>{run.ticket?.code ? t("proc.sentCode", { code: run.ticket.code }) : t("proc.sent")}</h2>
      <p>{t("proc.sentNote")}</p>
      <Link className="fluent-btn-primary" href={run.ticket?.id ? `/tickets?id=${encodeURIComponent(run.ticket.id)}` : "/tickets"}>{t("oswx.8")}</Link>
    </section>
  );
  if (!editable) return (
    <section className="campus-panel campus-empty-state" role="status">
      <h2>{run.title}</h2>
      <p>{t(run.state === "CANCELLED" ? "proc.cancelled" : "proc.expired")}</p>
      <a className="fluent-btn-primary" href="/services/procedures">{t("proc.other")}</a>
    </section>
  );

  return (
    <section aria-labelledby="proc-title" className="draft">
      <header>
        <h2 id="proc-title">{run.title}</h2>
        <ol className="campus-steps">
          <li aria-current={preview ? undefined : "step"} data-done={preview ? true : undefined}><span>1</span>{t("oswx.12")}</li>
          <li aria-current={preview ? "step" : undefined}><span>2</span>{t("oswx.13")}</li>
        </ol>
      </header>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {run.state === "BLOCKED" && (
        <div role="alert" className="campus-alert" data-tone="warning">
          <div>
            <strong>{t("proc.blocked")}</strong>
            <ul className="proc-blocked">{run.blocked.map((b, i) => {
              const quote = b.source?.quote ?? b.quote;
              return <li key={b.check ?? i}>{b.message ?? b.text ?? b.path}{quote ? <blockquote>“{quote}”</blockquote> : null}</li>;
            })}</ul>
            <p>{t("proc.blockedNote")}</p>
          </div>
        </div>
      )}
      <div className="campus-panel">
        {!preview && <OpenRequestNotice kind={run.service_kind} />}
        <form hidden={!!preview} onSubmit={e => { e.preventDefault(); void next(); }} className="campus-form">
          {info.fields.filter(f => asked(f, values)).map(f => <FieldInput key={f.key} field={f} value={values[f.key]} assistant={assisted.has(f.key)} wrong={wrong.includes(f.key)}
            onChange={v => { setValues(prev => ({ ...prev, [f.key]: v })); }} />)}
          {run.state !== "STARTED" && run.missing.length > 0 && <p className="draft-note">{t("proc.missing", { fields: run.missing.map(labelOf).join(", ") })}</p>}
          <div className="draft-foot">
            <button type="button" className="campus-text-button" data-tone="danger" onClick={() => void cancel()} disabled={busy}>{t("proc.stop")}</button>
            <button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? t("stx.5") : t("osw.21")}</button>
          </div>
        </form>
        {preview && (
          <section aria-label={t("osw.21")} className="campus-form">
            <h3>{t("osw.22")}</h3>
            <PreviewText title={preview.ticket_preview.title} summary={preview.ticket_preview.summary} />
            <p className="draft-note">{t("proc.previewNote")}</p>
            <div className="draft-foot">
              <button type="button" className="campus-text-button" disabled={busy} onClick={() => setPreview(null)}>{t("oswx.18")}</button>
              <button type="button" className="fluent-btn-primary" onClick={() => void confirm()} disabled={busy}>{t("osw.38")}</button>
            </div>
          </section>
        )}
      </div>
    </section>
  );
}

/** The case text as it will be sent: "Mục đích: …" lines as name and value, anything else as written. */
function PreviewText({ title, summary }: { title: string; summary: string }) {
  const { rows, text } = caseFacts({ title, summary, fields: {} });
  return <>
    <p className="proc-preview-title">{title}</p>
    {rows.length > 0 ? <dl className="campus-facts">{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl> : <p className="case-summary">{text}</p>}
  </>;
}
