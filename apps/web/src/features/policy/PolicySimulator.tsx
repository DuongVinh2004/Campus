"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { policyApi, POLICY_PREFILL_KEY, type PolicyField, type PolicyForm, type PolicyResult, type PolicyTopic, type ProofNode } from "../../lib/policy-api";

// The conclusion may be bad news ("Bị cảnh báo học tập"), so the verdict says whether it applies to the student
// instead of "Đạt điều kiện", which read as a success.
const OUTCOME_LABEL: Record<PolicyResult["outcome"], string> = {
  SATISFIED: "Có — trường hợp của bạn thuộc diện này", NOT_SATISFIED: "Không — trường hợp của bạn không thuộc diện này",
  UNDETERMINED: "Chưa đủ thông tin để kết luận",
};
const UNIT_LABEL: Record<string, string> = {
  credit: "tín chỉ", point4: "thang điểm 4", point10: "thang điểm 10", period: "tiết", percent: "%", year: "năm", semester: "học kỳ",
};
const INPUT = "fluent-input mt-1 w-full text-sm";
const VALUE_MARK: Record<string, { mark: string; word: string }> = {
  T: { mark: "✓", word: "đúng" }, F: { mark: "✗", word: "sai" }, U: { mark: "?", word: "chưa biết" },
};
const REASON_TEXT: Record<string, string> = {
  MISSING_INPUT: "Còn thiếu thông tin ở bên dưới.", NO_APPLICABLE_RULE: "Chưa có quy định áp dụng cho trường hợp này.",
  RULE_CONFLICT: "Có hai quy định cho kết quả khác nhau; hãy hỏi phòng chức năng.", RULE_STALE: "Quy định đã đổi, đang chờ cập nhật; hãy hỏi phòng chức năng.",
  EXCEPTION_CONFLICT: "Có hai ngoại lệ mâu thuẫn; hãy hỏi phòng chức năng.", DEFER_TO_STAFF: "Trường hợp này cần cán bộ xem xét.",
};

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Không thực hiện được.";
}

function Proof({ node }: { node: ProofNode }) {
  const mark = VALUE_MARK[node.value];
  const isGroup = node.kind !== "pred";
  const label = isGroup
    ? node.kind === "all" ? "Cần đủ tất cả các điều kiện sau" : node.kind === "any" ? "Cần một trong các điều kiện sau" : "Điều kiện sau không được xảy ra"
    : node.text ?? "";
  return (
    <li role="treeitem" aria-expanded={isGroup ? true : undefined}>
      <span aria-hidden="true">{mark.mark} </span>
      <span>{label}</span>
      <span className="sr-only"> ({mark.word})</span>
      {node.source && (
        <details>
          <summary>Xem điều khoản: {node.source.path}</summary>
          <blockquote>{node.source.quote}</blockquote>
        </details>
      )}
      {node.children && node.children.length > 0 && (
        <ul role="group">{node.children.map(child => <Proof key={child.id} node={child} />)}</ul>
      )}
    </li>
  );
}

function FieldInput({ field, value, onChange }: { field: PolicyField; value: unknown; onChange: (v: unknown) => void }) {
  const id = `pf-${field.var}`;
  const source = field.source.path ? <small className="mt-1 block text-xs text-[var(--text-secondary)]">Nguồn: {field.source.path}</small> : null;
  if (field.type === "boolean") {
    // A checkbox cannot say "chưa biết": unticked was sent as unknown while it reads as "không".
    return (
      <label htmlFor={id} className="block text-sm font-medium">{field.label}
        <select id={id} className={INPUT} value={value === true ? "yes" : value === false ? "no" : ""}
          onChange={e => onChange(e.target.value === "yes" ? true : e.target.value === "no" ? false : undefined)}>
          <option value="">Chưa biết</option>
          <option value="yes">Có</option>
          <option value="no">Không</option>
        </select>
        {source}
      </label>
    );
  }
  if (field.type === "enum") {
    return (
      <label htmlFor={id} className="block text-sm font-medium">{field.label}
        <select id={id} className={INPUT} value={(value as string) ?? ""} onChange={e => onChange(e.target.value || undefined)}>
          <option value="">Chưa biết</option>
          {field.values.map(v => <option key={v} value={v}>{field.value_labels?.[v] ?? v}</option>)}
        </select>
        {source}
      </label>
    );
  }
  const numeric = field.type === "number" || field.type === "integer";
  const unit = field.unit ? UNIT_LABEL[field.unit] ?? field.unit : "";
  if (numeric) return <NumberField id={id} field={field} unit={unit} value={value as number | undefined} onChange={onChange} source={source} />;
  return (
    <label htmlFor={id} className="block text-sm font-medium">{field.label}{unit ? ` (${unit})` : ""}
      <input id={id} className={INPUT} type="text" value={value === undefined ? "" : String(value)} placeholder="Để trống nếu chưa biết"
        onChange={e => onChange(e.target.value === "" ? undefined : e.target.value)} />
      {source}
    </label>
  );
}

/** Parses what people type for a score: "3,9" and "3.9" are the same number (a number input drops the comma in some locales). */
export function parseDecimal(text: string, integer = false): number | null {
  const clean = text.trim().replace(/\s/g, "").replace(",", ".");
  if (!/^-?\d+(\.\d+)?$/.test(clean)) return null;
  const n = Number(clean);
  if (integer && !Number.isInteger(n)) return null;
  return n;
}

function NumberField({ id, field, unit, value, onChange, source }: {
  id: string; field: PolicyField; unit: string; value: number | undefined; onChange: (value: unknown) => void; source: React.ReactNode;
}) {
  const [text, setText] = useState(value === undefined ? "" : String(value).replace(".", ","));
  useEffect(() => {
    // A value set from outside (a slider, a filled profile) replaces what is typed unless it already means the same number.
    setText(current => (parseDecimal(current) === (value ?? null) ? current : value === undefined ? "" : String(value).replace(".", ",")));
  }, [value]);
  const parsed = text.trim() === "" ? null : parseDecimal(text, field.type === "integer");
  const outOfRange = parsed !== null && ((field.min != null && parsed < field.min) || (field.max != null && parsed > field.max));
  const problem = text.trim() !== "" && parsed === null
    ? (field.type === "integer" ? "Nhập một số nguyên." : "Nhập một số, ví dụ 3,9 hoặc 3.9.")
    : outOfRange ? `Giá trị phải trong khoảng ${field.min ?? "…"} – ${field.max ?? "…"}.` : "";
  return (
    <label htmlFor={id} className="block text-sm font-medium">{field.label}{unit ? ` (${unit})` : ""}
      <input id={id} className={INPUT} type="text" inputMode="decimal" value={text} placeholder="Để trống nếu chưa biết"
        aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${id}-problem` : undefined}
        onChange={e => {
          const next = e.target.value;
          setText(next);
          const n = next.trim() === "" ? null : parseDecimal(next, field.type === "integer");
          if (next.trim() === "") onChange(undefined);
          else if (n !== null && !((field.min != null && n < field.min) || (field.max != null && n > field.max))) onChange(n);
          else onChange(undefined);
        }} />
      {problem && <span id={`${id}-problem`} role="alert" className="mt-1 block text-xs font-normal text-[var(--color-danger)]">{problem}</span>}
      {source}
    </label>
  );
}

export function PolicySimulator() {
  const [topics, setTopics] = useState<PolicyTopic[] | null>(null);
  const [topic, setTopic] = useState<string | null>(null);
  const [form, setForm] = useState<PolicyForm | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<PolicyResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [slider, setSlider] = useState<{ field: PolicyField; value: number } | null>(null);
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null);
  const formRef = useRef<HTMLFormElement | null>(null);
  const resultRef = useRef<HTMLElement | null>(null);
  // The form and the verdict render below the topic list: bring each into view when it appears.
  useEffect(() => { formRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); }, [form]);
  useEffect(() => { resultRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); }, [result]);

  useEffect(() => { policyApi.topics().then(r => setTopics(r.topics)).catch(e => setError(message(e))); }, []);
  // Values the chat card found in the student's own sentence; they only pre-fill the form and are never evaluated until the student presses the button.
  useEffect(() => {
    let prefill: { topic?: string; values?: Record<string, unknown> } | null = null;
    try {
      const raw = window.sessionStorage.getItem(POLICY_PREFILL_KEY);
      if (raw) { prefill = JSON.parse(raw); window.sessionStorage.removeItem(POLICY_PREFILL_KEY); }
    } catch { /* storage is optional */ }
    if (!prefill?.topic) return;
    const wanted = prefill;
    setTopic(wanted.topic as string); setError(null);
    policyApi.form(wanted.topic as string).then(f => { setForm(f); setValues(wanted.values ?? {}); }).catch(e => setError(message(e)));
  }, []);
  useEffect(() => () => { if (debounce.current) clearTimeout(debounce.current); }, []);

  const choose = useCallback((t: string) => {
    setTopic(t); setForm(null); setResult(null); setValues({}); setSlider(null); setError(null);
    policyApi.form(t).then(setForm).catch(e => setError(message(e)));
  }, []);

  const run = useCallback(async (inputs: Record<string, unknown>) => {
    if (!topic) return;
    setBusy(true); setError(null);
    try { setResult(await policyApi.evaluate(topic, inputs)); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }, [topic]);

  const pickSlider = (field: PolicyField) => {
    const current = typeof values[field.var] === "number" ? (values[field.var] as number) : (field.min ?? 0);
    setSlider({ field, value: current });
  };
  const moveSlider = (next: number) => {
    if (!slider) return;
    setSlider({ ...slider, value: next });
    const inputs = { ...values, [slider.field.var]: next };
    setValues(inputs);
    if (debounce.current) clearTimeout(debounce.current);
    debounce.current = setTimeout(() => { void run(inputs); }, 300);
  };

  const numericFields = (form?.fields ?? []).filter(f => f.type === "number" || f.type === "integer");

  return (
    <div className="space-y-4">
      {error && <p role="alert">{error}</p>}
      {!topics && !error && <p role="status">Đang tải các chủ đề…</p>}
      {topics && topics.length === 0 && <p>Chưa có quy định nào được mã hóa để mô phỏng.</p>}
      {topics && topics.length > 0 && (
        <section aria-label="Chọn chủ đề">
          <ul className="space-y-2">
            {topics.map(t => (
              <li key={t.topic}>
                <button aria-pressed={topic === t.topic} onClick={() => choose(t.topic)}
                  className="w-full rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] px-4 py-3 text-left text-sm leading-relaxed hover:bg-[var(--surface-subtle)] aria-pressed:border-[var(--color-primary)] aria-pressed:bg-[var(--color-primary-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]">
                  <strong>{t.label}</strong>{t.description ? <span> — {t.description}</span> : null}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {form && (
        <form ref={formRef} className="campus-card space-y-3" onSubmit={e => { e.preventDefault(); void run(values); }} aria-label={`Biểu mẫu: ${form.conclusion}`}>
          <h2 className="text-lg font-semibold">Bạn có thuộc diện «{form.conclusion}» không?</h2>
          <p className="text-sm">Nhập số liệu của bạn. Những ô để trống nghĩa là chưa biết; hệ thống sẽ không đoán thay bạn.</p>
          {form.fields.map(f => (
            <div key={f.var}><FieldInput field={f} value={values[f.var]} onChange={v => setValues(prev => {
              const next = { ...prev }; if (v === undefined) delete next[f.var]; else next[f.var] = v; return next; })} /></div>
          ))}
          <button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? "Đang kiểm tra…" : "Kiểm tra"}</button>
        </form>
      )}
      {result && (
        <section ref={resultRef} className="campus-card space-y-3" aria-live="polite" aria-label="Kết quả mô phỏng">
          {result.conclusion && <p className="text-sm text-[var(--text-secondary)]">Kết luận được kiểm: «{result.conclusion.label}»</p>}
          <h2 className="text-lg font-semibold" data-testid="policy-outcome">{OUTCOME_LABEL[result.outcome]}</h2>
          {result.reason && REASON_TEXT[result.reason] && result.outcome === "UNDETERMINED" && <p>{REASON_TEXT[result.reason]}</p>}
          {result.missing.length > 0 && (
            <p>Còn thiếu: {result.missing.map(m => form?.fields.find(f => f.var === m)?.label ?? m).join("; ")}.</p>
          )}
          {result.proof && (
            <div>
              <h3 className="font-medium">Từng điều kiện</h3>
              <p className="text-xs text-[var(--text-secondary)]">✓ đúng với số liệu của bạn · ✗ không đúng · ? chưa biết</p>
              <ul role="tree" aria-label="Chứng minh từng điều kiện"><Proof node={result.proof} /></ul>
            </div>
          )}
          {result.thresholds.length > 0 && (
            <div>
              <h3>Ngưỡng</h3>
              <ul>{result.thresholds.map(t => <li key={`${t.var}-${t.direction}`}>{t.text}</li>)}</ul>
            </div>
          )}
          {result.refer_to && (result.outcome === "UNDETERMINED") && <p>Bạn có thể hỏi phòng chức năng (Phòng Đào tạo) để được xác nhận.</p>}
          {numericFields.length > 0 && (
            <div>
              <h3>Nếu thay đổi</h3>
              <label>Chọn đại lượng
                <select className={INPUT} value={slider?.field.var ?? ""} onChange={e => { const f = numericFields.find(x => x.var === e.target.value); if (f) pickSlider(f); else setSlider(null); }}>
                  <option value="">—</option>
                  {numericFields.map(f => <option key={f.var} value={f.var}>{f.label}</option>)}
                </select>
              </label>
              {slider && (
                <div>
                  <input type="range" aria-label={`Thanh trượt: ${slider.field.label}`} min={slider.field.min ?? 0} max={slider.field.max ?? 100}
                    step={slider.field.step ?? 1} value={slider.value} onChange={e => moveSlider(Number(e.target.value))} />
                  <input type="text" inputMode="decimal" aria-label={`Giá trị: ${slider.field.label}`} key={slider.value}
                    defaultValue={String(slider.value).replace(".", ",")} className="w-24"
                    onBlur={e => { const n = parseDecimal(e.target.value); const lo = slider.field.min ?? 0, hi = slider.field.max ?? 100;
                      if (n !== null && n >= lo && n <= hi) moveSlider(n); else e.target.value = String(slider.value).replace(".", ","); }}
                    onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }} />
                </div>
              )}
            </div>
          )}
          <p><em>Kết quả mô phỏng theo quy chế đã phát hành, không thay quyết định của nhà trường.</em></p>
        </section>
      )}
    </div>
  );
}
