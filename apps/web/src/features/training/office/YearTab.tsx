"use client";

// Tab 2: the school year (week numbering from the first Monday), its terms, the weeks with the days off, and "Trình Ban
// giám hiệu". A draft can be corrected, down to dropping a term or the whole year entered by mistake; an approved plan is
// taken back to a draft with a reason first. Days off come from the term's day notes (the API takes no days-off field on a
// write). The forms open one at a time; the plan is what the page shows.
import React, { useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { DateInput } from "@/components/shared/DateInput";
import {
  PERIOD_SET_LABEL, TERM_CODE_LABEL, TERM_STATUS_LABEL, YEAR_STATUS_LABEL, trainingApi, yearText, viDate, viDateTime,
  type TermCode, type TrainingTerm, type TrainingYear,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { WeekStrip, useTermsDaysOff } from "../WeekStrip";
import { changedOnly, NOTE_MIN, shortTerm, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm } from "@/components/shared/fields";

const TERM_WEEKS: Record<TermCode, { teaching: number; exam: number }> = { HK1: { teaching: 15, exam: 3 }, HK2: { teaching: 15, exam: 3 }, HK3: { teaching: 5, exam: 1 } };
export const YEAR_TONE = { DRAFT: "neutral", SUBMITTED: "warning", APPROVED: "success" } as const;
export const TERM_TONE = { PLANNING: "neutral", PUBLISHED: undefined, FINALIZED: "success" } as const;

export function YearTab({ year, terms, reload, onYearCreated, onYearDeleted }: OfficeContext) {
  const write = useTrainingWrite();
  // The open form: the year's own, the reason for adjusting it, a new term, or the term with this id.
  const [open, setOpen] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const calendar = useTermsDaysOff(terms);
  const editable = year?.status === "DRAFT";
  // A refusal stands by the form it answers.
  const inTerms = open === "term" || terms.some(t => t.id === open);
  const show = (form: string | null) => { write.clear(); setOpen(form); };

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
  const amend = async () => {
    const done = await write.run(trainingApi.amendYear(year.id, reason.trim()), {
      title: "Điều chỉnh kế hoạch đã duyệt?", confirmLabel: "Điều chỉnh kế hoạch",
      details: [{ label: "Năm học", value: yearText(year.code) }, { label: "Lý do", value: reason.trim() }],
    });
    if (done) { setReason(""); show(null); reload(); }
  };
  const removeYear = async () => {
    const done = await write.run(trainingApi.deleteYear(year.id), {
      title: `Bỏ kế hoạch năm học ${yearText(year.code)}?`, confirmLabel: "Bỏ kế hoạch", destructive: true,
    });
    if (done) onYearDeleted?.(year.id);
  };
  const removeTerm = async (term: TrainingTerm) => {
    const done = await write.run(trainingApi.deleteTerm(term.id), {
      title: `Bỏ ${shortTerm(term.name)} khỏi kế hoạch?`, confirmLabel: "Bỏ học kỳ", destructive: true,
      details: [{ label: "Thời gian", value: `${viDate(term.starts_on)} – ${viDate(term.ends_on)}` }],
    });
    if (done) reload();
  };

  return (
    <>
      <section className="campus-panel" aria-label="Kế hoạch năm học">
        <div className="campus-panel-head">
          <h2>{year.name || year.code}</h2>
          <span className="campus-pill" data-tone={YEAR_TONE[year.status]}>{YEAR_STATUS_LABEL[year.status]}</span>
          {editable && !open && <div className="tr-row-actions">
            <button type="button" className="campus-text-button" onClick={() => show("edit")}><Pencil size={18} aria-hidden="true" />Sửa</button>
            {terms.length === 0 && !year.amends_id && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={removeYear}><Trash2 size={18} aria-hidden="true" />Bỏ kế hoạch</button>}
          </div>}
          {year.status === "APPROVED" && !open && <button type="button" className="campus-text-button" onClick={() => show("amend")}><Pencil size={18} aria-hidden="true" />Điều chỉnh kế hoạch</button>}
        </div>
        <p className="campus-note">
          Bắt đầu {viDate(year.starts_on)}, tuần 1 tính từ thứ Hai {viDate(year.week1_monday)}.
          {year.submitted_at && ` Trình lúc ${viDateTime(year.submitted_at)}.`}
          {year.decided_at && ` ${{ APPROVED: "Ban Giám hiệu duyệt", DRAFT: "Ban Giám hiệu trả lại", SUBMITTED: "Lần trước trả lại" }[year.status]} lúc ${viDateTime(year.decided_at)}.`}
        </p>
        {year.decision_note && <p className="campus-quote"><strong>{!year.decided_at ? "Lý do điều chỉnh:" : year.status === "SUBMITTED" ? "Ban Giám hiệu ghi ở lần trước:" : "Ban Giám hiệu ghi:"}</strong> {year.decision_note}</p>}
        {!inTerms && <WriteOutcome error={write.error} findings={write.findings} />}
        {open === "edit" && <YearForm key={year.id} year={year} write={write} onClose={() => show(null)} onDone={() => { show(null); reload(); }} />}
        {open === "amend" && (
          <CheckedForm label="Điều chỉnh kế hoạch" title="Điều chỉnh kế hoạch đã duyệt" submit="Điều chỉnh kế hoạch" busy={write.busy} onSubmit={amend} onClose={() => show(null)}
            note="Kế hoạch trở về bản nháp để sửa, rồi phải trình Ban Giám hiệu duyệt lại. Lớp, lịch và đăng ký đã có giữ nguyên.">
            <Field label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Ban Giám hiệu đọc lý do này khi duyệt lại." wide><textarea required data-min={NOTE_MIN} rows={2} value={reason} onChange={e => setReason(e.target.value)} /></Field>
          </CheckedForm>
        )}
        <WeekStrip year={{ week1_monday: year.week1_monday }} terms={terms} daysOff={calendar.days} undeclared={calendar.undeclared} />
        {editable && !open && terms.length > 0 && (
          <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={submit}>Trình Ban Giám hiệu</button></div>
        )}
      </section>
      <section className="campus-panel" aria-label="Học kỳ">
        <div className="campus-panel-head">
          <h2>Học kỳ</h2>
          {editable && open !== "term" && terms.length > 0 && <button type="button" className="campus-text-button" onClick={() => show("term")}><Plus size={18} aria-hidden="true" />Thêm học kỳ</button>}
        </div>
        {open === "term" && <WriteOutcome error={write.error} findings={write.findings} />}
        {open === "term" && <TermForm yearId={year.id} yearCode={year.code} term={null} write={write} onClose={() => show(null)} onDone={() => { show(null); reload(); }} />}
        {terms.length === 0 ? open !== "term" && (
          <div className="campus-empty-state" data-testid="empty">
            <p>{editable ? "Năm học chưa có học kỳ. Thêm ít nhất một học kỳ rồi trình Ban Giám hiệu." : "Năm học chưa có học kỳ."}</p>
            {editable && <button type="button" className="fluent-btn-primary" onClick={() => show("term")}>Thêm học kỳ</button>}
          </div>
        ) : (
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Học kỳ</th><th scope="col">Thời gian</th><th scope="col">Tuần học</th><th scope="col">Tuần thi</th><th scope="col">Giờ học</th><th scope="col">Trạng thái</th>{editable && <th scope="col"><span className="sr-only">Thao tác</span></th>}</tr></thead>
            <tbody>{terms.map(t => <React.Fragment key={t.id}>
              <tr data-open={open === t.id ? "" : undefined}>
                <th scope="row">{shortTerm(t.name || t.code)}{t.kind === "SUMMER" && <small>Học kỳ phụ</small>}</th>
                <td data-label="Thời gian">{viDate(t.starts_on)} – {viDate(t.ends_on)}</td>
                <td data-label="Tuần học">{t.teaching_weeks} tuần{t.first_week ? <small>Tuần {t.first_week}–{t.first_week + t.teaching_weeks - 1}</small> : null}</td>
                <td data-label="Tuần thi">{t.exam_weeks} tuần</td>
                <td data-label="Giờ học">{PERIOD_SET_LABEL[t.period_set] ?? "Bộ tiết riêng"}</td>
                <td data-label="Trạng thái"><span className="campus-pill" data-tone={TERM_TONE[t.status]}>{TERM_STATUS_LABEL[t.status]}</span></td>
                {editable && <td>{t.status === "PLANNING" && open !== t.id && (
                  <div className="tr-row-actions">
                    <button type="button" className="campus-text-button" disabled={write.busy} onClick={() => show(t.id)}>Sửa<span className="sr-only"> {t.name}</span></button>
                    <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void removeTerm(t)}>Bỏ<span className="sr-only"> {t.name}</span></button>
                  </div>
                )}</td>}
              </tr>
              {editable && open === t.id && (
                <tr className="tr-form-row"><td colSpan={7}><WriteOutcome error={write.error} findings={write.findings} /><TermForm yearId={year.id} yearCode={year.code} term={t} write={write} onClose={() => show(null)} onDone={() => { show(null); reload(); }} /></td></tr>
              )}
            </React.Fragment>)}</tbody>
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
        <input required pattern="\d{4}-\d{4}" data-hint="viết 2027-2028" value={form.code} disabled={!!year} inputMode="numeric" onChange={e => {
          // The page writes a year as 2027–2028, so a code typed or pasted that way is the same code.
          const code = e.target.value.replace(/[–—]/g, "-"), named = !form.name || form.name === yearName(form.code);
          setForm({ ...form, code, name: named ? yearName(code) : form.name });
        }} /></Field>
      <Field label="Tên"><input required maxLength={200} value={form.name} placeholder="Kế hoạch năm học 2027–2028" onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label="Thứ Hai của tuần 1"><DateInput required value={form.week1_monday} onChange={e => setForm({ ...form, week1_monday: e.target.value,
        starts_on: !form.starts_on || form.starts_on === form.week1_monday ? e.target.value : form.starts_on })} /></Field>
      <Field label="Ngày bắt đầu năm học" hint="Một ngày trong tuần 1."><DateInput required value={form.starts_on} onChange={e => setForm({ ...form, starts_on: e.target.value })} /></Field>
    </CheckedForm>
  );
}

function TermForm({ yearId, yearCode, term: saved, write, onDone, onClose }: { yearId: string; yearCode: string; term: TrainingTerm | null; write: Write; onDone: () => void; onClose: () => void }) {
  // Students choose among the terms of several years, so the name carries its year.
  const nameOf = (code: TermCode) => `${TERM_CODE_LABEL[code]} năm học ${yearText(yearCode)}`;
  const { code, ...before } = saved ? { code: saved.code as TermCode, name: saved.name, starts_on: saved.starts_on, teaching_weeks: saved.teaching_weeks, exam_weeks: saved.exam_weeks, period_set: saved.period_set }
    : { code: "HK1" as TermCode, name: nameOf("HK1"), starts_on: "", teaching_weeks: 15, exam_weeks: 3, period_set: "HUCE_15" };
  const [term, setTerm] = useState({ code, ...before });
  const summer = term.code === "HK3";
  const save = async () => {
    const { code: chosen, ...rest } = { ...term, name: term.name.trim() };
    const done = await write.run(saved ? trainingApi.updateTerm(saved.id, changedOnly(before, rest)) : trainingApi.createTerm(yearId, { code: chosen, ...rest }), {
      title: saved ? "Lưu học kỳ?" : "Thêm học kỳ?", confirmLabel: saved ? "Lưu học kỳ" : "Thêm",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Bắt đầu", value: viDate(term.starts_on) },
        { label: "Số tuần", value: `${term.teaching_weeks} tuần học, ${term.exam_weeks} tuần thi` }],
    });
    if (done) onDone();
  };
  return (
    <CheckedForm label={saved ? "Sửa học kỳ" : "Thêm học kỳ"} title={saved ? `Sửa ${shortTerm(saved.name)}` : "Thêm học kỳ"} submit={saved ? "Lưu học kỳ" : "Thêm học kỳ"} busy={write.busy} onSubmit={save} onClose={onClose}>
      <Field label="Học kỳ" hint={saved ? "Nhập nhầm học kỳ thì bỏ học kỳ này rồi thêm lại." : undefined}><select value={term.code} disabled={!!saved} onChange={e => {
        const code = e.target.value as TermCode;
        setTerm({ ...term, code, name: nameOf(code), teaching_weeks: TERM_WEEKS[code].teaching, exam_weeks: TERM_WEEKS[code].exam });
      }}>{(Object.keys(TERM_CODE_LABEL) as TermCode[]).map(c => <option key={c} value={c}>{TERM_CODE_LABEL[c]}</option>)}</select></Field>
      <Field label="Tên"><input required maxLength={120} value={term.name} onChange={e => setTerm({ ...term, name: e.target.value })} /></Field>
      <Field label="Ngày bắt đầu" hint="Phải là thứ Hai."><DateInput required value={term.starts_on} onChange={e => setTerm({ ...term, starts_on: e.target.value })} /></Field>
      <Field label="Giờ học" hint={term.period_set === "HUCE_15" ? "Tiết 3 và tiết 9 dài 40 phút, tiết 11 dài 45 phút, các tiết khác 50 phút (Sổ tay sinh viên 2026–2027, tr. 30)." : undefined}>
        <select value={term.period_set} onChange={e => setTerm({ ...term, period_set: e.target.value })}>
          {Object.entries(PERIOD_SET_LABEL).map(([code, label]) => <option key={code} value={code}>{label}</option>)}</select></Field>
      <Field label="Số tuần học" hint={`Ít nhất ${summer ? 5 : 15} tuần (Điều 6.2).`}><input type="number" required min={1} max={30} value={term.teaching_weeks || ""} onChange={e => setTerm({ ...term, teaching_weeks: Number(e.target.value) })} /></Field>
      <Field label="Số tuần thi" hint={`Ít nhất ${summer ? 1 : 3} tuần (Điều 6.2).`}><input type="number" required min={1} max={30} value={term.exam_weeks || ""} onChange={e => setTerm({ ...term, exam_weeks: Number(e.target.value) })} /></Field>
    </CheckedForm>
  );
}
