"use client";

// Tab 6 (plan item 6): exams of the term's sections. A midterm sits in the teaching weeks, a final in the exam weeks
// (FINAL_OUTSIDE_EXAM_WEEKS, Điều 6.2); exam times do not follow the period grid, so they are free start and end times.
// Each exam lists its rooms and seats (EXAM_SEATS); the per-student clash check (EXAM_STUDENT_CLASH) runs in the preview.
import React, { useState } from "react";
import {
  EXAM_KIND_LABEL, termWeeks, trainingApi, viDate, viDateTime,
  type Exam, type ExamKind, type ExamRoom, type TrainingSection,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { Empty, Loading, LoadError, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { weekMonday, weekSunday } from "../WeekStrip";

/** "H3-204:60, H3-301 45" -> rooms with seats; lines without a number are ignored. */
export function parseExamRooms(text: string): ExamRoom[] {
  return text.split(/[,;\n]+/).map(part => /^\s*([0-9A-Za-z._-]+)\s*[: ]\s*(\d+)\s*$/.exec(part))
    .filter((m): m is RegExpExecArray => !!m).map(m => ({ room_code: m[1].toUpperCase(), seats: Number(m[2]) }));
}
const at = (day: string, time: string) => `${day}T${time}:00+07:00`;

export function ExamsTab({ term, year }: OfficeContext) {
  const sections = useLoad(term ? `sections:${term.id}:exams` : null, () => trainingApi.sections(term!.id));
  const write = useTrainingWrite();
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState({ kind: "FINAL" as ExamKind, day: "", starts: "07:30", ends: "09:00", rooms: "", note: "" });
  const [q, setQ] = useState("");

  if (!term) return <NeedTerm term={term} />;
  const weeks = termWeeks(term, year?.week1_monday);
  const base = year?.week1_monday;
  const range = (list: number[]) => base && list.length ? `${viDate(weekMonday(base, list[0]))}–${viDate(weekSunday(base, list[list.length - 1]))}` : "";
  const editable = term.status !== "FINALIZED";

  const save = async (section: TrainingSection) => {
    const rooms = parseExamRooms(form.rooms);
    const seats = rooms.reduce((n, r) => n + r.seats, 0);
    const done = await write.run(trainingApi.createExam(section.id, { kind: form.kind, starts_at: at(form.day, form.starts), ends_at: at(form.day, form.ends), rooms, note: form.note.trim() || undefined }), {
      title: `Xếp lịch thi ${EXAM_KIND_LABEL[form.kind].toLowerCase()}?`, confirmLabel: "Xếp lịch",
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code}` }, { label: "Giờ thi", value: `${viDate(form.day)} ${form.starts}–${form.ends}` },
        { label: "Phòng, chỗ", value: `${rooms.map(r => `${r.room_code} (${r.seats})`).join(", ")} · ${seats} chỗ cho ${section.active ?? 0} sinh viên` }],
    });
    if (done) { setEditing(null); sections.reload(); }
  };
  const remove = async (section: TrainingSection, exam: Exam) => {
    const done = await write.run(trainingApi.deleteExam(exam.id), {
      title: "Xóa lịch thi?", confirmLabel: "Xóa", destructive: true,
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code}` }, { label: "Lịch", value: `${EXAM_KIND_LABEL[exam.kind]} ${viDateTime(exam.starts_at)}` }],
    });
    if (done) sections.reload();
  };

  const rows = (sections.data ?? []).filter(s => s.status !== "CANCELLED" && (!q || `${s.course_code} ${s.course_name} ${s.section_code}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <div className="space-y-3">
      <p className="text-sm">Thi giữa kỳ trong tuần học {weeks.teaching[0]}–{weeks.teaching[weeks.teaching.length - 1]}{range(weeks.teaching) && ` (${range(weeks.teaching)})`};
        thi cuối kỳ trong tuần thi {weeks.exam.length ? `${weeks.exam[0]}–${weeks.exam[weeks.exam.length - 1]}` : "—"}{range(weeks.exam) && ` (${range(weeks.exam)})`} (Điều 6.2).</p>
      <WriteOutcome error={write.error} findings={write.findings} />
      <label className="text-sm">Tìm lớp <input value={q} onChange={e => setQ(e.target.value)} placeholder="Mã học phần hoặc mã lớp" /></label>
      {sections.loading ? <Loading label="Đang tải lớp học phần…" /> : sections.error ? <LoadError message={sections.error} onRetry={sections.reload} /> :
        rows.length === 0 ? <Empty>Chưa có lớp học phần nào để xếp lịch thi.</Empty> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Lớp</th><th>Sinh viên</th><th>Lịch thi</th>{editable && <th />}</tr></thead>
            <tbody>{rows.map(s => (
              <React.Fragment key={s.id}>
                <tr>
                  <td>{s.course_code} {s.section_code}<span className="block text-xs">{s.course_name}</span></td>
                  <td>{s.active ?? 0}</td>
                  <td>{(s.exams ?? []).length === 0 ? "Chưa xếp" : (s.exams ?? []).map(e => (
                    <span key={e.id} className="block">{EXAM_KIND_LABEL[e.kind]}: {viDateTime(e.starts_at)}–{viDateTime(e.ends_at).slice(-5)} · {e.rooms.map(r => `${r.room_code} (${r.seats})`).join(", ")}
                      {editable && <button type="button" className="ml-2 underline" disabled={write.busy} onClick={() => remove(s, e)}>Xóa</button>}</span>
                  ))}</td>
                  {editable && <td><button type="button" className="fluent-btn-secondary" onClick={() => { setEditing(editing === s.id ? null : s.id); write.clear(); }}>Thêm lịch thi</button></td>}
                </tr>
                {editing === s.id && (
                  <tr><td colSpan={4}>
                    <form className="flex flex-wrap items-end gap-2" aria-label={`Lịch thi lớp ${s.section_code}`} onSubmit={e => { e.preventDefault(); save(s); }}>
                      <label>Loại<select value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value as ExamKind })}>
                        <option value="MIDTERM">Giữa kỳ</option><option value="FINAL">Cuối kỳ</option></select></label>
                      <label>Ngày<input type="date" required value={form.day} onChange={e => setForm({ ...form, day: e.target.value })} /></label>
                      <label>Từ<input type="time" required value={form.starts} onChange={e => setForm({ ...form, starts: e.target.value })} /></label>
                      <label>Đến<input type="time" required value={form.ends} onChange={e => setForm({ ...form, ends: e.target.value })} /></label>
                      <label>Phòng và số chỗ<input required value={form.rooms} placeholder="H3-204:60, H3-301:45" onChange={e => setForm({ ...form, rooms: e.target.value })} /></label>
                      <label>Ghi chú<input value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></label>
                      <button type="submit" className="fluent-btn-primary" disabled={write.busy || !parseExamRooms(form.rooms).length}>Xếp lịch</button>
                    </form>
                  </td></tr>
                )}
              </React.Fragment>
            ))}</tbody>
          </table>
        )}
    </div>
  );
}
