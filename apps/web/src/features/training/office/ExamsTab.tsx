"use client";

// Tab 6 (plan item 6): exams of the term's sections. A midterm sits in the teaching weeks, a final in the exam weeks
// (FINAL_OUTSIDE_EXAM_WEEKS, Điều 6.2); exam times do not follow the period grid, so they are free start and end times.
// Each exam lists its rooms and seats (EXAM_SEATS); the per-student clash check (EXAM_STUDENT_CLASH) runs in the preview.
import React, { useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { DateInput } from "@/components/shared/DateInput";
import { IconButton } from "@/components/shared/IconButton";
import {
  EXAM_KIND_LABEL, termWeeks, trainingApi, viDate, viDateTime, viTime,
  type Exam, type ExamKind, type ExamRoom, type TrainingSection,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { Empty, Loading, LoadError, sectionName, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { weekMonday, weekSunday } from "../WeekStrip";
import { Field, CheckedForm, SearchField } from "@/components/shared/fields";

/** "H3-204:60, H3-301 45" -> rooms with seats; lines without a number are ignored. */
export function parseExamRooms(text: string): ExamRoom[] {
  return text.split(/[,;\n]+/).map(part => /^\s*([0-9A-Za-z._-]+)\s*[: ]\s*(\d+)\s*$/.exec(part))
    .filter((m): m is RegExpExecArray => !!m).map(m => ({ room_code: m[1].toUpperCase(), seats: Number(m[2]) }));
}
const at = (day: string, time: string) => `${day}T${time}:00+07:00`;
/** Day and clock times of an exam in Vietnam, as the form's controls hold them. */
const local = (iso: string) => {
  const shown = new Date(new Date(iso).getTime() + 7 * 3600_000).toISOString();
  return { day: shown.slice(0, 10), time: shown.slice(11, 16) };
};
const EMPTY = { exam: "", kind: "FINAL" as ExamKind, day: "", starts: "07:30", ends: "09:00", rooms: "", note: "" };
const seatsOf = (rooms: ExamRoom[]) => rooms.reduce((n, r) => n + r.seats, 0);

export function ExamsTab({ term, year, onOpenTab }: OfficeContext) {
  const sections = useLoad(term ? `sections:${term.id}:exams` : null, () => trainingApi.sections(term!.id));
  const write = useTrainingWrite();
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [q, setQ] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);

  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  const weeks = termWeeks(term, year?.week1_monday);
  const base = year?.week1_monday;
  const range = (list: number[]) => base && list.length ? `${viDate(weekMonday(base, list[0]))} – ${viDate(weekSunday(base, list[list.length - 1]))}` : `tuần ${list[0]}–${list[list.length - 1]}`;
  /** The calendar offers the days the rule allows; the API still checks them. */
  const days = (kind: ExamKind) => {
    const list = kind === "FINAL" ? weeks.exam : weeks.teaching;
    return base && list.length ? { min: weekMonday(base, list[0]), max: weekSunday(base, list[list.length - 1]) } : {};
  };
  /** An exam can be moved or dropped until it is held, also after the class lists are final. */
  const ahead = (exam: Exam) => new Date(exam.starts_at) > new Date();
  const rooms = parseExamRooms(form.rooms);
  const add = (section: TrainingSection) => { write.clear(); setForm(EMPTY); setEditing(section.id); };
  const change = (section: TrainingSection, exam: Exam) => {
    const from = local(exam.starts_at);
    write.clear();
    setForm({ exam: exam.id, kind: exam.kind, day: from.day, starts: from.time, ends: local(exam.ends_at).time,
      rooms: exam.rooms.map(r => `${r.room_code}:${r.seats}`).join(", "), note: exam.note ?? "" });
    setEditing(section.id);
  };

  const save = async (section: TrainingSection) => {
    const when = { starts_at: at(form.day, form.starts), ends_at: at(form.day, form.ends), rooms };
    const kind = EXAM_KIND_LABEL[form.kind].toLowerCase();
    const done = await write.run(form.exam ? trainingApi.updateExam(form.exam, { ...when, note: form.note.trim() })
      : trainingApi.createExam(section.id, { kind: form.kind, ...when, note: form.note.trim() || undefined }), {
      title: form.exam ? `Đổi lịch thi ${kind}?` : `Xếp lịch thi ${kind}?`, confirmLabel: form.exam ? "Đổi lịch" : "Xếp lịch",
      details: [{ label: "Lớp", value: `${section.course_name}, ${sectionName(section)}` }, { label: "Giờ thi", value: `${viDate(form.day)}, ${form.starts} – ${form.ends}` },
        { label: "Phòng", value: rooms.map(r => `${r.room_code} (${r.seats} chỗ)`).join(", ") }, { label: "Số chỗ", value: `${seatsOf(rooms)} chỗ cho ${section.active ?? 0} sinh viên` }],
    });
    if (done) { setEditing(null); sections.reload(); }
  };
  const remove = async (section: TrainingSection, exam: Exam) => {
    const done = await write.run(trainingApi.deleteExam(exam.id), {
      title: "Xóa lịch thi?", confirmLabel: "Xóa", destructive: true,
      details: [{ label: "Lớp", value: `${section.course_name}, ${sectionName(section)}` }, { label: "Lịch", value: `${EXAM_KIND_LABEL[exam.kind]} ${viDateTime(exam.starts_at)}` }],
    });
    if (done) sections.reload();
  };

  const all = (sections.data ?? []).filter(s => s.status !== "CANCELLED");
  const without = all.filter(s => !(s.exams ?? []).some(e => e.kind === "FINAL"));
  const rows = all.filter(s => s.id === editing || (!onlyOpen || without.includes(s)) && (!q || `${s.course_code} ${s.course_name} ${s.section_code}`.toLowerCase().includes(q.trim().toLowerCase()))); // the open form stays
  return (
    <section className="campus-panel" aria-label="Lịch thi">
      <div className="campus-panel-head"><h2>Lịch thi</h2></div>
      <p className="campus-note">Thi giữa kỳ xếp trong tuần học ({range(weeks.teaching)}). {weeks.exam.length > 0 && `Thi cuối kỳ xếp trong tuần thi (${range(weeks.exam)}).`} Căn cứ: Điều 6.2.{term.status === "FINALIZED" && " Học kỳ đã chốt: mỗi thay đổi được đưa vào lịch cá nhân và báo cho sinh viên của lớp."}</p>
      {!editing && <WriteOutcome error={write.error} findings={write.findings} />}
      <div className="tr-filters">
        <SearchField label="Tìm lớp" value={q} placeholder="Học phần hoặc mã lớp" onChange={setQ} />
        {sections.data && <div className="campus-quick" role="group" aria-label="Lọc lịch thi">
          <button type="button" aria-pressed={!onlyOpen} onClick={() => setOnlyOpen(false)}>Tất cả <small>{all.length}</small></button>
          <button type="button" aria-pressed={onlyOpen} onClick={() => setOnlyOpen(true)}>Chưa có lịch thi cuối kỳ <small>{without.length}</small></button>
        </div>}
      </div>
      {sections.loading && !sections.data ? <Loading label="Đang tải lớp học phần…" /> : sections.error ? <LoadError message={sections.error} onRetry={sections.reload} /> :
        rows.length === 0 ? <Empty>{all.length === 0 ? "Chưa có lớp học phần nào để xếp lịch thi." : q ? "Không có lớp nào khớp." : "Mọi lớp đã có lịch thi cuối kỳ."}</Empty> : (
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Lớp</th><th scope="col">Sinh viên</th><th scope="col">Lịch thi</th><th scope="col"><span className="sr-only">Thao tác</span></th></tr></thead>
            <tbody>{rows.map(s => (
              <React.Fragment key={s.id}>
                <tr data-open={editing === s.id ? "" : undefined}>
                  <th scope="row">{s.course_name}<small>{sectionName(s)}</small></th>
                  <td data-label="Sinh viên">{s.active ?? 0}</td>
                  <td data-label="Lịch thi">{(s.exams ?? []).length === 0 ? <span className="campus-warn">Chưa xếp</span> : (
                    <ul className="tr-exams">{(s.exams ?? []).map(e => (
                      <li key={e.id}>
                        <div><strong>{EXAM_KIND_LABEL[e.kind]}: {viDate(e.starts_at)}, {viTime(e.starts_at)} – {viTime(e.ends_at)}</strong>
                          <small>{e.rooms.map(r => `${r.room_code} (${r.seats} chỗ)`).join(", ")}{e.note ? `. ${e.note}` : ""}</small></div>
                        {ahead(e) && <IconButton label={`Sửa lịch thi ${EXAM_KIND_LABEL[e.kind].toLowerCase()} của ${sectionName(s)}`} icon={<Pencil size={18} />} disabled={write.busy} onClick={() => change(s, e)} />}
                        {ahead(e) && <IconButton label={`Xóa lịch thi ${EXAM_KIND_LABEL[e.kind].toLowerCase()} của ${sectionName(s)}`} icon={<Trash2 size={18} />} variant="danger" disabled={write.busy} onClick={() => remove(s, e)} />}
                      </li>
                    ))}</ul>
                  )}</td>
                  <td>{editing !== s.id && (s.exams ?? []).length < 2 && <button type="button" className="campus-text-button" onClick={() => add(s)}>Thêm lịch thi<span className="sr-only"> cho {sectionName(s)}</span></button>}</td>
                </tr>
                {editing === s.id && (
                  <tr className="tr-form-row"><td colSpan={4}>
                    <WriteOutcome error={write.error} findings={write.findings} />
                    <CheckedForm key={form.exam} label={`Lịch thi lớp ${s.section_code}`} title={`${form.exam ? "Đổi lịch thi" : "Lịch thi"} của ${s.course_name}, ${sectionName(s)}`} submit={form.exam ? "Đổi lịch" : "Xếp lịch"} busy={write.busy} onSubmit={() => void save(s)} onClose={() => setEditing(null)}>
                      <Field label="Kỳ thi"><select value={form.kind} disabled={!!form.exam} onChange={e => setForm({ ...form, kind: e.target.value as ExamKind })}>
                        <option value="MIDTERM">Giữa kỳ</option><option value="FINAL">Cuối kỳ</option></select></Field>
                      <Field label="Ngày thi"><DateInput required {...days(form.kind)} value={form.day} onChange={e => setForm({ ...form, day: e.target.value })} /></Field>
                      <Field label="Bắt đầu"><DateInput type="time" required value={form.starts} onChange={e => setForm({ ...form, starts: e.target.value })} /></Field>
                      <Field label="Kết thúc"><DateInput type="time" required value={form.ends} onChange={e => setForm({ ...form, ends: e.target.value })} /></Field>
                      <Field label="Phòng và số chỗ" wide hint={rooms.length
                        ? `${rooms.map(r => `${r.room_code} ${r.seats} chỗ`).join(", ")}. Tổng ${seatsOf(rooms)} chỗ cho ${s.active ?? 0} sinh viên.`
                        : "Ghi mã phòng, dấu hai chấm, số chỗ. Nhiều phòng thì cách nhau bằng dấu phẩy."}>
                        <input required pattern=".*[0-9A-Za-z._\-]+\s*[: ]\s*\d+.*" value={form.rooms} data-hint="ví dụ H3-204:60, H3-301:45" placeholder="H3-204:60, H3-301:45" onChange={e => setForm({ ...form, rooms: e.target.value })} /></Field>
                      <Field label={<>Ghi chú <small>(không bắt buộc)</small></>} wide><input value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></Field>
                    </CheckedForm>
                  </td></tr>
                )}
              </React.Fragment>
            ))}</tbody>
          </table>
        )}
    </section>
  );
}
