"use client";

// Trưởng bộ môn, /training/assignments (plan section 7; QĐ 1486 Điều 8.3, ST tr. 27 "BM phân công giảng viên"): the
// sections of the head's own department in a term, a lecturer of the department for each, and for every lecturer the
// number of sections, the teaching hours (50-minute class hours, Điều 3.2a) and the busy slots across ALL departments.
// All of that is worked out by the API; without `?term=` the API picks the current or next term and says which, and the
// head can pick another term of an approved year from the list.
import React, { useState } from "react";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import {
  TERM_STATUS_LABEL, WEEKDAY_LABEL, trainingApi,
  type Assignments, type Lecturer, type LecturerBusy, type TrainingSection,
} from "@/lib/training-api";
import { Forbidden, Loading, LoadError, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome, Empty } from "./shared";

const slot = (b: LecturerBusy) => `${WEEKDAY_LABEL[b.weekday]} tiết ${b.period_from}–${b.period_to} (${b.course_code} ${b.section_code}${b.department_code ? `, bộ môn ${b.department_code}` : ""}, tuần ${b.weeks.join(", ")})`;

/** The lecturer's busy slots that overlap a meeting of the section (same day, periods and at least one common week); other sections only. */
export function clashes(lecturer: Lecturer | undefined, section: TrainingSection): LecturerBusy[] {
  return (lecturer?.busy ?? []).filter(b => b.section_id !== section.id && (section.meetings ?? []).some(m =>
    m.weekday === b.weekday && m.period_from <= b.period_to && b.period_from <= m.period_to && m.weeks.some(w => b.weeks.includes(w))));
}

// UAM training.assign.
const ASSIGNER_ROLES = ["DEPARTMENT_HEAD", "TRAINING_OFFICER", "SYSTEM_ADMIN"];

export function TeachingAssignments({ termId }: { termId?: string }) {
  const gate = roleGate(useShellActor(), ASSIGNER_ROLES);
  const [chosen, setChosen] = useState(termId ?? "");
  const terms = useLoad(gate === "call" ? "assignment-terms" : null, async () => {
    const years = await trainingApi.years();
    const groups = await Promise.all(years.map(async y => ({ year: y, terms: y.terms ?? await trainingApi.terms(y.id) })));
    return groups.flatMap(g => g.terms.map(t => ({ id: t.id, approved: g.year.status === "APPROVED", label: `${t.name} · năm học ${g.year.code} · ${TERM_STATUS_LABEL[t.status]}` })));
  });
  // The API picks a default term only from an approved year and answers 404 without one (the office also sees drafts),
  // so the list is read first. If it cannot be read, the API is still asked.
  const listed = terms.data !== null || terms.error !== null || terms.forbidden;
  const noDefault = !chosen && terms.data !== null && !terms.data.some(t => t.approved);
  const key = gate !== "call" || (!chosen && (!listed || noDefault)) ? null : `assignments:${chosen || "default"}`;
  const data = useLoad(key, () => trainingApi.assignments(chosen || undefined));
  if (gate === "deny" || data.forbidden) return <Forbidden who="trưởng bộ môn và Phòng Đào tạo" />;
  return (
    <div className="space-y-4">
      <SimulatedNote />
      <TermPicker terms={terms.data ?? []} value={chosen || data.data?.term_id || ""} onChange={setChosen} />
      {noDefault ? <Empty>Chưa có học kỳ nào thuộc kế hoạch năm học đã duyệt.</Empty> : data.error ? <LoadError message={data.error} onRetry={data.reload} /> :
        data.loading || !data.data ? <Loading label="Đang tải lớp cần phân công…" /> : <Board data={data.data} onDone={data.reload} />}
    </div>
  );
}

// Heads read the approved years and their terms (the API hides drafts from them), so they choose the term themselves.
function TermPicker({ terms: list, value, onChange }: { terms: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  if (list.length === 0) return null;
  return (
    <label className="block text-sm">Học kỳ{" "}
      <select value={value} onChange={e => onChange(e.target.value)} aria-label="Chọn học kỳ cần phân công">
        {!list.some(t => t.id === value) && <option value={value}>{value ? "Học kỳ đang xem" : "Học kỳ hiện tại hoặc kế tiếp"}</option>}
        {list.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
      </select>
    </label>
  );
}

function Board({ data, onDone }: { data: Assignments; onDone: () => void }) {
  const write = useTrainingWrite();
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [onlyOpen, setOnlyOpen] = useState(false);
  const byId = Object.fromEntries(data.lecturers.map(l => [l.subject_id, l]));
  const rows = data.sections.filter(s => !onlyOpen || !s.lecturer_subject_id);
  const unassigned = data.sections.filter(s => !s.lecturer_subject_id).length;

  const assign = async (section: TrainingSection) => {
    const lecturer: Lecturer | undefined = byId[picked[section.id] ?? ""];
    if (!lecturer) return;
    const done = await write.run(trainingApi.assign(section.id, lecturer.subject_id), {
      title: "Phân công giảng viên?", confirmLabel: "Phân công",
      description: section.lecturer_name ? `Lớp đang do ${section.lecturer_name} dạy; người cũ và người mới đều được báo.` : "Giảng viên được báo qua thông báo.",
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code} · ${section.course_name}` }, { label: "Giảng viên", value: lecturer.display_name },
        { label: "Đang dạy trong kỳ", value: `${lecturer.sections ?? 0} lớp, ${lecturer.teaching_hours ?? 0} giờ chuẩn` }],
    });
    if (done) { setPicked(p => ({ ...p, [section.id]: "" })); onDone(); }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm">{data.term ?? "Học kỳ"}{data.term_status ? ` (${TERM_STATUS_LABEL[data.term_status]})` : ""} · {data.scope === "MEMBER" ? `Bộ môn ${(data.departments ?? []).join(", ")}` : "Mọi bộ môn"} · {data.sections.length} lớp, {unassigned} lớp chưa có giảng viên</p>
      <WriteOutcome error={write.error} findings={write.findings} />
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlyOpen} onChange={e => setOnlyOpen(e.target.checked)} />Chỉ lớp chưa phân công</label>
      {rows.length === 0 ? <Empty>{data.sections.length ? "Mọi lớp đã có giảng viên." : "Bộ môn chưa có lớp học phần nào trong học kỳ."}</Empty> : (
        <table className="campus-table w-full text-sm">
          <thead><tr><th>Lớp</th><th>Lịch</th><th>Giảng viên hiện tại</th><th>Phân công</th></tr></thead>
          <tbody>{rows.map(s => {
            const choice = picked[s.id] ?? "";
            const clash = choice ? clashes(byId[choice], s) : [];
            return (
              <tr key={s.id}>
                <td>{s.course_code} {s.section_code}<span className="block text-xs">{s.course_name} · {s.active ?? 0}/{s.capacity}</span></td>
                <td>{(s.meetings ?? []).map(m => `${WEEKDAY_LABEL[m.weekday]} tiết ${m.period_from}–${m.period_to}`).join("; ") || "Chưa xếp"}</td>
                <td>{s.lecturer_name ?? <span className="text-amber-700 dark:text-amber-300">Chưa phân công</span>}</td>
                <td>
                  <div className="flex flex-wrap items-center gap-1">
                    <select aria-label={`Giảng viên cho lớp ${s.section_code}`} value={choice} onChange={e => setPicked(p => ({ ...p, [s.id]: e.target.value }))}>
                      <option value="">Chọn giảng viên</option>
                      {data.lecturers.map(l => <option key={l.subject_id} value={l.subject_id}>
                        {l.display_name} ({l.teaching_hours ?? 0} giờ, {l.sections ?? 0} lớp)</option>)}
                    </select>
                    <button type="button" className="fluent-btn-primary" disabled={!choice || write.busy || choice === s.lecturer_subject_id} onClick={() => assign(s)}>Phân công</button>
                  </div>
                  {clash.length > 0 && <p className="text-xs text-red-700 dark:text-red-300">Trùng giờ: {clash.map(slot).join("; ")}</p>}
                </td>
              </tr>
            );
          })}</tbody>
        </table>
      )}
      <section className="campus-card space-y-1" aria-label="Lịch bận của giảng viên">
        <h2 className="text-base font-semibold">Giảng viên của bộ môn</h2>
        {data.lecturers.length === 0 ? <p className="text-sm" data-testid="empty">Bộ môn chưa có giảng viên trong danh bạ.</p> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Giảng viên</th><th>Số lớp</th><th>Giờ chuẩn trong kỳ</th><th>Lịch bận (mọi bộ môn)</th></tr></thead>
            <tbody>{data.lecturers.map(l => {
              return <tr key={l.subject_id}><td>{l.display_name}</td><td>{l.sections ?? 0}</td><td>{l.teaching_hours ?? 0}</td>
                <td>{l.busy?.length ? l.busy.map(slot).join("; ") : "Chưa có lịch"}</td></tr>;
            })}</tbody>
          </table>
        )}
        <p className="text-xs">Giờ chuẩn tính theo giờ dạy 50 phút của các buổi trong kỳ, trên mọi lớp mà giảng viên dạy (kể cả bộ môn khác).</p>
      </section>
    </div>
  );
}
