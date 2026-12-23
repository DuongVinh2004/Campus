"use client";

// Tab 2: the school year (week numbering from the first Monday), its terms, the weeks with the days off, and "Trình Ban
// giám hiệu". Days off come from the term's day notes (the API takes no days-off field on a write). The forms open one at
// a time; the plan is what the page shows.
import React, { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { DateInput } from "@/components/shared/DateInput";
import {
  PERIOD_SET_LABEL, TERM_CODE_LABEL, TERM_STATUS_LABEL, YEAR_STATUS_LABEL, trainingApi, yearText, viDate, viDateTime,
  type TermCode, type TrainingYear,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { WeekStrip, useTermsDaysOff } from "../WeekStrip";
import { shortTerm, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm } from "@/components/shared/fields";

const TERM_WEEKS: Record<TermCode, { teaching: number; exam: number }> = { HK1: { teaching: 15, exam: 3 }, HK2: { teaching: 15, exam: 3 }, HK3: { teaching: 5, exam: 1 } };
export const YEAR_TONE = { DRAFT: "neutral", SUBMITTED: "warning", APPROVED: "success" } as const;
export const TERM_TONE = { PLANNING: "neutral", PUBLISHED: undefined, FINALIZED: "success" } as const;

export function YearTab({ year, terms, reload, onYearCreated }: OfficeContext) {
  const write = useTrainingWrite();
  const [open, setOpen] = useState<"edit" | "term" | null>(null);
  const calendar = useTermsDaysOff(terms);
  const editable = year?.status === "DRAFT";
  const show = (form: typeof open) => { write.clear(); setOpen(form); };

  if (!year) {
    return (
      <section className="campus-panel tr-narrow">
        <h2>Tạo năm học</h2>
        <WriteOutcome error={write.error} findings={write.findings} />
        <YearForm year={null} write={write} onDone={id => onYearCreated ? onYearCreated(id) : reload()} />
      </section>
    );
  }

  const submit = async () => {
    const done = await write.run(trainingApi.submitYear(year.id), {
      title: "Trình Ban Giám hiệu duyệt kế hoạch năm học?", confirmLabel: "Trình duyệt",
      description: "Sau khi trình, kế hoạch không sửa được cho đến khi Ban Giám hiệu duyệt hoặc trả lại.",
      details: [{ label: "Năm học", value: yearText(year.code) }, { label: "Số học kỳ", value: String(terms.length) }],
    });
    if (done) reload();
  };

  return (
    <>
      <section className="campus-panel" aria-label="Kế hoạch năm học">
        <div className="campus-panel-head">
          <h2>{year.name || year.code}</h2>
          <span className="campus-pill" data-tone={YEAR_TONE[year.status]}>{YEAR_STATUS_LABEL[year.status]}</span>
          {editable && !open && <button type="button" className="campus-text-button" onClick={() => show("edit")}><Pencil size={17} aria-hidden="true" />Sửa</button>}
        </div>
        <p className="campus-note">
          Bắt đầu {viDate(year.starts_on)}, tuần 1 tính từ thứ Hai {viDate(year.week1_monday)}.
          {year.submitted_at && ` Trình lúc ${viDateTime(year.submitted_at)}.`}
          {year.decided_at && ` ${{ APPROVED: "Ban Giám hiệu duyệt", DRAFT: "Ban Giám hiệu trả lại", SUBMITTED: "Lần trước trả lại" }[year.status]} lúc ${viDateTime(year.decided_at)}.`}
        </p>
        {year.decision_note && <p className="campus-quote"><strong>{year.status === "SUBMITTED" ? "Ban Giám hiệu ghi ở lần trước:" : "Ban Giám hiệu ghi:"}</strong> {year.decision_note}</p>}
        <WriteOutcome error={write.error} findings={write.findings} />
        {open === "edit" && <YearForm key={year.id} year={year} write={write} onClose={() => show(null)} onDone={() => { show(null); reload(); }} />}
        <WeekStrip year={{ week1_monday: year.week1_monday }} terms={terms} daysOff={calendar.days} />
        {editable && !open && terms.length > 0 && (
          <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={submit}>Trình Ban Giám hiệu</button></div>
        )}
      </section>
      <section className="campus-panel" aria-label="Học kỳ">
        <div className="campus-panel-head">
          <h2>Học kỳ</h2>
          {editable && open !== "term" && terms.length > 0 && <button type="button" className="campus-text-button" onClick={() => show("term")}><Plus size={18} aria-hidden="true" />Thêm học kỳ</button>}
        </div>
        {open === "term" && <TermForm yearId={year.id} yearCode={year.code} write={write} onClose={() => show(null)} onDone={() => { show(null); reload(); }} />}
        {terms.length === 0 ? open !== "term" && (
          <div className="campus-empty-state" data-testid="empty">
            <p>{editable ? "Năm học chưa có học kỳ. Thêm ít nhất một học kỳ rồi trình Ban Giám hiệu." : "Năm học chưa có học kỳ."}</p>
            {editable && <button type="button" className="fluent-btn-primary" onClick={() => show("term")}>Thêm học kỳ</button>}
          </div>
        ) : (
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Học kỳ</th><th scope="col">Thời gian</th><th scope="col">Tuần học</th><th scope="col">Tuần thi</th><th scope="col">Giờ học</th><th scope="col">Trạng thái</th></tr></thead>
            <tbody>{terms.map(t => (
              <tr key={t.id}>
                <th scope="row">{shortTerm(t.name || t.code)}{t.kind === "SUMMER" && <small>Học kỳ phụ</small>}</th>
                <td data-label="Thời gian">{viDate(t.starts_on)} – {viDate(t.ends_on)}</td>
                <td data-label="Tuần học">{t.teaching_weeks} tuần{t.first_week ? <small>Tuần {t.first_week}–{t.first_week + t.teaching_weeks - 1}</small> : null}</td>
                <td data-label="Tuần thi">{t.exam_weeks} tuần</td>
                <td data-label="Giờ học">{PERIOD_SET_LABEL[t.period_set] ?? "Bộ tiết riêng"}</td>
                <td data-label="Trạng thái"><span className="campus-pill" data-tone={TERM_TONE[t.status]}>{TERM_STATUS_LABEL[t.status]}</span></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </section>
    </>
  );
}

type Write = ReturnType<typeof useTrainingWrite>;

/** The usual name of a year, offered as soon as its code is complete. */
const yearName = (code: string) => /^\d{4}-\d{4}$/.test(code) ? `Kế hoạch năm học ${code.replace("-", "–")}` : "";

function YearForm({ year, write, onDone, onClose }: { year: TrainingYear | null; write: Write; onDone: (id: string) => void; onClose?: () => void }) {
  const [form, setForm] = useState({ code: year?.code ?? "", name: year?.name ?? "", starts_on: year?.starts_on ?? "", week1_monday: year?.week1_monday ?? "" });
  const save = async () => {
    const body = { name: form.name.trim(), starts_on: form.starts_on, week1_monday: form.week1_monday };
    const done = await write.run(year ? trainingApi.updateYear(year.id, body) : trainingApi.createYear({ code: form.code.trim(), ...body }), {
      title: year ? "Lưu kế hoạch năm học?" : "Tạo năm học?", confirmLabel: year ? "Lưu kế hoạch" : "Tạo năm học",
      details: [{ label: "Năm học", value: yearText(form.code) }, { label: "Tuần 1 từ thứ Hai", value: viDate(body.week1_monday) }],
    });
    if (done) onDone(done.id);
  };
  return (
    <CheckedForm label="Năm học" title={year ? "Sửa kế hoạch năm học" : undefined} submit={year ? "Lưu kế hoạch" : "Tạo năm học"} busy={write.busy} onSubmit={save} onClose={onClose}>
      <Field label="Mã năm học" hint={year ? "Mã không đổi được." : "Hai năm liền nhau, ví dụ 2027-2028."}>
        <input required pattern="\d{4}-\d{4}" value={form.code} disabled={!!year} inputMode="numeric" onChange={e => {
          const code = e.target.value, named = !form.name || form.name === yearName(form.code);
          setForm({ ...form, code, name: named ? yearName(code) : form.name });
        }} /></Field>
      <Field label="Tên"><input required value={form.name} placeholder="Kế hoạch năm học 2027–2028" onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label="Thứ Hai của tuần 1"><DateInput required value={form.week1_monday} onChange={e => setForm({ ...form, week1_monday: e.target.value,
        starts_on: !form.starts_on || form.starts_on === form.week1_monday ? e.target.value : form.starts_on })} /></Field>
      <Field label="Ngày bắt đầu năm học" hint="Một ngày trong tuần 1."><DateInput required value={form.starts_on} onChange={e => setForm({ ...form, starts_on: e.target.value })} /></Field>
    </CheckedForm>
  );
}

function TermForm({ yearId, yearCode, write, onDone, onClose }: { yearId: string; yearCode: string; write: Write; onDone: () => void; onClose: () => void }) {
  // Students choose among the terms of several years, so the name carries its year.
  const nameOf = (code: TermCode) => `${TERM_CODE_LABEL[code]} năm học ${yearText(yearCode)}`;
  const [term, setTerm] = useState({ code: "HK1" as TermCode, name: nameOf("HK1"), starts_on: "", teaching_weeks: 15, exam_weeks: 3, period_set: "HUCE_15" });
  const summer = term.code === "HK3";
  const add = async () => {
    const done = await write.run(trainingApi.createTerm(yearId, { ...term, name: term.name.trim() }), {
      title: "Thêm học kỳ?", confirmLabel: "Thêm",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Bắt đầu", value: viDate(term.starts_on) },
        { label: "Số tuần", value: `${term.teaching_weeks} tuần học, ${term.exam_weeks} tuần thi` }],
    });
    if (done) onDone();
  };
  return (
    <CheckedForm label="Thêm học kỳ" title="Thêm học kỳ" submit="Thêm học kỳ" busy={write.busy} onSubmit={add} onClose={onClose}>
      <Field label="Học kỳ"><select value={term.code} onChange={e => {
        const code = e.target.value as TermCode;
        setTerm({ ...term, code, name: nameOf(code), teaching_weeks: TERM_WEEKS[code].teaching, exam_weeks: TERM_WEEKS[code].exam });
      }}>{(Object.keys(TERM_CODE_LABEL) as TermCode[]).map(c => <option key={c} value={c}>{TERM_CODE_LABEL[c]}</option>)}</select></Field>
      <Field label="Tên"><input required value={term.name} onChange={e => setTerm({ ...term, name: e.target.value })} /></Field>
      <Field label="Ngày bắt đầu" hint="Phải là thứ Hai."><DateInput required value={term.starts_on} onChange={e => setTerm({ ...term, starts_on: e.target.value })} /></Field>
      <Field label="Giờ học" hint={term.period_set === "HUCE_15" ? "Tiết 3 và tiết 9 dài 40 phút, tiết 11 dài 45 phút, các tiết khác 50 phút (Sổ tay sinh viên 2026–2027, tr. 30)." : undefined}>
        <select value={term.period_set} onChange={e => setTerm({ ...term, period_set: e.target.value })}>
          {Object.entries(PERIOD_SET_LABEL).map(([code, label]) => <option key={code} value={code}>{label}</option>)}</select></Field>
      <Field label="Số tuần học" hint={`Ít nhất ${summer ? 5 : 15} tuần (Điều 6.2).`}><input type="number" required min={1} max={30} value={term.teaching_weeks || ""} onChange={e => setTerm({ ...term, teaching_weeks: Number(e.target.value) })} /></Field>
      <Field label="Số tuần thi" hint={`Ít nhất ${summer ? 1 : 3} tuần (Điều 6.2).`}><input type="number" required min={1} max={30} value={term.exam_weeks || ""} onChange={e => setTerm({ ...term, exam_weeks: Number(e.target.value) })} /></Field>
    </CheckedForm>
  );
}
