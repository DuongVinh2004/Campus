"use client";

// Tab 4 (plan item 5): sections of the term with filters (course, department, assigned or not, seats), new sections and
// corrections to them, enrolling a whole administrative class into a section, and cancelling a section with a reason
// (before finalizing).
import React, { useState } from "react";
import { Plus } from "lucide-react";
import { SECTION_STATUS_LABEL, WEEKDAY_LABEL, trainingApi, type TrainingSection } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { changedOnly, codes, Empty, Loading, LoadError, NOTE_MIN, sectionName, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm, SearchField } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";

export interface SectionFilters { course: string; department: string; assigned: "" | "yes" | "no"; seats: "" | "full" | "free" }
export const seatsLeft = (s: TrainingSection) => s.seats_left ?? s.capacity - (s.active ?? 0);
export function filterSections(list: TrainingSection[], f: SectionFilters): TrainingSection[] {
  const course = f.course.trim().toLowerCase();
  return list.filter(s => (!course || `${s.course_code} ${s.course_name} ${s.section_code}`.toLowerCase().includes(course))
    && (!f.department || s.department_code === f.department)
    && (!f.assigned || (f.assigned === "yes") === !!s.lecturer_subject_id)
    && (!f.seats || (f.seats === "full") === (seatsLeft(s) <= 0)));
}
const NO_FILTER: SectionFilters = { course: "", department: "", assigned: "", seats: "" };

/** "Thứ Tư tiết 1–3, H3-204" for each weekly meeting. */
export const meetingTexts = (section: TrainingSection, unit = "tiết") => (section.meetings ?? []).map(m =>
  `${WEEKDAY_LABEL[m.weekday]} ${unit} ${m.period_from === m.period_to ? m.period_from : `${m.period_from}–${m.period_to}`}, ${m.room_code}`);
/** What a period of the term is called: the simulated set has four sessions a day, the real ones periods. */
export const unitOf = (periodSet: string) => (periodSet === "DEMO_CA4" ? "ca" : "tiết");

export function Seats({ section }: { section: TrainingSection }) {
  const taken = section.active ?? 0;
  const full = seatsLeft(section) <= 0;
  return (
    <span className="tr-seats" data-full={full || undefined}>
      <span>{taken}/{section.capacity}{full && <span className="sr-only">, đã đủ</span>}{!!section.waiting && <small> +{section.waiting} chờ</small>}</span>
      <i aria-hidden="true"><b style={{ width: `${Math.min(100, (taken / Math.max(section.capacity, 1)) * 100)}%` }} /></i>
    </span>
  );
}

export function SectionsTab({ term, year, onOpenTab }: OfficeContext) {
  const [filters, setFilters] = useState<SectionFilters>(NO_FILTER);
  const list = useLoad(term ? `sections:${term.id}` : null, () => trainingApi.sections(term!.id));
  const departments = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [form, setForm] = useState({ course_code: "", section_code: "", ...NEW_SECTION });
  const [adding, setAdding] = useState(false);
  const [acting, setActing] = useState<{ id: string; kind: "edit" | "enrol" | "cancel"; value: string } | null>(null);
  const courses = useLoad(adding ? "courses" : null, () => trainingApi.courses());
  const courseName = courses.data?.find(c => c.code === form.course_code.trim().toUpperCase())?.name ?? "Gõ mã hoặc tên để chọn trong danh mục.";

  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  const editable = term.status !== "FINALIZED";
  const unit = unitOf(term.period_set);

  const add = async () => {
    const body = { ...form, course_code: form.course_code.trim().toUpperCase(), section_code: form.section_code.trim(), target_classes: codes(form.target_classes) };
    const done = await write.run(trainingApi.createSection(term.id, body), {
      title: "Mở lớp học phần?", confirmLabel: "Mở lớp",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Lớp", value: sectionName(body) }, { label: "Sĩ số tối đa", value: String(body.capacity) },
        { label: "Lớp sinh viên", value: body.target_classes.join(", ") || "Không giới hạn" }],
    });
    if (done) { setForm(f => ({ ...f, section_code: "", target_classes: "" })); setAdding(false); list.reload(); }
  };
  const edit = async (section: TrainingSection, next: SectionDetails) => {
    const body = (details: SectionDetails) => ({ ...details, target_classes: codes(details.target_classes) });
    const done = await write.run(trainingApi.updateSection(section.id, changedOnly(body(detailsOf(section)), body(next))), {
      title: `Lưu lớp ${sectionName(section)}?`, confirmLabel: "Lưu lớp",
    });
    if (done) { setActing(null); list.reload(); }
  };
  const enrol = async (section: TrainingSection, value: string) => {
    const classCode = value.trim().toUpperCase();
    const done = await write.run(trainingApi.enrolClass(section.id, classCode), {
      title: "Ghi danh cả lớp sinh viên?", confirmLabel: "Ghi danh",
      details: [{ label: "Lớp học phần", value: sectionName(section) }, { label: "Lớp sinh viên", value: classCode }],
    });
    if (done) { setActing(null); list.reload(); }
  };
  const cancel = async (section: TrainingSection, reason: string) => {
    const done = await write.run(trainingApi.cancelSection(section.id, reason.trim()), {
      title: "Hủy lớp học phần?", confirmLabel: "Hủy lớp", destructive: true,
      description: "Sinh viên đã đăng ký và giảng viên của lớp sẽ được báo kèm lý do.",
      details: [{ label: "Lớp", value: sectionName(section) }, { label: "Đang đăng ký", value: `${section.active ?? 0} sinh viên` }, { label: "Lý do", value: reason.trim() }],
    });
    if (done) { setActing(null); list.reload(); }
  };
  const act = (id: string, kind: "edit" | "enrol" | "cancel") => void leaveBy(() => { write.clear(); setAdding(false); setActing({ id, kind, value: "" }); });

  const all = list.data ?? [];
  const matching = filterSections(all, filters);
  const rows = all.filter(s => s.id === acting?.id || matching.includes(s)); // the class with an open form stays: its words would go with it
  const filtered = Object.values(filters).some(Boolean);
  return (
    <section className="campus-panel" aria-label="Lớp học phần">
      <div className="campus-panel-head">
        <h2>{list.data ? `${all.length} lớp học phần` : "Lớp học phần"}</h2>
        {editable && !adding && <button type="button" className="campus-text-button" onClick={() => void leaveBy(() => { write.clear(); setActing(null); setAdding(true); })}><Plus size={18} aria-hidden="true" />Mở lớp</button>}
      </div>
      {!editable && <p className="campus-note">Học kỳ đã chốt nên không mở, sửa, hủy hay ghi danh thêm lớp.</p>}
      {!acting && <WriteOutcome error={write.error} findings={write.findings} />}
      {adding && editable && (
        <CheckedForm label="Mở lớp học phần" title="Mở lớp học phần" submit="Mở lớp" busy={write.busy} onSubmit={add} onClose={() => setAdding(false)}>
          <Field label="Mã học phần" hint={courseName}><input required list="section-courses" value={form.course_code} autoCapitalize="characters" onChange={e => setForm({ ...form, course_code: e.target.value })} /></Field>
          <datalist id="section-courses">{(courses.data ?? []).map(c => <option key={c.id} value={c.code}>{c.name}</option>)}</datalist>
          <Field label="Mã lớp"><input required maxLength={40} value={form.section_code} placeholder="IT3090-01" onChange={e => setForm({ ...form, section_code: e.target.value })} /></Field>
          <DetailFields value={form} onChange={details => setForm({ ...form, ...details })} />
        </CheckedForm>
      )}
      {!(list.data && all.length === 0) && <div className="tr-filters" role="search" aria-label="Lọc lớp học phần">
        <SearchField label="Tìm lớp" value={filters.course} placeholder="Học phần hoặc mã lớp" onChange={course => setFilters({ ...filters, course })} />
        <Field label="Bộ môn"><select value={filters.department} onChange={e => setFilters({ ...filters, department: e.target.value })}>
          <option value="">Tất cả</option>{(departments.data ?? []).map(d => <option key={d.code} value={d.code}>{d.name.replace(/^Bộ môn\s+|\s*\(mô phỏng\)$/gi, "")}</option>)}</select></Field>
        <Field label="Giảng viên"><select value={filters.assigned} onChange={e => setFilters({ ...filters, assigned: e.target.value as SectionFilters["assigned"] })}>
          <option value="">Tất cả</option><option value="yes">Đã phân công</option><option value="no">Chưa phân công</option></select></Field>
        <Field label="Chỗ trống"><select value={filters.seats} onChange={e => setFilters({ ...filters, seats: e.target.value as SectionFilters["seats"] })}>
          <option value="">Tất cả</option><option value="free">Còn chỗ</option><option value="full">Đã đủ</option></select></Field>
      </div>}
      {filtered && list.data && <p className="campus-note" role="status">{matching.length} lớp khớp. <button type="button" className="campus-text-button" onClick={() => setFilters(NO_FILTER)}>Bỏ lọc</button></p>}
      {list.loading && !list.data ? <Loading label="Đang tải lớp học phần…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        rows.length === 0 ? <Empty>{all.length ? "Không có lớp học phần nào khớp bộ lọc." : "Học kỳ chưa có lớp học phần nào."}</Empty> : (
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Lớp</th><th scope="col">Lịch học</th><th scope="col">Giảng viên</th><th scope="col">Sĩ số</th>{editable && <th scope="col"><span className="sr-only">Thao tác</span></th>}</tr></thead>
            <tbody>{rows.map(s => {
              const times = meetingTexts(s, unit);
              const open = acting?.id === s.id ? acting : null;
              return (
                <React.Fragment key={s.id}>
                  <tr data-open={open ? "" : undefined} data-muted={s.status === "CANCELLED" ? "" : undefined}>
                    <th scope="row">{s.course_name}
                      <small>{sectionName(s)}{s.target_classes.length > 0 && ` cho ${s.target_classes.join(", ")}`}{s.from_wishes ? ", mở theo nguyện vọng" : ""}</small>
                      {(s.status !== "OPEN" || s.delivery === "ONLINE" || !!s.concentrated) && <span className="tr-tags">
                        {s.status !== "OPEN" && <span className="campus-pill" data-tone={s.status === "CANCELLED" ? "danger" : "neutral"}>{SECTION_STATUS_LABEL[s.status]}</span>}
                        {s.delivery === "ONLINE" && <span className="campus-pill">Trực tuyến</span>}
                        {!!s.concentrated && <span className="campus-pill">Học tập trung</span>}
                      </span>}
                    </th>
                    <td data-label="Lịch học">{times.length ? times.map(text => <span key={text} className="tr-line">{text}</span>) : <span className="campus-warn">Chưa xếp lịch</span>}</td>
                    <td data-label="Giảng viên">{s.lecturer_name || <span className="campus-warn">Chưa phân công</span>}</td>
                    <td data-label="Sĩ số"><Seats section={s} /></td>
                    {editable && <td>{s.status !== "CANCELLED" && !open && (
                      <div className="tr-row-actions">
                        <button type="button" className="campus-text-button" onClick={() => act(s.id, "edit")}>Sửa<span className="sr-only"> {sectionName(s)}</span></button>
                        <button type="button" className="campus-text-button" onClick={() => act(s.id, "enrol")}>Ghi danh lớp<span className="sr-only"> vào {sectionName(s)}</span></button>
                        <button type="button" className="campus-text-button" data-tone="danger" onClick={() => act(s.id, "cancel")}>Hủy lớp<span className="sr-only"> {sectionName(s)}</span></button>
                      </div>
                    )}</td>}
                  </tr>
                  {open && (
                    <tr className="tr-form-row"><td colSpan={5}>
                      <WriteOutcome error={write.error} findings={write.findings} />
                      {open.kind === "edit" ? (
                        <EditForm section={s} busy={write.busy} onSave={next => void edit(s, next)} onClose={() => setActing(null)} />
                      ) : open.kind === "enrol" ? (
                        <CheckedForm label={`Ghi danh vào ${sectionName(s)}`} title={`Ghi danh cả lớp vào ${sectionName(s)}`} submit="Ghi danh" busy={write.busy} onSubmit={() => void enrol(s, open.value)} onClose={() => setActing(null)}>
                          <Field label="Mã lớp sinh viên" hint={`Còn ${Math.max(0, seatsLeft(s))} chỗ.`}><input required value={open.value} placeholder={s.target_classes[0] ?? "71KHMT1"} autoCapitalize="characters" onChange={e => setActing({ ...open, value: e.target.value })} /></Field>
                        </CheckedForm>
                      ) : (
                        <CheckedForm label={`Hủy lớp ${sectionName(s)}`} title={`Hủy lớp ${sectionName(s)}`} submit="Hủy lớp" danger busy={write.busy} onSubmit={() => void cancel(s, open.value)} onClose={() => setActing(null)}
                          note={s.active ? `${s.active} sinh viên đang đăng ký sẽ nhận lý do này.` : "Lớp chưa có sinh viên nào đăng ký."}>
                          <Field label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} wide><textarea required data-min={NOTE_MIN} rows={2} value={open.value} onChange={e => setActing({ ...open, value: e.target.value })} /></Field>
                        </CheckedForm>
                      )}
                    </td></tr>
                  )}
                </React.Fragment>
              );
            })}</tbody>
          </table>
        )}
    </section>
  );
}

/** What can still be changed once a section exists: its course and code stay, because people know it by them. */
type SectionDetails = { capacity: number; delivery: TrainingSection["delivery"]; concentrated: boolean; target_classes: string };
const NEW_SECTION: SectionDetails = { capacity: 60, delivery: "ONSITE", concentrated: false, target_classes: "" };
const detailsOf = (s: TrainingSection): SectionDetails => ({ capacity: s.capacity, delivery: s.delivery, concentrated: !!s.concentrated, target_classes: s.target_classes.join(", ") });

function DetailFields({ value, taken = 0, onChange }: { value: SectionDetails; taken?: number; onChange: (next: SectionDetails) => void }) {
  const set = (part: Partial<SectionDetails>) => onChange({ ...value, ...part });
  return (
    <>
      <Field label="Sĩ số tối đa" hint={taken ? `Đang có ${taken} sinh viên.` : undefined}><input type="number" required min={Math.max(1, taken)} max={500} value={value.capacity || ""} onChange={e => set({ capacity: Number(e.target.value) })} /></Field>
      <Field label="Hình thức"><select value={value.delivery} onChange={e => set({ delivery: e.target.value as SectionDetails["delivery"] })}>
        <option value="ONSITE">Trực tiếp</option><option value="ONLINE">Trực tuyến</option></select></Field>
      <Field wide label={<>Lớp sinh viên <small>(không bắt buộc)</small></>} hint="Nhiều lớp thì cách nhau bằng dấu phẩy."><input value={value.target_classes} placeholder="71KHMT1, 71KHMT2" onChange={e => set({ target_classes: e.target.value })} /></Field>
      <label className="campus-check" data-wide><input type="checkbox" checked={value.concentrated} onChange={e => set({ concentrated: e.target.checked })} />
        <span>Học tập trung<small>Tối đa 15 giờ mỗi tuần, 4 giờ mỗi ngày (Điều 6.4).</small></span></label>
    </>
  );
}

function EditForm({ section, busy, onSave, onClose }: { section: TrainingSection; busy: boolean; onSave: (next: SectionDetails) => void; onClose: () => void }) {
  const [value, setValue] = useState(() => detailsOf(section));
  return (
    <CheckedForm label={`Sửa lớp ${sectionName(section)}`} title={`Sửa lớp ${sectionName(section)}`} submit="Lưu lớp" busy={busy} onSubmit={() => onSave(value)} onClose={onClose}>
      <DetailFields value={value} taken={section.active ?? 0} onChange={setValue} />
    </CheckedForm>
  );
}
