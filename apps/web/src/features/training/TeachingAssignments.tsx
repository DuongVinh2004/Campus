"use client";

// Trưởng bộ môn, /training/assignments (plan section 7; QĐ 1486 Điều 8.3, ST tr. 27 "BM phân công giảng viên"): the
// sections of the head's own department in the term, a lecturer of the department for each, and for every lecturer the
// busy slots and the periods they already teach this term. The API scopes the list to the head's department; busy slots
// and periods are worked out here from the sections in that list.
import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  WEEKDAY_LABEL, trainingApi,
  type Assignments, type Lecturer, type TrainingSection,
} from "@/lib/training-api";
import { Empty, Forbidden, Loading, LoadError, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";

export interface LecturerLoad { busy: { weekday: number; from: number; to: number; label: string }[]; periods: number; sections: number }

/** Busy slots and taught periods (periods x weeks) of each lecturer, over the sections given. */
export function lecturerLoads(sections: TrainingSection[]): Record<string, LecturerLoad> {
  const out: Record<string, LecturerLoad> = {};
  for (const s of sections) {
    if (!s.lecturer_subject_id || s.status === "CANCELLED") continue;
    const load = (out[s.lecturer_subject_id] ??= { busy: [], periods: 0, sections: 0 });
    load.sections += 1;
    for (const m of s.meetings ?? []) {
      load.busy.push({ weekday: m.weekday, from: m.period_from, to: m.period_to, label: `${s.course_code} ${s.section_code}` });
      load.periods += (m.period_to - m.period_from + 1) * m.weeks.length;
    }
  }
  for (const load of Object.values(out)) load.busy.sort((a, b) => a.weekday - b.weekday || a.from - b.from);
  return out;
}

const slot = (b: LecturerLoad["busy"][number]) => `${WEEKDAY_LABEL[b.weekday]} tiết ${b.from}–${b.to} (${b.label})`;

export function TeachingAssignments({ termId }: { termId?: string }) {
  return termId ? <TermAssignments termId={termId} /> : <PickTerm />;
}

// The assignments route needs a term and a department head cannot list the school years (the API keeps that to the office
// and the board), so a head arrives here from a link with ?term=…; office staff can pick the term themselves.
function PickTerm() {
  const years = useLoad("assignment-years", () => trainingApi.years());
  const terms = (years.data ?? []).flatMap(y => (y.terms ?? []).map(t => ({ id: t.id, label: `${t.name} · năm học ${y.code}` })));
  if (years.loading) return <Loading label="Đang tải học kỳ…" />;
  if (terms.length === 0) return <Empty>Chưa chọn học kỳ. Mở trang này từ liên kết phân công mà Phòng Đào tạo gửi (có học kỳ kèm theo).</Empty>;
  return (
    <nav aria-label="Chọn học kỳ cần phân công" className="campus-card space-y-2 text-sm">
      <p>Chọn học kỳ cần phân công giảng viên:</p>
      <ul className="list-disc pl-5">
        {terms.map(t => <li key={t.id}><Link className="underline" href={`/training/assignments?term=${encodeURIComponent(t.id)}`}>{t.label}</Link></li>)}
      </ul>
    </nav>
  );
}

function TermAssignments({ termId }: { termId: string }) {
  const data = useLoad(`assignments:${termId}`, () => trainingApi.assignments(termId));
  if (data.forbidden) return <Forbidden who="trưởng bộ môn và Phòng Đào tạo" />;
  return (
    <div className="space-y-4">
      <SimulatedNote />
      {data.loading ? <Loading label="Đang tải lớp cần phân công…" /> : data.error ? <LoadError message={data.error} onRetry={data.reload} /> :
        data.data && <Board data={data.data} onDone={data.reload} />}
    </div>
  );
}

function Board({ data, onDone }: { data: Assignments; onDone: () => void }) {
  const write = useTrainingWrite();
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [onlyOpen, setOnlyOpen] = useState(false);
  const loads = useMemo(() => lecturerLoads(data.sections), [data.sections]);
  const byId = useMemo(() => Object.fromEntries(data.lecturers.map(l => [l.subject_id, l])), [data.lecturers]);
  const rows = data.sections.filter(s => !onlyOpen || !s.lecturer_subject_id);
  const unassigned = data.sections.filter(s => !s.lecturer_subject_id).length;

  const assign = async (section: TrainingSection) => {
    const lecturer: Lecturer | undefined = byId[picked[section.id] ?? ""];
    if (!lecturer) return;
    const load = loads[lecturer.subject_id];
    const done = await write.run(trainingApi.assign(section.id, lecturer.subject_id), {
      title: "Phân công giảng viên?", confirmLabel: "Phân công",
      description: section.lecturer_name ? `Lớp đang do ${section.lecturer_name} dạy; người cũ và người mới đều được báo.` : "Giảng viên được báo qua thông báo.",
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code} · ${section.course_name}` }, { label: "Giảng viên", value: lecturer.display_name },
        { label: "Đang dạy trong kỳ", value: `${load?.sections ?? 0} lớp, ${load?.periods ?? 0} tiết` }],
    });
    if (done) { setPicked(p => ({ ...p, [section.id]: "" })); onDone(); }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm">{data.term ?? "Học kỳ"} · {data.scope === "MEMBER" ? `Bộ môn ${(data.departments ?? []).join(", ")}` : "Mọi bộ môn"} · {data.sections.length} lớp, {unassigned} lớp chưa có giảng viên</p>
      <WriteOutcome error={write.error} findings={write.findings} />
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlyOpen} onChange={e => setOnlyOpen(e.target.checked)} />Chỉ lớp chưa phân công</label>
      {rows.length === 0 ? <Empty>{data.sections.length ? "Mọi lớp đã có giảng viên." : "Bộ môn chưa có lớp học phần nào trong học kỳ."}</Empty> : (
        <table className="campus-table w-full text-sm">
          <thead><tr><th>Lớp</th><th>Lịch</th><th>Giảng viên hiện tại</th><th>Phân công</th></tr></thead>
          <tbody>{rows.map(s => {
            const choice = picked[s.id] ?? "";
            const load = loads[choice];
            const clash = choice ? (load?.busy ?? []).filter(b => b.label !== `${s.course_code} ${s.section_code}`
              && (s.meetings ?? []).some(m => m.weekday === b.weekday && m.period_from <= b.to && b.from <= m.period_to)) : [];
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
                        {l.display_name} ({loads[l.subject_id]?.periods ?? 0} tiết)</option>)}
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
            <thead><tr><th>Giảng viên</th><th>Số lớp</th><th>Số tiết trong kỳ</th><th>Lịch bận</th></tr></thead>
            <tbody>{data.lecturers.map(l => {
              const load = loads[l.subject_id];
              return <tr key={l.subject_id}><td>{l.display_name}</td><td>{load?.sections ?? 0}</td><td>{load?.periods ?? 0}</td>
                <td>{load?.busy.length ? load.busy.map(slot).join("; ") : "Chưa có lịch"}</td></tr>;
            })}</tbody>
          </table>
        )}
        <p className="text-xs">Số tiết = số tiết mỗi buổi × số tuần, tính trên các lớp trong danh sách này.</p>
      </section>
    </div>
  );
}
