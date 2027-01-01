"use client";

// Cơ cấu điểm: what a course is marked on in one term, set by the head of department or the training office before marks are typed.
import React, { useEffect, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { SearchField } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";
import { gradesApi, type Component, type CourseScheme, type Schemes } from "@/lib/records-api";
import { Empty, Loading, LoadError, matches, NOTE_MIN, REASON_MAX, RecordOutcome, TermSelect, useLoad, useRecordWrite } from "./shared";

const MAX_PARTS = 8, SEARCH_FROM = 8, SHOWN = 40;

export function SchemePanel({ course, office }: { course?: string | null; office: boolean }) {
  const [termId, setTermId] = useState("");
  const [words, setWords] = useState(course ?? "");
  const [open, setOpen] = useState(course ?? "");
  const list = useLoad(`schemes:${termId}`, () => gradesApi.schemes(termId || undefined));
  // Where focus belongs after the person's own step: the form just opened, the button it was opened with, or the term select.
  const step = useRef<{ opened?: string; closed?: string; term?: boolean }>({});
  const shut = () => { step.current = { closed: open }; setOpen(""); };
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={"Chỉ trưởng bộ môn và Phòng Đào tạo đặt cơ cấu điểm."} onRetry={list.reload} />;
  const data = list.data;
  if (!data) return <Loading label="Đang tải cơ cấu điểm…" />;
  const rows = data.items.filter(item => item.course_code === open || matches(words, item.course_code, item.course_name)); // what is typed in the open form goes with its line
  const without = data.items.filter(item => !item.scheme).length;
  return (
    <section className="campus-panel rec-panel" aria-label="Cơ cấu điểm">
      <h2>{data.items.length === 0 ? "Chưa có học phần nào trong học kỳ này" : without ? `${without} học phần chưa có cơ cấu điểm` : "Mọi học phần đã có cơ cấu điểm"}</h2>
      <p className="campus-note">Tổng trọng số là 100%, bài thi kết thúc học phần từ 50% trở lên ({data.basis}). Cơ cấu áp dụng cho mọi lớp của học phần trong học kỳ.</p>
      <div className="tr-filters">
        <TermSelect terms={data.terms} value={data.term_id ?? ""} autoFocus={step.current.term} onChange={id => void leaveBy(() => { step.current = { term: true }; setTermId(id); setOpen(""); })} />
        {data.items.length >= SEARCH_FROM && <SearchField label="Tìm học phần" value={words} placeholder="Mã hoặc tên học phần" onChange={value => { step.current = {}; setWords(value); }} />}
      </div>
      {data.items.length > 0 && rows.length === 0 ? <Empty>Không có học phần nào khớp.</Empty> : (
        <ul className="campus-entries">{rows.filter((item, at) => at < SHOWN || item.course_code === open).map(item => (
          <li key={item.course_code} className="campus-entry">
            <div className="campus-entry-what"><strong>{item.course_name}</strong><span>{item.course_code} · {item.credits} tín chỉ · {item.sections.length} lớp</span>
              {item.scheme ? <span>{item.scheme.components.map(c => `${c.label} ${c.weight_pct}%`).join(", ")}{item.scheme.grading === "PASS" && " (đạt hoặc không đạt)"}</span> : <span className="campus-pill" data-tone="warning">Chưa có cơ cấu điểm</span>}</div>
            {open !== item.course_code && (item.has_marks && !office
              ? <small>Đã có điểm nên chỉ Phòng Đào tạo mở lại được.</small>
              : <button type="button" className="fluent-btn-secondary" autoFocus={step.current.closed === item.course_code} onClick={() => void leaveBy(() => { step.current = { opened: item.course_code }; setOpen(item.course_code); })}>{item.scheme ? "Sửa" : "Đặt cơ cấu"}<span className="sr-only">{item.scheme && " cơ cấu"} điểm của {item.course_name}</span></button>)}
            {open === item.course_code && !(item.has_marks && !office) && <div className="campus-entry-form"><SchemeForm key={data.term_id} item={item} data={data} focus={step.current.opened === item.course_code} onClose={shut} onDone={() => { shut(); list.reload(); }} /></div>}
          </li>
        ))}</ul>
      )}
      {rows.length > SHOWN && <p className="campus-note">Còn {rows.length - SHOWN} học phần. Tìm theo mã hoặc tên để thấy.</p>}
    </section>
  );
}

const newKey = (parts: Component[]) => { let n = 1; while (parts.some(p => p.key === `TP${n}`)) n += 1; return `TP${n}`; };

function SchemeForm({ item, data, focus, onClose, onDone }: { item: CourseScheme; data: Schemes; focus: boolean; onClose: () => void; onDone: () => void }) {
  const write = useRecordWrite();
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => { if (focus) form.current?.querySelector<HTMLElement>("input")?.focus(); }, [focus]);
  const start = item.scheme ?? data.sample;
  const [parts, setParts] = useState<Component[]>(start.components);
  const [grading, setGrading] = useState(start.grading);
  const [reason, setReason] = useState("");
  const set = (index: number, part: Partial<Component>) => { write.clear(); setParts(now => now.map((p, n) => n === index ? { ...p, ...part } : p)); };
  const total = parts.reduce((sum, p) => sum + (p.weight_pct || 0), 0);
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (await write.run(gradesApi.setScheme({ course_code: item.course_code, term_id: data.term_id!, grading, components: parts, ...(item.has_marks ? { reason: reason.trim() } : {}) }),
      { title: "Lưu cơ cấu điểm?", confirmLabel: "Lưu cơ cấu" })) onDone();
  };
  return (
    <form ref={form} className="rec-scheme" aria-label={`Cơ cấu điểm của ${item.course_name}`} onSubmit={event => void save(event)} noValidate>
      {!item.scheme && <p className="campus-note">Đang điền sẵn cơ cấu mẫu 40/60. Sửa lại cho đúng đề cương học phần.</p>}
      <ol>{parts.map((p, index) => (
        <li key={p.key}>
          <label className="campus-field"><span>Tên thành phần</span><input value={p.label} maxLength={60} onChange={event => set(index, { label: event.target.value })} /></label>
          <label className="campus-field"><span>Loại</span><select value={p.kind} onChange={event => set(index, { kind: event.target.value as Component["kind"], exam_form: event.target.value === "EXAM" ? "WRITTEN" : "" })}><option value="PROCESS">Quá trình</option><option value="EXAM">Thi kết thúc học phần</option></select></label>
          <label className="campus-field"><span>Trọng số (%)</span><input inputMode="numeric" maxLength={3} value={p.weight_pct || ""} onChange={event => set(index, { weight_pct: Number(event.target.value.replace(/\D/g, "")) })} /></label>
          {p.kind === "EXAM" && <label className="campus-field"><span>Hình thức thi</span><select value={p.exam_form} onChange={event => set(index, { exam_form: event.target.value })}>{Object.entries(data.exam_forms).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>}
          <label className="campus-check"><input type="checkbox" checked={p.online} onChange={event => set(index, { online: event.target.checked })} /><span>Đánh giá trực tuyến</span></label>
          {parts.length > 1 && <button type="button" className="campus-icon-btn" aria-label={`Bỏ thành phần ${p.label || index + 1}`} onClick={() => { write.clear(); setParts(now => now.filter((_, n) => n !== index)); }}><Trash2 size={18} aria-hidden="true" /></button>}
        </li>
      ))}</ol>
      <p className="rec-total" data-off={total !== 100 || undefined} aria-live="polite">Tổng trọng số: <strong>{total}%</strong>{total !== 100 && ", cần đủ 100%"}</p>
      {parts.length < MAX_PARTS && <button type="button" className="campus-text-button" onClick={() => setParts(now => [...now, { key: newKey(now), label: "", kind: "PROCESS", weight_pct: 0, exam_form: "", online: false }])}><Plus size={18} aria-hidden="true" />Thêm thành phần</button>}
      <label className="campus-check"><input type="checkbox" checked={grading === "PASS"} onChange={event => setGrading(event.target.checked ? "PASS" : "LETTER")} /><span>Học phần chỉ tính đạt hoặc không đạt</span></label>
      {item.has_marks && <label className="campus-field"><span>Lý do mở lại cơ cấu (ít nhất {NOTE_MIN} ký tự)</span><textarea rows={2} maxLength={REASON_MAX} value={reason} onChange={event => setReason(event.target.value)} /></label>}
      <RecordOutcome write={write} />
      <div className="campus-form-foot">
        <button type="submit" className="fluent-btn-primary" disabled={write.busy}>Lưu cơ cấu</button>
        <button type="button" className="fluent-btn-secondary" onClick={onClose}>Đóng</button>
      </div>
    </form>
  );
}
