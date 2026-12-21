"use client";

// Tab 4 (plan item 5): sections of the term with filters (course, department, assigned or not, seats), new sections,
// enrolling a whole administrative class into a section, and cancelling a section with a reason (before finalizing).
import React, { useState } from "react";
import { SECTION_STATUS_LABEL, trainingApi, type TrainingSection } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { codes, Empty, Loading, LoadError, NOTE_MIN, useLoad, useTrainingWrite, WriteOutcome } from "../shared";

export interface SectionFilters { course: string; department: string; assigned: "" | "yes" | "no"; seats: "" | "full" | "free" }
export function filterSections(list: TrainingSection[], f: SectionFilters): TrainingSection[] {
  const course = f.course.trim().toLowerCase();
  return list.filter(s => (!course || `${s.course_code} ${s.course_name} ${s.section_code}`.toLowerCase().includes(course))
    && (!f.department || s.department_code === f.department)
    && (!f.assigned || (f.assigned === "yes") === !!s.lecturer_subject_id)
    && (!f.seats || (f.seats === "full") === ((s.seats_left ?? s.capacity - (s.active ?? 0)) <= 0)));
}

export function SectionsTab({ term }: OfficeContext) {
  const [filters, setFilters] = useState<SectionFilters>({ course: "", department: "", assigned: "", seats: "" });
  const list = useLoad(term ? `sections:${term.id}` : null, () => trainingApi.sections(term!.id));
  const departments = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [form, setForm] = useState({ course_code: "", section_code: "", capacity: 60, delivery: "ONSITE" as "ONSITE" | "ONLINE", concentrated: false, target_classes: "" });
  const [classFor, setClassFor] = useState<Record<string, string>>({});
  const [cancelling, setCancelling] = useState<{ id: string; reason: string } | null>(null);

  if (!term) return <NeedTerm term={term} />;
  const editable = term.status !== "FINALIZED";

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = { ...form, course_code: form.course_code.trim().toUpperCase(), section_code: form.section_code.trim(), target_classes: codes(form.target_classes) };
    const done = await write.run(trainingApi.createSection(term.id, body), {
      title: "Mở lớp học phần?", confirmLabel: "Mở lớp",
      details: [{ label: "Lớp", value: `${body.course_code} ${body.section_code}` }, { label: "Sĩ số tối đa", value: String(body.capacity) },
        { label: "Lớp hành chính", value: body.target_classes.join(", ") || "—" }],
    });
    if (done) { setForm(f => ({ ...f, section_code: "", target_classes: "" })); list.reload(); }
  };
  const enrol = async (section: TrainingSection) => {
    const classCode = (classFor[section.id] ?? "").trim().toUpperCase();
    if (!classCode) return;
    const done = await write.run(trainingApi.enrolClass(section.id, classCode), {
      title: "Ghi danh cả lớp hành chính?", confirmLabel: "Ghi danh",
      details: [{ label: "Lớp học phần", value: `${section.course_code} ${section.section_code}` }, { label: "Lớp hành chính", value: classCode }],
    });
    if (done) { setClassFor(m => ({ ...m, [section.id]: "" })); list.reload(); }
  };
  const cancel = async (section: TrainingSection) => {
    if (!cancelling || cancelling.reason.trim().length < NOTE_MIN) return;
    const done = await write.run(trainingApi.cancelSection(section.id, cancelling.reason.trim()), {
      title: "Hủy lớp học phần?", confirmLabel: "Hủy lớp", destructive: true,
      description: "Sinh viên đã đăng ký và giảng viên của lớp sẽ được báo kèm lý do.",
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code}` }, { label: "Đang đăng ký", value: String(section.active ?? 0) },
        { label: "Lý do", value: cancelling.reason.trim() }],
    });
    if (done) { setCancelling(null); list.reload(); }
  };

  const rows = filterSections(list.data ?? [], filters);
  return (
    <div className="space-y-3">
      <WriteOutcome error={write.error} findings={write.findings} />
      <div className="flex flex-wrap items-end gap-2" role="search" aria-label="Lọc lớp học phần">
        <label className="text-sm">Học phần<input value={filters.course} onChange={e => setFilters({ ...filters, course: e.target.value })} placeholder="Mã, tên hoặc mã lớp" /></label>
        <label className="text-sm">Bộ môn<select value={filters.department} onChange={e => setFilters({ ...filters, department: e.target.value })}>
          <option value="">Tất cả</option>{(departments.data ?? []).map(d => <option key={d.code} value={d.code}>{d.name}</option>)}</select></label>
        <label className="text-sm">Phân công<select value={filters.assigned} onChange={e => setFilters({ ...filters, assigned: e.target.value as SectionFilters["assigned"] })}>
          <option value="">Tất cả</option><option value="yes">Đã có giảng viên</option><option value="no">Chưa có giảng viên</option></select></label>
        <label className="text-sm">Sĩ số<select value={filters.seats} onChange={e => setFilters({ ...filters, seats: e.target.value as SectionFilters["seats"] })}>
          <option value="">Tất cả</option><option value="free">Còn chỗ</option><option value="full">Đã đủ</option></select></label>
      </div>
      {list.loading ? <Loading label="Đang tải lớp học phần…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        rows.length === 0 ? <Empty>{(list.data ?? []).length ? "Không có lớp học phần nào khớp bộ lọc." : "Học kỳ chưa có lớp học phần nào."}</Empty> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Lớp</th><th>Học phần</th><th>Sĩ số</th><th>Hình thức</th><th>Giảng viên</th><th>Lớp hành chính</th><th>Buổi</th><th>Trạng thái</th>{editable && <th>Thao tác</th>}</tr></thead>
            <tbody>{rows.map(s => (
              <tr key={s.id}>
                <td>{s.section_code}{s.from_wishes ? <span className="block text-xs">Mở từ nguyện vọng</span> : null}</td>
                <td>{s.course_code} {s.course_name}{s.credits !== undefined && <span className="block text-xs">{s.credits} TC · {s.department_code || "chưa có bộ môn"}</span>}</td>
                <td>{s.active ?? 0}/{s.capacity}</td>
                <td>{s.delivery === "ONLINE" ? "Trực tuyến" : "Trực tiếp"}{s.concentrated ? ", tập trung" : ""}</td>
                <td>{s.lecturer_name ?? <span className="text-amber-700 dark:text-amber-300">Chưa phân công</span>}</td>
                <td>{s.target_classes.join(", ") || "—"}</td>
                <td>{s.meetings?.length ?? 0}</td>
                <td>{SECTION_STATUS_LABEL[s.status]}</td>
                {editable && <td>{s.status !== "CANCELLED" && (
                  <div className="flex flex-wrap items-center gap-1">
                    <input aria-label={`Lớp hành chính ghi danh vào ${s.section_code}`} className="w-24" value={classFor[s.id] ?? ""} placeholder="Lớp HC"
                      onChange={e => setClassFor(m => ({ ...m, [s.id]: e.target.value }))} />
                    <button type="button" className="fluent-btn-secondary" disabled={write.busy || !(classFor[s.id] ?? "").trim()} onClick={() => enrol(s)}>Ghi danh</button>
                    {cancelling?.id === s.id ? (
                      <>
                        <input aria-label={`Lý do hủy lớp ${s.section_code}`} value={cancelling.reason} placeholder={`Lý do (ít nhất ${NOTE_MIN} ký tự)`}
                          onChange={e => setCancelling({ id: s.id, reason: e.target.value })} />
                        <button type="button" className="fluent-btn-secondary" disabled={write.busy || cancelling.reason.trim().length < NOTE_MIN} onClick={() => cancel(s)}>Gửi hủy lớp</button>
                      </>
                    ) : <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => setCancelling({ id: s.id, reason: "" })}>Hủy lớp</button>}
                  </div>
                )}</td>}
              </tr>
            ))}</tbody>
          </table>
        )}
      {editable && (
        <form className="campus-card grid gap-2 sm:grid-cols-3" onSubmit={add} aria-label="Mở lớp học phần">
          <h2 className="text-base font-semibold sm:col-span-3">Mở lớp học phần</h2>
          <label className="text-sm">Mã học phần<input required value={form.course_code} onChange={e => setForm({ ...form, course_code: e.target.value })} /></label>
          <label className="text-sm">Mã lớp<input required value={form.section_code} onChange={e => setForm({ ...form, section_code: e.target.value })} /></label>
          <label className="text-sm">Sĩ số tối đa<input type="number" min={1} max={500} value={form.capacity} onChange={e => setForm({ ...form, capacity: Number(e.target.value) })} /></label>
          <label className="text-sm">Hình thức<select value={form.delivery} onChange={e => setForm({ ...form, delivery: e.target.value as "ONSITE" | "ONLINE" })}>
            <option value="ONSITE">Trực tiếp</option><option value="ONLINE">Trực tuyến</option></select></label>
          <label className="text-sm">Lớp hành chính<input value={form.target_classes} placeholder="71KHMT1, 71KHMT2" onChange={e => setForm({ ...form, target_classes: e.target.value })} /></label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.concentrated} onChange={e => setForm({ ...form, concentrated: e.target.checked })} />
            Học tập trung (≤ 15 giờ/tuần, ≤ 4 giờ/ngày, Điều 6.4)</label>
          <button type="submit" className="fluent-btn-primary sm:w-max" disabled={write.busy}>Mở lớp</button>
        </form>
      )}
    </div>
  );
}
