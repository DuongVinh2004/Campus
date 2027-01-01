"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { ArrowLeft, Check, ChevronRight, CircleCheck, CircleHelp, CircleMinus, HelpCircle, ListChecks, X } from "lucide-react";
import { ApiClientError } from "@/lib/api/client";
import { AsyncState } from "../../components/AsyncState";
import { Forbidden } from "../../components/Forbidden";
import { DateInput } from "../../components/shared/DateInput";
import { useOpened } from "../../lib/use-opened";
import { useShellRole } from "../../lib/shell-actor";
import { accountApi } from "../../lib/account-api";
import { policyApi, POLICY_PREFILL_KEY, type PolicyField, type PolicyForm, type PolicyResult, type PolicyTopic, type ProofNode } from "../../lib/policy-api";

/**
 * A rule's conclusion asked and answered in plain words. Most labels are statements themselves ("Không bị điểm F…", "Bị cảnh báo…", "Thuộc
 * diện…"): "không thuộc diện “Không bị…”" is a double negative and "thuộc diện “Thuộc diện…”" says it twice.
 */
export function plainRule(label: string, who: string) {
  const lower = label.charAt(0).toLowerCase() + label.slice(1);
  const denied = label.startsWith("Không "), state = denied ? label.slice("Không ".length) : /^(Bị|Đủ|Đạt|Được|Thuộc|Phải) /.test(label) ? lower : null;
  const yes = state ? `Có, ${who} ${state}` : `Có, ${who} thuộc diện này`, no = state ? `Không, ${who} không ${state}` : `Không, ${who} không thuộc diện này`;
  return { ask: state ? `có ${state} không?` : `có thuộc diện “${label}” không?`, holds: denied ? no : yes, fails: denied ? yes : no };
}
// The conclusion may be bad news ("Bị cảnh báo học tập"), so the verdict says whether it applies to the person
// instead of "Đạt điều kiện", which read as a success; for the same reason a "yes" is not drawn in green.
const outcomeText = (outcome: PolicyResult["outcome"], who: string, label: string) => ({
  SATISFIED: plainRule(label, who).holds, NOT_SATISFIED: plainRule(label, who).fails,
  UNDETERMINED: "Chưa đủ thông tin để kết luận",
})[outcome];
const OUTCOME_ICON = { SATISFIED: CircleCheck, NOT_SATISFIED: CircleMinus, UNDETERMINED: CircleHelp };
const UNIT_LABEL: Record<string, string> = {
  credit: "tín chỉ", point4: "thang điểm 4", point10: "thang điểm 10", period: "tiết", percent: "%", year: "năm", semester: "học kỳ", day: "ngày", vnd: "đồng",
};
/** "Điểm trung bình học kỳ (thang 4)" already says its unit. */
const labelWithUnit = (label: string, unit: string) => (unit && !label.endsWith(")") ? `${label} (${unit})` : label);
const VALUE_MARK: Record<string, { icon: typeof Check; word: string }> = {
  T: { icon: Check, word: "Đúng" }, F: { icon: X, word: "Không đúng" }, U: { icon: HelpCircle, word: "Chưa biết" },
};
const REASON_TEXT: Record<string, string> = {
  MISSING_INPUT: "Hãy điền thêm thông tin còn thiếu rồi kiểm tra lại.", NO_APPLICABLE_RULE: "Chưa có quy định áp dụng cho trường hợp này.",
  RULE_CONFLICT: "Có hai quy định cho kết quả khác nhau.", RULE_STALE: "Quy định đã đổi và đang chờ cập nhật.",
  EXCEPTION_CONFLICT: "Có hai ngoại lệ mâu thuẫn nhau.", DEFER_TO_STAFF: "Trường hợp này cần cán bộ xem xét.",
};

const message = (error: unknown) => (error instanceof Error ? error.message : "Không thực hiện được.");
/** "Điều 9 > Khoản 3" as people write it: "Điều 9, Khoản 3". */
const clause = (path: string) => path.replace(/\s*>\s*/g, ", ");
const decimal = (n: number) => String(n).replace(".", ",");
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function Proof({ node }: { node: ProofNode }) {
  const { icon: Mark, word } = VALUE_MARK[node.value];
  const group = node.kind !== "pred";
  const label = node.kind === "all" ? "Cần đủ tất cả các điều kiện sau" : node.kind === "any" ? "Cần một trong các điều kiện sau"
    : node.kind === "not" ? "Điều kiện sau không được xảy ra" : node.text ?? "";
  const [given, need] = label.split(" — ");
  return (
    <li data-value={node.value} data-group={group || undefined}>
      <div className="rule-line">
        <span className="rule-mark"><Mark size={15} strokeWidth={2.6} aria-hidden="true" /><span className="sr-only">{word}: </span></span>
        <div>
          <p>{given}</p>
          {need && <p>{sentence(need)}</p>}
          {node.source && (
            <details className="rule-source">
              <summary>Xem điều khoản: {clause(node.source.path)}</summary>
              <blockquote>{node.source.quote}</blockquote>
            </details>
          )}
        </div>
      </div>
      {node.children && node.children.length > 0 && <ul>{node.children.map(child => <Proof key={child.id} node={child} />)}</ul>}
    </li>
  );
}

function FieldInput({ field, value, onChange }: { field: PolicyField; value: unknown; onChange: (v: unknown) => void }) {
  const id = `pf-${field.var}`;
  const hint = [field.help, field.source.path ? `Theo ${clause(field.source.path)}` : ""].filter(Boolean).join(". ");
  const note = hint ? <small id={`${id}-hint`}>{hint}</small> : null;
  if (field.type === "boolean") {
    // A checkbox cannot say "chưa biết": unticked was sent as unknown while it reads as "không".
    return (
      <fieldset className="campus-field" aria-describedby={note ? `${id}-hint` : undefined}>
        <legend>{field.label}</legend>
        <div className="campus-options">
          {([["Có", true], ["Không", false], ["Chưa biết", undefined]] as const).map(([text, choice]) => (
            <label key={text}><input type="radio" name={id} checked={value === choice} onChange={() => onChange(choice)} />{text}</label>
          ))}
        </div>
        {note}
      </fieldset>
    );
  }
  const unit = field.unit ? UNIT_LABEL[field.unit] ?? field.unit : "";
  if (field.type === "number" || field.type === "integer") {
    return <NumberField id={id} field={field} unit={unit} value={value as number | undefined} onChange={onChange} note={note} />;
  }
  const props = { id, "aria-describedby": note ? `${id}-hint` : undefined };
  const text = value === undefined ? "" : String(value);
  const change = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange(e.target.value || undefined);
  return (
    <div className="campus-field">
      <label htmlFor={id}>{labelWithUnit(field.label, unit)}</label>
      {field.type === "enum" ? (
        <select {...props} value={text} onChange={change}>
          <option value="">Chưa biết</option>
          {field.values.map(v => <option key={v} value={v}>{sentence(field.value_labels?.[v] ?? v)}</option>)}
        </select>
      ) : field.type === "date" ? <DateInput {...props} value={text} onChange={change} />
        : <input {...props} type="text" value={text} placeholder="Để trống nếu chưa biết" onChange={change} />}
      {note}
    </div>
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

function NumberField({ id, field, unit, value, onChange, note }: {
  id: string; field: PolicyField; unit: string; value: number | undefined; onChange: (value: unknown) => void; note: React.ReactNode;
}) {
  const [text, setText] = useState(value === undefined ? "" : decimal(value));
  useEffect(() => {
    // A value set from outside (the slider, a filled profile) replaces what is typed unless it already means the same number.
    setText(current => (parseDecimal(current) === (value ?? null) ? current : value === undefined ? current : decimal(value)));
  }, [value]);
  const read = (raw: string) => {
    if (raw.trim() === "") return { problem: "" };
    const n = parseDecimal(raw, field.type === "integer");
    if (n === null) return { problem: field.type === "integer" ? "Nhập một số nguyên." : "Nhập một số, ví dụ 3,9." };
    if (field.min != null && n < field.min) return { problem: `Nhập số từ ${decimal(field.min)} trở lên.` };
    if (field.max != null && n > field.max) return { problem: `Nhập số từ ${decimal(field.min ?? 0)} đến ${decimal(field.max)}.` };
    // The answer shows rounded numbers: 3,99999 would read "4 — yêu cầu tối thiểu 4: Không đúng".
    const places = field.step && field.step < 1 ? Math.round(-Math.log10(field.step)) : 2;
    if (Math.abs(n - Number(n.toFixed(places))) > 1e-9) return { problem: `Nhập nhiều nhất ${places} chữ số sau dấu phẩy.` };
    return { problem: "", n };
  };
  const { problem } = read(text);
  return (
    <div className="campus-field">
      <label htmlFor={id}>{labelWithUnit(field.label, unit)}</label>
      <input id={id} type="text" inputMode="decimal" autoComplete="off" value={text} placeholder="Để trống nếu chưa biết"
        aria-invalid={problem ? true : undefined} aria-describedby={[problem && `${id}-problem`, note && `${id}-hint`].filter(Boolean).join(" ") || undefined}
        onChange={e => { setText(e.target.value); onChange(read(e.target.value).n); }} />
      {problem && <p id={`${id}-problem`} role="alert" className="campus-field-error">{problem}</p>}
      {note}
    </div>
  );
}

export function PolicySimulator() {
  // Lecturers and officers check a student they advise, so the page must not say "bạn" to them.
  const role = useShellRole();
  const who = !role || role === "student" ? "bạn" : "sinh viên";
  const [topics, setTopics] = useState<PolicyTopic[] | null>(null);
  const [topicsError, setTopicsError] = useState("");
  const [topicsDenied, setTopicsDenied] = useState(false);
  const [topic, setTopic] = useState<string | null>(null);
  const [form, setForm] = useState<PolicyForm | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [cohort, setCohort] = useState("");  // asked for only when a rule applies to some cohorts
  const own = useRef("");  // the cohort on the student's own account, filled in for them
  useEffect(() => {
    if (role !== "student") return;
    accountApi.profile().then(p => { const mine = p.place.find(x => x.key === "cohort")?.value.replace(/\D/g, "") ?? ""; own.current = mine; setCohort(was => was || mine); }).catch(() => undefined);
  }, [role]);
  const [result, setResult] = useState<PolicyResult | null>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [vary, setVary] = useState("");
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null);
  const formRef = useRef<HTMLFormElement | null>(null);
  const resultRef = useRef<HTMLElement | null>(null);
  const answered = Boolean(result);
  // Bring the form, and the first answer when it lands below the form, into view. Later answers replace it in place.
  useEffect(() => { formRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" }); }, [form]);
  useEffect(() => { if (answered) resultRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" }); }, [answered]);

  const loadTopics = useCallback(() => {
    setTopicsError("");
    policyApi.topics().then(r => setTopics(r.topics)).catch(e => { setTopicsError(message(e)); setTopicsDenied(e instanceof ApiClientError && e.problem?.status === 403); });
  }, []);
  useEffect(loadTopics, [loadTopics]);

  const address = useOpened("topic", id => { if (!id) close(); else if (id !== topic) open(id); });
  // What was filled in for a condition is there again when that condition is opened again, as long as the page is.
  const filled = useRef<Record<string, { values: Record<string, unknown>; cohort: string }>>({});
  useEffect(() => { if (topic) filled.current[topic] = { values, cohort }; }, [topic, values, cohort]);
  const open = useCallback((next: string, prefill?: Record<string, unknown>) => {
    const was = prefill ? { values: prefill, cohort: own.current } : filled.current[next] ?? { values: {}, cohort: own.current };
    setTopic(next); setForm(null); setResult(null); setValues(was.values); setVary(""); setCohort(was.cohort); setStale(false); setError("");
    address(next);
    policyApi.form(next).then(setForm).catch(e => setError(message(e)));
  }, [address]);
  const close = () => { setTopic(null); setForm(null); setResult(null); setError(""); address(null); };
  // Values the chat card found in the student's own sentence; they only pre-fill the form and are never evaluated until the student presses the button.
  useEffect(() => {
    let wanted: { topic?: string | null; values?: Record<string, unknown> } = { topic: new URLSearchParams(window.location.search).get("topic") };
    try {
      const raw = window.sessionStorage.getItem(POLICY_PREFILL_KEY);
      if (raw) { window.sessionStorage.removeItem(POLICY_PREFILL_KEY); wanted = JSON.parse(raw) as typeof wanted; }
    } catch { /* storage is optional */ }
    if (wanted.topic) open(wanted.topic, wanted.values);
  }, [open]);
  useEffect(() => () => { if (debounce.current) clearTimeout(debounce.current); }, []);

  const run = useCallback(async (inputs: Record<string, unknown>) => {
    if (!topic) return;
    if (debounce.current) clearTimeout(debounce.current);
    setBusy(true); setError("");
    try { setResult(await (cohort ? policyApi.evaluate(topic, inputs, cohort) : policyApi.evaluate(topic, inputs))); setStale(false); } catch (e) { setStale(true); setError(message(e)); } finally { setBusy(false); }
  }, [topic, cohort]);

  const change = (key: string, value: unknown) => {
    setValues(({ [key]: _old, ...rest }) => (value === undefined ? rest : { ...rest, [key]: value }));
    setStale(true);
  };
  const slide = (field: PolicyField, next: number) => {
    const inputs = { ...values, [field.var]: next };
    setValues(inputs);
    if (debounce.current) clearTimeout(debounce.current);
    debounce.current = setTimeout(() => { void run(inputs); }, 300);
  };

  if (!topic) {
    if (topicsDenied) return <Forbidden title="Bạn chưa được dùng trang này" />;
    if (topicsError) return <AsyncState status="error" errorMessage={topicsError} onRetry={loadTopics} />;
    if (!topics) return <AsyncState status="loading" loadingMessage="Đang tải các điều kiện…" />;
    if (!topics.length) return (
      <div className="campus-empty-state">
        <ListChecks aria-hidden="true" />
        <h2>Chưa có quy định nào để kiểm tra</h2>
        <p>Nhà trường chưa đưa quy định nào vào công cụ này. Trong lúc chờ, trợ lý vẫn trả lời câu hỏi về quy chế và dẫn đúng điều khoản.</p>
        <Link href="/chat" className="fluent-btn-secondary">Hỏi trợ lý về quy chế</Link>
      </div>
    );
    return (
      <section aria-label="Chọn điều kiện" className="campus-panel">
        <h2 className="rule-ask">{who === "bạn" ? "Bạn" : "Bạn đang"} muốn kiểm tra điều gì?</h2>
        <ul className="rule-topics">
          {topics.map(t => (
            <li key={t.topic}>
              <button type="button" onClick={() => open(t.topic)}>
                <span><strong>{t.label}</strong>{t.description && <small>{t.description}</small>}</span>
                <ChevronRight size={20} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  const numeric = (form?.fields ?? []).filter(f => f.type === "number" || f.type === "integer");
  const field = numeric.find(f => f.var === vary) ?? numeric[0];
  const Icon = result ? OUTCOME_ICON[result.outcome] : CircleHelp;
  const low = field?.min ?? 0, high = field?.max ?? 100;
  const at = field && typeof values[field.var] === "number" ? values[field.var] as number : undefined;

  return (
    <div className="rule">
      <button type="button" className="campus-text-button" onClick={close}><ArrowLeft size={18} aria-hidden="true" />Chọn điều kiện khác</button>
      {!form && !error && <AsyncState status="loading" loadingMessage="Đang mở biểu mẫu…" />}
      {!form && error && <AsyncState status="error" errorMessage={error} onRetry={() => open(topic, values)} />}
      {form && (
        <div className="rule-board">
          <form ref={formRef} className="campus-panel campus-form" onSubmit={e => {
            e.preventDefault();
            // A number that cannot be right is not "missing": its field says why, and nothing is concluded without it.
            const wrong = e.currentTarget.querySelector<HTMLElement>('[aria-invalid="true"]');
            if (wrong) wrong.focus(); else void run(values);
          }} aria-label={`Biểu mẫu: ${form.conclusion}`}>
            <div>
              <h2 className="rule-ask">{sentence(who)} {plainRule(form.conclusion, who).ask}</h2>
              <p>Điền những gì {who === "bạn" ? "bạn biết" : "có trong hồ sơ"}. Ô để trống được hiểu là chưa biết, hệ thống không đoán thay.</p>
            </div>
            {form.needs_cohort && (
              <div className="campus-field">
                <label htmlFor="rule-cohort">Khóa</label>
                <input id="rule-cohort" type="text" inputMode="numeric" maxLength={2} value={cohort} placeholder="Để trống nếu chưa biết" aria-describedby="rule-cohort-hint"
                  onChange={e => { setCohort(e.target.value.replace(/\D/g, "")); setStale(true); }} />
                <small id="rule-cohort-hint">Hai số của khóa, ví dụ 71. {form.cohorts ? `Quy định này áp dụng cho ${form.cohorts}.` : "Quy định này khác nhau theo khóa."}</small>
              </div>
            )}
            {form.fields.map(f => <FieldInput key={f.var} field={f} value={values[f.var]} onChange={v => change(f.var, v)} />)}
            {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
            <button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? "Đang kiểm tra…" : result ? "Kiểm tra lại" : "Kiểm tra"}</button>
          </form>
          {!result ? (
            <div className="rule-wait" aria-hidden="true"><ListChecks size={26} /><p>Kết quả và điều khoản căn cứ sẽ hiện ở đây.</p></div>
          ) : (
            <section ref={resultRef} className="campus-panel rule-result" aria-live="polite" aria-label="Kết quả kiểm tra">
              <div className="rule-verdict" data-outcome={result.outcome}>
                <Icon size={26} aria-hidden="true" />
                <div>
                  <h2 data-testid="policy-outcome">{outcomeText(result.outcome, who, result.conclusion?.label ?? form.conclusion)}</h2>
                  {result.conclusion && <p>Điều được kiểm tra: “{result.conclusion.label}”</p>}
                </div>
              </div>
              {stale && !busy && <div role="status" className="campus-alert" data-tone="warning"><p>Số liệu đã thay đổi. Bấm “Kiểm tra lại” để cập nhật kết quả.</p></div>}
              {result.outcome === "UNDETERMINED" && (
                <div className="rule-part">
                  {result.reason === "NO_APPLICABLE_RULE" && cohort && form.cohorts ? <p>Quy định đã nhập chỉ áp dụng cho {form.cohorts}, nên chưa kết luận được cho khóa {cohort}.</p>
                    : result.reason && REASON_TEXT[result.reason] && <p>{REASON_TEXT[result.reason]}</p>}
                  {result.missing.length > 0 && <p>Còn thiếu: <strong>{result.missing.map(m => m === "student.cohort" ? "Khóa" : form.fields.find(f => f.var === m)?.label ?? m).join("; ")}</strong>.</p>}
                  {result.refer_to && <p>Bạn có thể hỏi Phòng Đào tạo để được xác nhận.{who === "bạn" && <> <Link href="/tickets?kind=GENERAL_SUPPORT">Gửi câu hỏi cho cán bộ</Link></>}</p>}
                </div>
              )}
              {result.proof && (
                <div className="rule-part">
                  <h3>Từng điều kiện</h3>
                  <ul className="rule-proof" aria-label="Từng điều kiện và điều khoản căn cứ"><Proof node={result.proof} /></ul>
                </div>
              )}
              {result.thresholds.length > 0 && (
                <div className="rule-part">
                  <h3>Mức cần đạt</h3>
                  <ul className="rule-limits">{result.thresholds.map(t => <li key={`${t.var}-${t.direction}`}>{t.text}</li>)}</ul>
                </div>
              )}
              {field && (
                <div className="rule-part">
                  <h3>Thử với số khác</h3>
                  {numeric.length > 1 && (
                    <div className="campus-field">
                      <label htmlFor="rule-vary">Số liệu muốn đổi</label>
                      <select id="rule-vary" value={field.var} onChange={e => setVary(e.target.value)}>
                        {numeric.map(f => <option key={f.var} value={f.var}>{f.label}</option>)}
                      </select>
                    </div>
                  )}
                  <div className="rule-slide">
                    <p><span>{field.label}</span><output>{at === undefined ? "chưa biết" : `${decimal(at)}${field.unit === "percent" ? "%" : ""}`}</output></p>
                    <input type="range" aria-label={`Thanh trượt: ${field.label}`} aria-valuetext={at === undefined ? "chưa biết" : decimal(at)} min={low} max={high} step={field.step ?? 1}
                      value={at ?? low} onChange={e => slide(field, Number(e.target.value))} />
                    <p aria-hidden="true"><small>{decimal(low)}</small><small>{decimal(high)}</small></p>
                  </div>
                </div>
              )}
              <p className="campus-data-note">Kết quả tính theo quy chế đã công bố, không thay quyết định của nhà trường.</p>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
