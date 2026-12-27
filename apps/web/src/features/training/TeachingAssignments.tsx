"use client";

// Trưởng bộ môn, /training/assignments (plan section 7; QĐ 1486 Điều 8.3, ST tr. 27 "BM phân công giảng viên"): the
// sections of the head's own department in a term, a lecturer of the department for each, and for every lecturer the
// number of sections, the teaching hours (50-minute class hours, Điều 3.2a) and the busy slots across ALL departments.
// All of that is worked out by the API; without `?term=` the API picks the current or next term and says which, and the
// head can pick another term of an approved year from the list. The list of lecturers for a section puts the free ones
// first and names the clash of the others before anything is sent.
import React, { useState } from "react";
import { ChevronDown } from "lucide-react";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import {
  TERM_STATUS_LABEL, yearText, WEEKDAY_LABEL, trainingApi,
  type Assignments, type Lecturer, type LecturerBusy, type TrainingSection,
} from "@/lib/training-api";
import { Seats, unitOf } from "./office/SectionsTab";
import { Empty, Forbidden, Loading, LoadError, NOTE_MIN, sectionName, shortTerm, SimulatedNote, useLoad, useTrainingWrite, weekRanges, WriteOutcome } from "./shared";
import { Field } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";

const span = (b: { period_from: number; period_to: number }) => (b.period_from === b.period_to ? `${b.period_from}` : `${b.period_from}–${b.period_to}`);
const slot = (b: LecturerBusy, unit: string) => `${WEEKDAY_LABEL[b.weekday]} ${unit} ${span(b)}, tuần ${weekRanges(b.weeks)}`;
const hours = (lecturer: Lecturer) => (lecturer.teaching_hours ?? 0).toLocaleString("vi-VN");
const load = (lecturer: Lecturer) => `${lecturer.sections ?? 0} lớp, ${hours(lecturer)} giờ chuẩn`;

/** The lecturer's busy slots that overlap a meeting of the section (same day, periods and at least one common week from `fromWeek` on); other sections only. */
export function clashes(lecturer: Lecturer | undefined, section: TrainingSection, fromWeek = 1): LecturerBusy[] {
  return (lecturer?.busy ?? []).filter(b => b.section_id !== section.id && (section.meetings ?? []).some(m =>
    m.weekday === b.weekday && m.period_from <= b.period_to && b.period_from <= m.period_to && m.weeks.some(w => w >= fromWeek && b.weeks.includes(w))));
}

// UAM training.assign.
const ASSIGNER_ROLES = ["DEPARTMENT_HEAD", "TRAINING_OFFICER", "SYSTEM_ADMIN"];

export function TeachingAssignments({ termId }: { termId?: string }) {
  const gate = roleGate(useShellActor(), ASSIGNER_ROLES);
  const [chosen, setChosen] = useState(termId ?? "");
  const terms = useLoad(gate === "call" ? "assignment-terms" : null, async () => {
    const years = await trainingApi.years();
    const groups = await Promise.all(years.map(async y => ({ year: y, terms: y.terms ?? await trainingApi.terms(y.id) })));
    return groups.flatMap(g => g.terms.map(t => ({ id: t.id, approved: g.year.status === "APPROVED", unit: unitOf(t.period_set), label: `${shortTerm(t.name)}, ${yearText(g.year.code)} · ${TERM_STATUS_LABEL[t.status]}` })));
  });
  // The API picks a default term only from an approved year and answers 404 without one (the office also sees drafts),
  // so the list is read first. If it cannot be read, the API is still asked.
  const listed = terms.data !== null || terms.error !== null || terms.forbidden;
  const noDefault = !chosen && terms.data !== null && !terms.data.some(t => t.approved);
  const key = gate !== "call" || (!chosen && (!listed || noDefault)) ? null : `assignments:${chosen || "default"}`;
  const data = useLoad(key, () => trainingApi.assignments(chosen || undefined));
  if (gate === "deny" || data.forbidden) return <Forbidden who="trưởng bộ môn và Phòng Đào tạo" />;
  return (
    <div className="tr-office">
      <SimulatedNote />
      <TermPicker terms={terms.data ?? []} value={chosen || data.data?.term_id || ""} onChange={id => void leaveBy(() => setChosen(id))} />
      {noDefault ? <Empty>Chưa có học kỳ nào thuộc kế hoạch năm học đã duyệt.</Empty> : data.error ? <LoadError message={data.error} onRetry={data.reload} /> :
        !data.data ? <Loading label="Đang tải lớp cần phân công…" /> : <Board key={data.data.term_id} data={data.data} unit={terms.data?.find(t => t.id === data.data!.term_id)?.unit ?? "tiết"} onDone={data.reload} />}
    </div>
  );
}

// Heads read the approved years and their terms (the API hides drafts from them), so they choose the term themselves.
function TermPicker({ terms: list, value, onChange }: { terms: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  if (list.length === 0) return null;
  return (
    <div className="tr-context">
      <Field label="Học kỳ">
        <select value={value} onChange={e => onChange(e.target.value)}>
          {!list.some(t => t.id === value) && <option value={value}>{value ? "Học kỳ đang xem" : "Học kỳ hiện tại hoặc kế tiếp"}</option>}
          {list.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
        </select>
      </Field>
    </div>
  );
}

function Board({ data, unit, onDone }: { data: Assignments; unit: string; onDone: () => void }) {
  const unassigned = data.sections.filter(s => !s.lecturer_subject_id);
  const [onlyOpen, setOnlyOpen] = useState(unassigned.length > 0);
  const [choosing, setChoosing] = useState<string | null>(null);
  const pick = (open: boolean) => open !== onlyOpen && void leaveBy(() => { setOnlyOpen(open); setChoosing(null); });
  const rows = onlyOpen ? unassigned : data.sections;
  const running = data.term_status === "FINALIZED";
  const fromWeek = data.from_week ?? 1;
  // A running class whose lessons are all over has nothing left to hand over.
  const over = (s: TrainingSection) => running && (s.meetings ?? []).every(m => m.weeks.every(w => w < fromWeek));
  // The name as people say it ("bộ môn Ngoại ngữ"); a department with no name on record keeps its code.
  const department = (code: string) => (data.department_names?.[code] ?? "").replace(/^Bộ môn\s+/i, "").replace(/\s*\(mô phỏng\)$/i, "") || code.replace(/^BM-/, "");
  const scope = data.scope === "MEMBER" ? `bộ môn ${(data.departments ?? []).map(department).join(", ")}` : "mọi bộ môn";

  return (
    <>
      <section className="campus-panel" aria-label="Lớp cần phân công">
        <div className="campus-panel-head"><h2>{unassigned.length ? `${unassigned.length} lớp chưa có giảng viên` : "Mọi lớp đã có giảng viên"}</h2></div>
        <p className="campus-note">{data.sections.length} lớp học phần của {scope}{data.term ? ` trong ${shortTerm(data.term).replace(/^H/, "h")}` : ""}.</p>
        {running && <p className="campus-note">Học kỳ đã chốt. Đổi giảng viên từ buổi chưa dạy trở đi; buổi đã dạy giữ nguyên.</p>}
        {data.sections.length > 0 && (
          <div className="campus-quick" role="group" aria-label="Lọc lớp">
            <button type="button" aria-pressed={onlyOpen} onClick={() => pick(true)}>Chưa phân công <small>{unassigned.length}</small></button>
            <button type="button" aria-pressed={!onlyOpen} onClick={() => pick(false)}>Tất cả <small>{data.sections.length}</small></button>
          </div>
        )}
        {rows.length === 0 ? <Empty>{data.sections.length ? "Không còn lớp nào chờ phân công." : "Bộ môn chưa có lớp học phần nào trong học kỳ."}</Empty> : (
          <ul className="campus-entries tr-assign">{rows.map(s => (
            <li key={s.id} className="campus-entry">
              <div className="campus-entry-what">
                <strong>{s.course_name}</strong>
                <span>{sectionName(s)}{s.target_classes?.length ? ` cho ${s.target_classes.join(", ")}` : ""}</span>
                <small>{(s.meetings ?? []).map(m => `${WEEKDAY_LABEL[m.weekday]} ${unit} ${span(m)}`).join(", ") || "Chưa xếp lịch"}</small>
              </div>
              <Seats section={s} />
              <p className="tr-who">{s.lecturer_name || <span className="campus-warn">Chưa phân công</span>}</p>
              {choosing !== s.id && !over(s) && <button type="button" className={s.lecturer_subject_id ? "campus-text-button" : "fluent-btn-secondary"} onClick={() => void leaveBy(() => setChoosing(s.id))}>
                {s.lecturer_subject_id ? "Đổi giảng viên" : "Phân công"}<span className="sr-only"> cho lớp {sectionName(s)}</span></button>}
              {choosing === s.id && <Chooser section={s} unit={unit} lecturers={data.lecturers} running={running} fromWeek={fromWeek} onClose={() => setChoosing(null)} onDone={() => { setChoosing(null); onDone(); }} />}
            </li>
          ))}</ul>
        )}
      </section>
      <section className="campus-panel" aria-label="Lịch bận của giảng viên">
        <h2>Giảng viên của bộ môn</h2>
        <p className="campus-note">Giờ chuẩn là giờ dạy 50 phút của mọi buổi trong kỳ, tính cả lớp của bộ môn khác.</p>
        {data.lecturers.length === 0 ? <p className="campus-note" data-testid="empty">Bộ môn chưa có giảng viên trong danh bạ.</p> : (
          <div className="campus-folds">{[...data.lecturers].sort((a, b) => (b.teaching_hours ?? 0) - (a.teaching_hours ?? 0)).map(l => (
            <details key={l.subject_id}>
              <summary><span><strong>{l.display_name}</strong><small>{load(l)}</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
              {l.busy?.length ? <ul className="campus-lines">{l.busy.map(b => <li key={`${b.meeting_id}-${b.section_id}`}><strong>{slot(b, unit)}</strong><span>{sectionName(b)}{b.department_code ? `, bộ môn ${department(b.department_code)}` : ""}</span></li>)}</ul>
                : <p className="campus-note">Chưa có lịch dạy trong kỳ.</p>}
            </details>
          ))}</div>
        )}
      </section>
    </>
  );
}

function Chooser({ section, unit, lecturers, running, fromWeek, onClose, onDone }: { section: TrainingSection; unit: string; lecturers: Lecturer[]; running: boolean; fromWeek: number; onClose: () => void; onDone: () => void }) {
  const write = useTrainingWrite();
  const [choice, setChoice] = useState("");
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState<"lecturer" | "reason" | null>(null);
  // The office sees every department; a class goes only to a lecturer of the department of its course (Điều 8.3).
  const colleagues = lecturers.filter(l => !section.department_code || l.department_code === section.department_code);
  const options = colleagues.filter(l => l.subject_id !== section.lecturer_subject_id).map(l => ({ lecturer: l, clash: clashes(l, section, running ? fromWeek : 1) }))
    .sort((a, b) => Number(a.clash.length > 0) - Number(b.clash.length > 0) || (a.lecturer.teaching_hours ?? 0) - (b.lecturer.teaching_hours ?? 0));

  const assign = async (event: React.FormEvent) => {
    event.preventDefault();
    const lecturer = lecturers.find(l => l.subject_id === choice);
    const missing = !lecturer ? "lecturer" : running && reason.trim().length < NOTE_MIN ? "reason" : null;
    setProblem(missing);
    if (!lecturer || missing) return;
    const done = await write.run(trainingApi.assign(section.id, lecturer.subject_id, running ? reason.trim() : undefined), {
      title: section.lecturer_name ? "Đổi giảng viên?" : "Phân công giảng viên?", confirmLabel: section.lecturer_name ? "Đổi giảng viên" : "Phân công",
      details: [{ label: "Lớp", value: `${section.course_name}, ${sectionName(section)}` }, { label: "Giảng viên", value: lecturer.display_name },
        { label: "Đang dạy trong kỳ", value: load(lecturer) }],
    });
    if (done) onDone();
  };

  return (
    <form className="campus-entry-form" aria-label={`Chọn giảng viên cho lớp ${sectionName(section)}`} onSubmit={assign}>
      {options.length === 0 ? <p className="campus-note">Bộ môn chưa có giảng viên nào khác để chọn.</p> : (
        <fieldset className="campus-field">
          <legend>Chọn giảng viên</legend>
          <ul className="tr-rooms">{options.map(({ lecturer: l, clash }) => (
            <li key={l.subject_id}><label>
              <input type="radio" name={`lecturer-${section.id}`} checked={choice === l.subject_id} onChange={() => { setChoice(l.subject_id); setProblem(null); write.clear(); }} />
              <strong>{l.display_name}</strong><span>{load(l)}</span>
              <em data-free={clash.length === 0 || undefined}>{clash.length === 0 ? "Không trùng giờ" : `Trùng giờ: ${clash.map(b => `${slot(b, unit)} (${sectionName(b)})`).join("; ")}`}</em>
            </label></li>
          ))}</ul>
        </fieldset>
      )}
      {running && options.length > 0 && (
        <Field label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Hai giảng viên đọc được lý do này; sinh viên chỉ được báo ai dạy từ buổi nào.">
          <textarea rows={2} maxLength={1000} value={reason} aria-invalid={problem === "reason" || undefined} onChange={e => { setReason(e.target.value); setProblem(null); }} />
        </Field>
      )}
      {problem && <p role="alert" className="campus-field-error">{problem === "lecturer" ? "Chọn một giảng viên trước." : `Ghi lý do, ít nhất ${NOTE_MIN} ký tự.`}</p>}
      <WriteOutcome error={write.error} findings={write.findings} />
      <div className="campus-form-foot">
        {options.length > 0 && <button type="submit" className="fluent-btn-primary" disabled={write.busy}>{section.lecturer_name ? "Đổi giảng viên" : "Phân công"}</button>}
        <button type="button" className="fluent-btn-secondary" onClick={onClose}>Đóng</button>
      </div>
    </form>
  );
}
