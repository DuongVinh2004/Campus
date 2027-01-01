"use client";

// Ban Giám hiệu, /training/approvals (plan section 7): the year plans waiting for approval, each with its terms, weeks
// and rule findings; "Duyệt" or "Trả lại" with a note of at least 8 characters (both required by the API); and the
// Rector's decisions: organising a summer term (Điều 6.2, needed before approval when the plan has one) and a special
// schedule for a section (Điều 6.4). The second is asked for while the office draws up a timetable, long after the plan was
// approved, so it has its own place under the plans. Nobody approves a plan they submitted unless they are the only
// approver. With nothing waiting, the plans in force are shown.
import React, { useId, useState } from "react";
import { CircleCheck } from "lucide-react";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { ROUND_KIND_LABEL, YEAR_STATUS_LABEL, termName, trainingApi, yearText, viDate, viDateTime, type TrainingTerm, type TrainingYear } from "@/lib/training-api";
import { WeekStrip, useTermsDaysOff } from "./WeekStrip";
import { FindingList, Forbidden, Loading, LoadError, NOTE_MIN, shortTerm, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";
import { Field, CheckedForm } from "@/components/shared/fields";

// UAM training.year_approve: the queue answers 403 to everyone else, so it is not asked.
const APPROVER_ROLES = ["ACADEMIC_BOARD", "SYSTEM_ADMIN"];

export function TrainingApprovals() {
  const gate = roleGate(useShellActor(), APPROVER_ROLES);
  const list = useLoad(gate === "call" ? "approvals" : null, () => trainingApi.approvals());
  const idle = list.data !== null && list.data.length === 0;
  const years = useLoad(list.data !== null ? "years" : null, () => trainingApi.years());
  if (gate === "deny" || list.forbidden) return <Forbidden who="Ban Giám hiệu" />;
  const newest = [...(years.data ?? [])].sort((a, b) => b.code.localeCompare(a.code));
  const approved = newest.filter(y => y.status === "APPROVED");
  // A class can be planned in any term whose lists are not final yet.
  const planned = newest.flatMap(y => (y.terms ?? []).filter(t => t.status !== "FINALIZED"));
  return (
    <div className="tr-office">
      {list.data === null && !list.error ? <Loading label="Đang tải kế hoạch chờ duyệt…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        idle ? (
          <>
            <div className="campus-empty-state" data-testid="empty"><CircleCheck aria-hidden="true" /><h2>Không có kế hoạch nào đang chờ duyệt</h2><p>Khi Phòng Đào tạo trình kế hoạch năm học, bạn nhận được thông báo và kế hoạch hiện ở đây.</p></div>
            {approved.map(year => <ApprovedPlan key={year.id} year={year} />)}
          </>
        ) : list.data!.map(year => <PlanCard key={year.id} year={year} onDone={list.reload} />)}
      {planned.length > 0 && (
        <section className="campus-panel" aria-label="Lịch học đặc thù">
          <h2>Lịch học đặc thù của một lớp</h2>
          <p className="campus-note">Lớp thực hành, thí nghiệm hoặc học phần đặc thù muốn học tập trung thì cần quyết định của Hiệu trưởng (Điều 6.4). Phòng Đào tạo gửi đề nghị kèm mã lớp.</p>
          <SpecialSchedule terms={planned} />
        </section>
      )}
      <SimulatedNote />
    </div>
  );
}

function ApprovedPlan({ year }: { year: TrainingYear }) {
  const terms = year.terms ?? [];
  const calendar = useTermsDaysOff(terms);
  return (
    <section className="campus-panel" aria-label={`Kế hoạch đã duyệt ${yearText(year.code)}`}>
      <div className="campus-panel-head"><h2>{year.name || year.code}</h2><span className="campus-pill" data-tone="success">{YEAR_STATUS_LABEL[year.status]}</span></div>
      {year.decided_at && <p className="campus-note">Duyệt lúc {viDateTime(year.decided_at)}.</p>}
      {year.decision_note && <p className="campus-quote"><strong>Ghi chú khi duyệt:</strong> {year.decision_note}</p>}
      <WeekStrip year={year} terms={terms} daysOff={calendar.days} undeclared={calendar.undeclared} />
    </section>
  );
}

function PlanCard({ year, onDone }: { year: TrainingYear; onDone: () => void }) {
  const write = useTrainingWrite();
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState(false);
  const noteId = useId();
  const terms = year.terms ?? [];
  const calendar = useTermsDaysOff(terms);
  const decided = new Set((year.decisions ?? []).filter(d => d.kind === "SUMMER_TERM").map(d => d.term_id));
  const waiting = terms.filter(t => t.kind === "SUMMER" && !decided.has(t.id));
  const canDecide = year.can_decide !== false;
  const short = note.trim().length < NOTE_MIN;
  // A refusal repeats what the plan's own check already lists above; only what is new is shown under the buttons.
  const listed = new Set((year.findings ?? []).map(f => `${f.code}|${f.message}`));
  const recorded = () => { write.clear(); onDone(); };

  const decide = async (approve: boolean) => {
    setProblem(short);
    if (short) { document.getElementById(noteId)?.focus(); return; }
    const done = await write.run(approve ? trainingApi.approveYear(year.id, note.trim()) : trainingApi.returnYear(year.id, note.trim()), {
      title: approve ? `Duyệt kế hoạch năm học ${yearText(year.code)}?` : `Trả lại kế hoạch năm học ${yearText(year.code)}?`,
      confirmLabel: approve ? "Duyệt" : "Trả lại", destructive: !approve,
      description: approve ? "Phòng Đào tạo được mở các đợt và công bố thời khóa biểu theo kế hoạch này." : "Kế hoạch về lại bản nháp để Phòng Đào tạo sửa.",
      details: [{ label: "Năm học", value: yearText(year.code) }, { label: "Ghi chú", value: note.trim() }],
    });
    if (done) { setNote(""); onDone(); }
  };

  return (
    <article className="campus-panel" aria-label={`Kế hoạch năm học ${yearText(year.code)}`}>
      <div className="campus-panel-head"><h2>{year.name || year.code}</h2><span className="campus-pill" data-tone="warning">{YEAR_STATUS_LABEL[year.status]}</span></div>
      <p className="campus-note">Trình lúc {viDateTime(year.submitted_at)}. Tuần 1 tính từ thứ Hai {viDate(year.week1_monday)}.</p>
      {year.decision_note && <p className="campus-quote"><strong>{year.decided_at ? "Lần trước trả lại vì:" : "Kế hoạch đã duyệt được điều chỉnh vì:"}</strong> {year.decision_note}</p>}
      <table className="campus-table campus-rows">
        <thead><tr><th scope="col">Học kỳ</th><th scope="col">Thời gian</th><th scope="col">Số tuần</th><th scope="col">Các đợt</th></tr></thead>
        <tbody>{terms.map(t => (
          <tr key={t.id}>
            <th scope="row">{shortTerm(t.name)}{t.kind === "SUMMER" && (decided.has(t.id) ? <small>Học kỳ phụ, đã có quyết định</small> : <small className="campus-warn">Học kỳ phụ, chờ quyết định học kỳ phụ</small>)}</th>
            <td data-label="Thời gian">{viDate(t.starts_on)} – {viDate(t.ends_on)}</td>
            <td data-label="Số tuần">{t.teaching_weeks} tuần học, {t.exam_weeks} tuần thi</td>
            <td data-label="Các đợt">{(t.rounds ?? []).length ? t.rounds!.map(r => <span key={r.id} className="tr-line">{ROUND_KIND_LABEL[r.kind] ?? r.label}: {viDate(r.planned_from)} – {viDate(r.planned_to)}</span>) : "Chưa có"}</td>
          </tr>
        ))}</tbody>
      </table>
      <WeekStrip year={year} terms={terms} daysOff={calendar.days} undeclared={calendar.undeclared} />
      <FindingList findings={year.findings ?? []} title="Kết quả kiểm theo quy chế" />
      {waiting.length > 0 && (
        <section className="tr-decision" aria-label="Quyết định học kỳ phụ">
          <h3>Cần quyết định trước khi duyệt</h3>
          <DecisionForm key={waiting[0].id} terms={waiting} onDone={recorded} />
        </section>
      )}
      <section className="tr-decision" aria-label="Duyệt hoặc trả lại">
        <h3>Ý kiến của Ban Giám hiệu</h3>
        {!canDecide ? <p className="campus-note" role="note">Bạn là người trình kế hoạch này; người duyệt khác trong Ban Giám hiệu sẽ quyết định.</p> : (
          <>
            {year.self_submitted && <p className="campus-note">Bạn tự trình và là người duyệt duy nhất: việc tự duyệt được ghi nhật ký.</p>}
            <div className="campus-field">
              <label htmlFor={noteId}>Ghi chú của Ban Giám hiệu (ít nhất {NOTE_MIN} ký tự)</label>
              <textarea id={noteId} rows={3} value={note} aria-invalid={problem && short ? true : undefined} aria-describedby={problem && short ? `${noteId}-error` : undefined} onChange={e => setNote(e.target.value)} />
              {problem && short && <p id={`${noteId}-error`} role="alert" className="campus-field-error">Ghi chú cần ít nhất {NOTE_MIN} ký tự để Phòng Đào tạo hiểu lý do.</p>}
            </div>
            <WriteOutcome error={write.error} findings={write.findings.filter(f => !listed.has(`${f.code}|${f.message}`))} />
            <div className="campus-form-foot">
              <button type="button" className={waiting.length ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={write.busy} onClick={() => decide(true)}>Duyệt</button>
              <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => decide(false)}>Trả lại</button>
            </div>
          </>
        )}
      </section>
    </article>
  );
}

/** The Rector's decision to organise one of the summer terms of a plan that still wait for it (Điều 6.2). */
function DecisionForm({ terms, onDone }: { terms: TrainingTerm[]; onDone: () => void }) {
  const write = useTrainingWrite();
  const [form, setForm] = useState({ term_id: terms.length === 1 ? terms[0].id : "", note: "" });
  const record = async () => {
    const note = form.note.trim();
    const done = await write.run(trainingApi.createDecision({ kind: "SUMMER_TERM", term_id: form.term_id, note }), {
      title: "Ra quyết định tổ chức học kỳ phụ?", confirmLabel: "Ra quyết định",
      details: [{ label: "Áp dụng cho", value: terms.find(t => t.id === form.term_id)?.name ?? "" }, { label: "Nội dung", value: note }],
    });
    if (done) onDone();
  };
  return (
    <>
      <CheckedForm label="Quyết định tổ chức học kỳ phụ" submit="Ra quyết định" busy={write.busy} onSubmit={record} note="Tổ chức học kỳ phụ cần quyết định của Hiệu trưởng (Điều 6.2).">
        <Field label="Học kỳ phụ"><select required value={form.term_id} onChange={e => setForm({ ...form, term_id: e.target.value })}>
          <option value="">Chọn học kỳ</option>{terms.map(t => <option key={t.id} value={t.id}>{termName(t)}</option>)}</select></Field>
        <DecisionNote value={form.note} onChange={note => setForm({ ...form, note })} />
      </CheckedForm>
      <WriteOutcome error={write.error} findings={write.findings} />
    </>
  );
}

/** The Rector's decision on the schedule of one class, named by its code within a term (Điều 6.4). */
function SpecialSchedule({ terms }: { terms: TrainingTerm[] }) {
  const write = useTrainingWrite();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ term_id: terms.length === 1 ? terms[0].id : "", section_code: "", note: "" });
  const [decided, setDecided] = useState<string | null>(null);
  const record = async () => {
    const note = form.note.trim(), code = form.section_code.trim();
    const done = await write.run(trainingApi.createDecision({ kind: "SPECIAL_SCHEDULE", term_id: form.term_id, section_code: code, note }), {
      title: "Ra quyết định lịch học đặc thù?", confirmLabel: "Ra quyết định",
      details: [{ label: "Lớp", value: code }, { label: "Học kỳ", value: terms.filter(t => t.id === form.term_id).map(termName).join("") }, { label: "Nội dung", value: note }],
    });
    if (done) { setDecided(code); setForm(f => ({ ...f, section_code: "", note: "" })); setOpen(false); }
  };
  return (
    <>
      {decided && <p role="status" className="campus-alert" data-tone="success">Đã ghi quyết định cho lớp {decided}.</p>}
      {open ? (
        <CheckedForm label="Quyết định lịch học đặc thù" submit="Ra quyết định" busy={write.busy} onSubmit={record} onClose={() => { write.clear(); setOpen(false); }}>
          <Field label="Học kỳ"><select required value={form.term_id} onChange={e => setForm({ ...form, term_id: e.target.value })}>
            <option value="">Chọn học kỳ</option>{terms.map(t => <option key={t.id} value={t.id}>{termName(t)}</option>)}</select></Field>
          <Field label="Mã lớp học phần"><input required value={form.section_code} placeholder="IT3090-01" autoCapitalize="characters" onChange={e => setForm({ ...form, section_code: e.target.value })} /></Field>
          <DecisionNote value={form.note} onChange={note => setForm({ ...form, note })} />
        </CheckedForm>
      ) : <div className="campus-form-foot"><button type="button" className="fluent-btn-secondary" onClick={() => { setDecided(null); setOpen(true); }}>Ra quyết định cho một lớp</button></div>}
      <WriteOutcome error={write.error} findings={write.findings} />
    </>
  );
}

function DecisionNote({ value, onChange }: { value: string; onChange: (note: string) => void }) {
  return <Field label={`Nội dung quyết định (ít nhất ${NOTE_MIN} ký tự)`} wide><textarea required data-min={NOTE_MIN} rows={2} value={value} onChange={e => onChange(e.target.value)} /></Field>;
}
