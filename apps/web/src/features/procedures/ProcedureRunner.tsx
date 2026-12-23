"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { OpenRequestNotice } from "../tickets/OpenRequestNotice";
import { proceduresApi, type ProcedureField, type ProcedureInfo, type ProcedurePreview, type ProcedureRun } from "../../lib/procedures-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";

const STEP_LABEL: Record<string, string> = {
  fill: "Điền thông tin", fix_or_ask: "Chưa đủ điều kiện", preview: "Sẵn sàng xem trước", confirm: "Xác nhận gửi", track: "Đã gửi", none: "Đã kết thúc",
};
const ORIGIN_NOTE = "Trợ lý điền từ câu của bạn — kiểm tra lại";
const INPUT = "fluent-input mt-1 w-full text-sm";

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

function announce() {
  try { window.dispatchEvent(new Event(PROCEDURES_CHANGED)); } catch { /* no window in some tests */ }
}

function FieldInput({ field, value, assistant, onChange }: { field: ProcedureField; value: unknown; assistant: boolean; onChange: (v: unknown) => void }) {
  const id = `proc-${field.key}`;
  const numeric = field.type === "integer" || field.type === "number";
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">{field.label}
        {field.required && <span aria-hidden="true" className="text-[var(--color-danger,#b91c1c)]"> *</span>}</label>
      {field.type === "enum" ? (
        <select id={id} className={INPUT} required={field.required} value={value === undefined ? "" : String(value)} onChange={e => onChange(e.target.value || undefined)}>
          <option value="">Chọn…</option>
          {field.values.map(v => <option key={v} value={v}>{field.value_labels?.[v] ?? v}</option>)}
        </select>
      ) : (
        <input id={id} className={INPUT} type={numeric ? "number" : field.type === "date" ? "date" : "text"} required={field.required}
          min={field.min ?? undefined} max={field.max ?? undefined}
          value={value === undefined ? "" : String(value)} onChange={e => onChange(e.target.value === "" ? undefined : e.target.value)} />
      )}
      {assistant && <small className="mt-1 block text-xs text-[var(--text-secondary)]">{ORIGIN_NOTE}</small>}
    </div>
  );
}

/** Opened without a procedure: list what can be done here instead of a dead end. */
function Picker({ items }: { items: ProcedureInfo[] }) {
  return (
    <section aria-labelledby="proc-pick" className="campus-card space-y-3">
      <h2 id="proc-pick" className="text-lg font-semibold">Chọn thủ tục cần làm</h2>
      <ul className="space-y-2">
        {items.map(p => (
          <li key={p.id}>
            <a className="block rounded-xl border border-[var(--border-color)] px-4 py-3 hover:bg-[var(--surface-subtle)]"
              href={`/services/procedures?procedure=${encodeURIComponent(p.id)}`}>
              <strong>{p.title}</strong>{p.description ? <span className="block text-sm text-[var(--text-secondary)]">{p.description}</span> : null}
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
  const [run, setRun] = useState<ProcedureRun | null>(null);
  const [info, setInfo] = useState<ProcedureInfo | null>(null);
  const [catalog, setCatalog] = useState<ProcedureInfo[] | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [assisted, setAssisted] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<ProcedurePreview | null>(null);
  const ask = useConfirm();
  const [error, setError] = useState<string | null>(null);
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
        const current = runId ? await proceduresApi.get(runId) : await proceduresApi.start(procedureId as string);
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
    setBusy(true); setError(null);
    try { await action(); announce(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };

  const save = () => act(async () => {
    if (!run || !info) return;
    const clean: Record<string, unknown> = {};
    for (const f of info.fields) if (values[f.key] !== undefined) clean[f.key] = f.type === "integer" || f.type === "number" ? Number(values[f.key]) : values[f.key];
    const next = await proceduresApi.putFields(run.id, clean, run.row_version, [...assisted].filter(k => k in clean));
    setRun(next); setAssisted(new Set()); setPreview(null);
    try { window.sessionStorage.removeItem(EXTRACTED_KEY(run.id)); } catch { /* storage is optional */ }
  });
  const showPreview = () => act(async () => { if (run) setPreview(await proceduresApi.preview(run.id)); });
  const confirm = async () => {
    if (!run || !preview) return;
    if (!(await ask({ title: "Gửi hồ sơ thủ tục?", description: "Hồ sơ được chuyển tới đơn vị xử lý; sau khi gửi bạn không sửa được nội dung nữa.",
      details: [{ label: "Thủ tục", value: info?.title ?? "" }], confirmLabel: "Gửi hồ sơ" }))) return;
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
    if (!(await ask({ title: "Hủy thủ tục?", description: "Các thông tin đã nhập trong lần làm này sẽ dừng lại, không gửi đi đâu.",
      details: [{ label: "Thủ tục", value: info?.title ?? "" }], confirmLabel: "Hủy thủ tục", cancelLabel: "Tiếp tục làm", destructive: true }))) return;
    await act(async () => { setRun(await proceduresApi.cancel(run.id)); });
  };

  if (error && !run) return <p role="alert">{error}</p>;
  if (catalog && !runId && !procedureId) return <Picker items={catalog} />;
  if (!run || !info) return <p role="status">Đang tải thủ tục…</p>;
  const editable = ["STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED"].includes(run.state);
  const labelOf = (key: string) => info.fields.find(f => f.key === key)?.label ?? key;

  return (
    <section aria-labelledby="proc-title" className="campus-card space-y-3">
      <h2 id="proc-title" className="text-lg font-semibold">{run.title}</h2>
      <p role="status" className="text-sm">Bước hiện tại: {STEP_LABEL[run.next_step] ?? run.next_step}</p>
      {run.state !== "SUBMITTED" && run.state !== "CANCELLED" && <OpenRequestNotice kind={run.service_kind} />}
      {error && <p role="alert">{error}</p>}
      {run.state === "BLOCKED" && (
        <div role="alert">
          <p>Theo quy định, bạn chưa đủ điều kiện để làm thủ tục này:</p>
          <ul className="list-disc pl-5">{run.blocked.map((b, i) => {
            const quote = b.source?.quote ?? b.quote;
            return <li key={b.check ?? i}>{b.message ?? b.text ?? b.path}{quote ? <blockquote className="text-sm italic">“{quote}”</blockquote> : null}</li>;
          })}</ul>
          <p>Bạn có thể sửa thông tin nếu nhập nhầm, hoặc hỏi phòng chức năng.</p>
        </div>
      )}
      {editable && (
        <form onSubmit={e => { e.preventDefault(); void save(); }} className="space-y-3">
          <p className="text-xs text-[var(--text-secondary)]">Ô có dấu * là bắt buộc.</p>
          {info.fields.map(f => <FieldInput key={f.key} field={f} value={values[f.key]} assistant={assisted.has(f.key)}
            onChange={v => { setValues(prev => ({ ...prev, [f.key]: v })); }} />)}
          <button type="submit" className="fluent-btn-primary" disabled={busy}>Lưu thông tin</button>
        </form>
      )}
      {run.missing.length > 0 && editable && <p>Còn thiếu: {run.missing.map(labelOf).join(", ")}. Điền rồi bấm “Lưu thông tin”.</p>}
      {(run.state === "READY_FOR_PREVIEW" || run.state === "PREVIEWED") && !preview && <button className="fluent-btn-primary" onClick={() => void showPreview()} disabled={busy}>Xem trước hồ sơ</button>}
      {preview && (
        <div aria-label="Xem trước hồ sơ" className="space-y-2">
          <h3 className="font-medium">{preview.ticket_preview.title}</h3>
          <pre className="whitespace-pre-wrap text-sm">{preview.ticket_preview.summary}</pre>
          <button className="fluent-btn-primary" onClick={() => void confirm()} disabled={busy}>Gửi hồ sơ</button>
        </div>
      )}
      {run.state === "SUBMITTED" && <p role="status">Đã gửi hồ sơ{run.ticket?.code ? ` (mã ${run.ticket.code})` : ""}. Theo dõi tại <a href="/tickets">Hồ sơ của tôi</a>.</p>}
      {run.state === "CANCELLED" && <p role="status">Đã hủy thủ tục này. <a href="/services/procedures">Chọn thủ tục khác</a></p>}
      {editable && <button className="fluent-btn-secondary" onClick={() => void cancel()} disabled={busy}>Hủy thủ tục</button>}
    </section>
  );
}
