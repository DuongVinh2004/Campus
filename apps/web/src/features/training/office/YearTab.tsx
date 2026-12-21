"use client";

// Tab 2: the school year (week numbering from the first Monday), its terms, the week strip with the days off, and
// "Trình Ban giám hiệu". Days off come from the term's day notes (the API takes no days-off field on a write).
import React, { useEffect, useState } from "react";
import {
  PERIOD_SET_LABEL, TERM_CODE_LABEL, TERM_STATUS_LABEL, YEAR_STATUS_LABEL, trainingApi, viDate, viDateTime,
  type TermCode, type TrainingTerm,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { WeekStrip, useTermsDaysOff } from "../WeekStrip";
import { useTrainingWrite, WriteOutcome } from "../shared";

const TERM_WEEKS: Record<TermCode, { teaching: number; exam: number }> = { HK1: { teaching: 15, exam: 3 }, HK2: { teaching: 15, exam: 3 }, HK3: { teaching: 5, exam: 1 } };

export function YearTab({ year, terms, reload, onYearCreated }: OfficeContext) {
  const write = useTrainingWrite();
  const editable = !year || year.status === "DRAFT";
  const [form, setForm] = useState({ code: "", name: "", starts_on: "", week1_monday: "" });
  const [term, setTerm] = useState({ code: "HK1" as TermCode, name: TERM_CODE_LABEL.HK1, starts_on: "", teaching_weeks: 15, exam_weeks: 3, period_set: "HUCE_15" });

  useEffect(() => {
    setForm(year ? { code: year.code, name: year.name ?? "", starts_on: year.starts_on, week1_monday: year.week1_monday }
      : { code: "", name: "", starts_on: "", week1_monday: "" });
  }, [year]);

  const saveYear = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = { name: form.name.trim(), starts_on: form.starts_on, week1_monday: form.week1_monday };
    const done = await write.run(year ? trainingApi.updateYear(year.id, body) : trainingApi.createYear({ code: form.code.trim(), ...body }), {
      title: year ? "Lưu kế hoạch năm học?" : "Tạo kế hoạch năm học?", confirmLabel: "Lưu",
      details: [{ label: "Năm học", value: form.code }, { label: "Thứ Hai của tuần 1", value: viDate(body.week1_monday) }],
    });
    if (done) {
      if (!year && onYearCreated) onYearCreated(done.id); else reload();
    }
  };

  const addTerm = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!year) return;
    const done = await write.run(trainingApi.createTerm(year.id, { ...term, name: term.name.trim() }), {
      title: "Thêm học kỳ?", confirmLabel: "Thêm",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Bắt đầu", value: viDate(term.starts_on) },
        { label: "Tuần học / tuần thi", value: `${term.teaching_weeks} / ${term.exam_weeks}` }],
    });
    if (done) { reload(); setTerm(t => ({ ...t, starts_on: "" })); }
  };

  const submit = async () => {
    if (!year) return;
    const done = await write.run(trainingApi.submitYear(year.id), {
      title: "Trình Ban giám hiệu duyệt kế hoạch năm học?", confirmLabel: "Trình duyệt",
      description: "Sau khi trình, kế hoạch không sửa được cho đến khi Ban giám hiệu duyệt hoặc trả lại.",
      details: [{ label: "Năm học", value: year.code }, { label: "Số học kỳ", value: String(terms.length) }],
    });
    if (done) reload();
  };

  const calendar = useTermsDaysOff(terms);
  const daysOff = terms.flatMap(t => {
    const listed = calendar.byTerm[t.id]?.items.map(i => ({ date: i.date, note: i.name, term: t.name }));
    return listed ?? Object.entries(t.day_notes ?? {}).map(([date, note]) => ({ date, note, term: t.name }));
  }).sort((a, b) => a.date.localeCompare(b.date));

  return (
    <div className="space-y-4">
      <WriteOutcome error={write.error} findings={write.findings} />
      {year && (
        <section className="campus-card space-y-2" aria-label="Tình trạng kế hoạch">
          <p className="text-sm"><strong>{year.name || year.code}</strong> · {YEAR_STATUS_LABEL[year.status]}
            {year.submitted_at && <> · trình lúc {viDateTime(year.submitted_at)}</>}
            {year.decided_at && <> · Ban giám hiệu quyết định lúc {viDateTime(year.decided_at)}</>}
            {year.decision_note && <span className="block">Ghi chú: {year.decision_note}</span>}</p>
          <WeekStrip year={{ week1_monday: year.week1_monday }} terms={terms} daysOff={calendar.days} />
          {daysOff.length > 0 && (
            <details className="text-sm"><summary>Ngày nghỉ trong các học kỳ ({daysOff.length})</summary>
              <ul>{daysOff.map(d => <li key={d.date}>{viDate(d.date)}: {d.note} ({d.term})</li>)}</ul></details>
          )}
          {year.status === "DRAFT" && (
            <button type="button" className="fluent-btn-primary" disabled={write.busy || !terms.length} onClick={submit}>Trình Ban giám hiệu</button>
          )}
          {year.status === "DRAFT" && !terms.length && <p className="text-xs">Thêm ít nhất một học kỳ trước khi trình.</p>}
        </section>
      )}
      <form className="campus-card grid gap-2 sm:grid-cols-4" onSubmit={saveYear} aria-label="Năm học">
        <h2 className="text-base font-semibold sm:col-span-4">{year ? "Sửa kế hoạch năm học" : "Tạo kế hoạch năm học"}</h2>
        <label className="text-sm">Mã năm học<input required pattern="\d{4}-\d{4}" value={form.code} disabled={!!year} placeholder="2026-2027"
          onChange={e => setForm({ ...form, code: e.target.value })} /></label>
        <label className="text-sm">Tên<input required value={form.name} disabled={!editable} placeholder="Kế hoạch năm học 2026–2027"
          onChange={e => setForm({ ...form, name: e.target.value })} /></label>
        <label className="text-sm">Thứ Hai của tuần 1<input type="date" required value={form.week1_monday} disabled={!editable}
          onChange={e => setForm({ ...form, week1_monday: e.target.value })} /></label>
        <label className="text-sm">Ngày bắt đầu năm học (trong tuần 1)<input type="date" required value={form.starts_on} disabled={!editable}
          onChange={e => setForm({ ...form, starts_on: e.target.value })} /></label>
        {editable ? <button type="submit" className="fluent-btn-primary sm:col-span-4 sm:w-max" disabled={write.busy}>{year ? "Lưu kế hoạch" : "Tạo năm học"}</button>
          : <p className="text-sm sm:col-span-4">Kế hoạch đã trình hoặc đã duyệt nên không sửa được.</p>}
      </form>
      {year && (
        <section className="campus-card space-y-2" aria-label="Học kỳ">
          <h2 className="text-base font-semibold">Học kỳ</h2>
          {terms.length === 0 ? <p className="text-sm" data-testid="empty">Năm học chưa có học kỳ.</p> : (
            <table className="campus-table w-full text-sm">
              <thead><tr><th>Học kỳ</th><th>Loại</th><th>Từ</th><th>Đến</th><th>Tuần học</th><th>Tuần thi</th><th>Bộ tiết</th><th>Trạng thái</th></tr></thead>
              <tbody>{terms.map((t: TrainingTerm) => (
                <tr key={t.id}><td>{t.name || t.code}</td><td>{t.kind === "MAIN" ? "Chính" : "Phụ"}</td><td>{viDate(t.starts_on)}</td><td>{viDate(t.ends_on)}</td>
                  <td>{t.teaching_weeks}{t.first_week ? ` (tuần ${t.first_week}–${t.first_week + t.teaching_weeks - 1})` : ""}</td><td>{t.exam_weeks}</td>
                  <td>{PERIOD_SET_LABEL[t.period_set] ?? t.period_set}</td><td>{TERM_STATUS_LABEL[t.status]}</td></tr>
              ))}</tbody>
            </table>
          )}
          {editable && (
            <form className="grid gap-2 sm:grid-cols-4" onSubmit={addTerm} aria-label="Thêm học kỳ">
              <label className="text-sm">Học kỳ<select value={term.code} onChange={e => {
                const code = e.target.value as TermCode;
                setTerm({ ...term, code, name: TERM_CODE_LABEL[code], teaching_weeks: TERM_WEEKS[code].teaching, exam_weeks: TERM_WEEKS[code].exam });
              }}>{(Object.keys(TERM_CODE_LABEL) as TermCode[]).map(c => <option key={c} value={c}>{TERM_CODE_LABEL[c]}</option>)}</select></label>
              <label className="text-sm">Tên<input required value={term.name} onChange={e => setTerm({ ...term, name: e.target.value })} /></label>
              <label className="text-sm">Bắt đầu (thứ Hai)<input type="date" required value={term.starts_on} onChange={e => setTerm({ ...term, starts_on: e.target.value })} /></label>
              <label className="text-sm">Bộ tiết<select value={term.period_set} onChange={e => setTerm({ ...term, period_set: e.target.value })}>
                {Object.entries(PERIOD_SET_LABEL).map(([code, label]) => <option key={code} value={code}>{label}</option>)}</select></label>
              <label className="text-sm">Số tuần học<input type="number" min={1} max={30} value={term.teaching_weeks} onChange={e => setTerm({ ...term, teaching_weeks: Number(e.target.value) })} /></label>
              <label className="text-sm">Số tuần thi<input type="number" min={1} max={30} value={term.exam_weeks} onChange={e => setTerm({ ...term, exam_weeks: Number(e.target.value) })} /></label>
              <p className="text-xs sm:col-span-2">Học kỳ chính cần ít nhất 15 tuần học và 3 tuần thi, học kỳ phụ 5 và 1 (TERM_WEEKS_TOO_FEW, Điều 6.2). Bộ 15 tiết: tiết 3 và tiết 9 dài 40 phút, tiết 11 dài 45 phút, các tiết khác 50 phút.</p>
              <button type="submit" className="fluent-btn-secondary sm:w-max" disabled={write.busy}>Thêm học kỳ</button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
