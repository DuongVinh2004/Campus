"use client";

// Tab 3: curricula, courses and departments. A curriculum is imported from the original KHGD PDF of the document catalog:
// the preview says what will be written (and lists the rows with their source page when the API returns them); a PDF
// that cannot be read is refused with the reason. Nothing is saved until the confirmation. The prerequisite / prior /
// corequisite arrows of the curriculum diagram are not machine-readable, so they are entered by hand with their page.
import React, { useState } from "react";
import {
  ROOM_KIND_LABEL, hasBlock, newIdempotencyKey, trainingApi, trainingErrorMessage,
  importView, type Curriculum, type CurriculumItem, type ImportPreview, type TrainingCourse,
} from "@/lib/training-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { codes, Empty, FindingList, Loading, LoadError, useLoad, useTrainingWrite, WriteOutcome } from "../shared";

type Part = "curricula" | "courses" | "departments";
const DEGREE_LABEL: Record<string, string> = { CU_NHAN: "Cử nhân", KY_SU: "Kỹ sư", KTS: "Kiến trúc sư" };

export function CatalogTab() {
  const [part, setPart] = useState<Part>("curricula");
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Danh mục">
        {([["curricula", "Chương trình (KHGD)"], ["courses", "Học phần"], ["departments", "Bộ môn"]] as const).map(([key, label]) => (
          <button key={key} type="button" aria-pressed={part === key} className={part === key ? "fluent-btn-primary" : "fluent-btn-secondary"}
            onClick={() => setPart(key)}>{label}</button>
        ))}
      </div>
      {part === "courses" && <Courses />}
      {part === "departments" && <Departments />}
      {part === "curricula" && <Curricula />}
    </div>
  );
}

function Courses() {
  const list = useLoad("courses", () => trainingApi.courses());
  const departments = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [q, setQ] = useState("");
  const empty = { code: "", name: "", credits: 3, department_code: "", counts_toward_credits: true, room_kind: "lecture" };
  const [form, setForm] = useState(empty);

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    const done = await write.run(trainingApi.createCourse({ ...form, code: form.code.trim().toUpperCase(), name: form.name.trim() }), {
      title: "Thêm học phần?", confirmLabel: "Thêm", details: [{ label: "Học phần", value: `${form.code} ${form.name}` }, { label: "Tín chỉ", value: String(form.credits) }],
    });
    if (done) { setForm(empty); list.reload(); }
  };
  const remove = async (course: TrainingCourse) => {
    const done = await write.run(trainingApi.deleteCourse(course.id), {
      title: "Xóa học phần khỏi danh mục?", confirmLabel: "Xóa", destructive: true,
      description: "Học phần đang có lớp hoặc nằm trong chương trình thì không xóa được.",
      details: [{ label: "Học phần", value: `${course.code} ${course.name}` }],
    });
    if (done) list.reload();
  };

  if (list.loading) return <Loading label="Đang tải học phần…" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const rows = (list.data ?? []).filter(c => !q || `${c.code} ${c.name}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-3">
      <WriteOutcome error={write.error} findings={write.findings} />
      <label className="text-sm">Tìm học phần <input value={q} onChange={e => setQ(e.target.value)} placeholder="Mã hoặc tên" /></label>
      {rows.length === 0 ? <Empty>{q ? "Không có học phần nào khớp." : "Chưa có học phần nào."}</Empty> : (
        <table className="campus-table w-full text-sm">
          <thead><tr><th>Mã</th><th>Tên</th><th>TC</th><th>Bộ môn</th><th>Tính tích lũy</th><th>Loại phòng</th><th /></tr></thead>
          <tbody>{rows.map(c => (
            <tr key={c.id}><td>{c.code}</td><td>{c.name}</td><td>{c.credits}</td><td>{c.department_code || <span className="text-amber-700 dark:text-amber-300">Chưa có</span>}</td>
              <td>{c.counts_toward_credits ? "Có" : "Không (cấp chứng chỉ)"}</td><td>{c.room_kind ? ROOM_KIND_LABEL[c.room_kind] ?? c.room_kind : "—"}</td>
              <td><button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => remove(c)}>Xóa</button></td></tr>
          ))}</tbody>
        </table>
      )}
      <form className="campus-card grid gap-2 sm:grid-cols-3" onSubmit={add} aria-label="Thêm học phần">
        <label className="text-sm">Mã<input required value={form.code} onChange={e => setForm({ ...form, code: e.target.value })} /></label>
        <label className="text-sm">Tên<input required value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
        <label className="text-sm">Tín chỉ<input type="number" min={0} max={20} value={form.credits} onChange={e => setForm({ ...form, credits: Number(e.target.value) })} /></label>
        <label className="text-sm">Bộ môn<select required value={form.department_code} onChange={e => setForm({ ...form, department_code: e.target.value })}>
          <option value="">Chọn bộ môn</option>
          {(departments.data ?? []).map(d => <option key={d.code} value={d.code}>{d.name}</option>)}</select></label>
        <label className="text-sm">Loại phòng<select value={form.room_kind} onChange={e => setForm({ ...form, room_kind: e.target.value })}>
          {Object.entries(ROOM_KIND_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.counts_toward_credits}
          onChange={e => setForm({ ...form, counts_toward_credits: e.target.checked })} />Tính tín chỉ tích lũy (bỏ chọn cho học phần cấp chứng chỉ, Điều 3)</label>
        <button type="submit" className="fluent-btn-primary sm:w-max" disabled={write.busy}>Thêm học phần</button>
      </form>
    </div>
  );
}

function Departments() {
  const list = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [form, setForm] = useState({ code: "", name: "", faculty_code: "" });
  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    const done = await write.run(trainingApi.createDepartment({ code: form.code.trim().toUpperCase(), name: form.name.trim(), faculty_code: form.faculty_code.trim() || undefined }), {
      title: "Thêm bộ môn?", confirmLabel: "Thêm", details: [{ label: "Bộ môn", value: `${form.code} ${form.name}` }],
    });
    if (done) { setForm({ code: "", name: "", faculty_code: "" }); list.reload(); }
  };
  if (list.loading) return <Loading inline label="Đang tải bộ môn…" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const rows = list.data ?? [];
  return (
    <div className="space-y-3">
      <WriteOutcome error={write.error} findings={write.findings} />
      {rows.length === 0 ? <Empty>Chưa có bộ môn nào.</Empty> : (
        <table className="campus-table w-full text-sm">
          <thead><tr><th>Mã</th><th>Tên</th><th>Khoa</th><th>Nguồn</th></tr></thead>
          <tbody>{rows.map(d => <tr key={d.code}><td>{d.code}</td><td>{d.name}</td><td>{d.faculty_code || "—"}</td><td>{d.simulated ? "Mô phỏng" : "—"}</td></tr>)}</tbody>
        </table>
      )}
      <form className="campus-card grid gap-2 sm:grid-cols-4" onSubmit={add} aria-label="Thêm bộ môn">
        <label className="text-sm">Mã<input required value={form.code} onChange={e => setForm({ ...form, code: e.target.value })} /></label>
        <label className="text-sm">Tên<input required value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
        <label className="text-sm">Mã khoa<input value={form.faculty_code} onChange={e => setForm({ ...form, faculty_code: e.target.value })} /></label>
        <button type="submit" className="fluent-btn-primary sm:w-max" disabled={write.busy}>Thêm bộ môn</button>
      </form>
    </div>
  );
}

function Curricula() {
  const list = useLoad("curricula", () => trainingApi.curricula());
  const confirm = useConfirm();
  const [form, setForm] = useState({ catalog_id: "", program_code: "", cohort: "", degree: "" });
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const read = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true); setError(null); setNotice(null); setPreview(null);
    try {
      setPreview(await trainingApi.importCurriculumPreview({ catalog_id: form.catalog_id.trim(), program_code: form.program_code.trim().toUpperCase(),
        cohort: form.cohort.trim().toUpperCase(), ...(form.degree ? { degree: form.degree } : {}) }));
    } catch (caught) { setError(trainingErrorMessage(caught, "Không đọc được văn bản kế hoạch giảng dạy.")); }
    finally { setBusy(false); }
  };
  const save = async () => {
    if (!preview) return;
    const accepted = await confirm({
      title: "Nhập chương trình đào tạo?", confirmLabel: "Nhập",
      description: <>{preview.effects.map((line, index) => <span key={index} className="block">• {line}</span>)}</>,
      details: [{ label: "Ngành, khóa", value: `${form.program_code} ${form.cohort}` }, { label: "Văn bản", value: form.catalog_id }],
    });
    if (!accepted) return;
    setBusy(true); setError(null);
    try {
      await trainingApi.importCurriculum(preview.preview_id, newIdempotencyKey());
      setNotice(`Đã nhập chương trình ${form.program_code} ${form.cohort}.`); setPreview(null); list.reload();
    } catch (caught) { setError(trainingErrorMessage(caught)); }
    finally { setBusy(false); }
  };

  return (
    <div className="space-y-3">
      <form className="campus-card grid gap-2 sm:grid-cols-5" onSubmit={read} aria-label="Nhập từ kế hoạch giảng dạy">
        <h2 className="text-base font-semibold sm:col-span-5">Nhập từ kế hoạch giảng dạy (KHGD)</h2>
        <label className="text-sm">Mã văn bản trong kho tài liệu<input required value={form.catalog_id} placeholder="Mã văn bản KHGD"
          onChange={e => setForm({ ...form, catalog_id: e.target.value })} /></label>
        <label className="text-sm">Mã ngành<input required value={form.program_code} placeholder="KHMT" onChange={e => setForm({ ...form, program_code: e.target.value })} /></label>
        <label className="text-sm">Khóa<input required value={form.cohort} placeholder="K71" onChange={e => setForm({ ...form, cohort: e.target.value })} /></label>
        <label className="text-sm">Trình độ<select value={form.degree} onChange={e => setForm({ ...form, degree: e.target.value })}>
          <option value="">Đọc từ văn bản</option>{Object.entries(DEGREE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <button type="submit" className="fluent-btn-secondary sm:w-max sm:self-end" disabled={busy}>Xem trước</button>
      </form>
      {error && <p role="alert" className="campus-alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {preview && (
        <section className="campus-card space-y-2" aria-label="Xem trước khi nhập">
          <h3 className="text-sm font-semibold">Xem trước: chưa có gì được lưu</h3>
          <ul className="text-sm">{preview.effects.map((line, index) => <li key={index}>• {line}</li>)}</ul>
          <FindingList findings={preview.findings ?? []} />
          <ImportRows preview={preview} />
          <button type="button" className="fluent-btn-primary" disabled={busy || !preview.can_confirm || hasBlock(preview.findings)} onClick={save}>Xác nhận nhập</button>
        </section>
      )}
      {list.loading ? <Loading label="Đang tải chương trình…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        (list.data ?? []).length === 0 ? <Empty>Chưa có chương trình đào tạo nào.</Empty> : (
          <ul className="space-y-2">{list.data!.map(c => (
            <li key={c.id} className="campus-card">
              <button type="button" className="text-left font-semibold" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? null : c.id)}>
                {c.program_code} {c.cohort} · {DEGREE_LABEL[c.degree] ?? c.degree} · {c.semesters} học kỳ · {c.total_credits} tín chỉ
                {c.simulated ? " · mô phỏng" : c.source_catalog_id ? ` · từ KHGD ${c.source_catalog_id}` : ""}</button>
              {open === c.id && <CurriculumItems curriculum={c} onSaved={list.reload} />}
            </li>
          ))}</ul>
        )}
    </div>
  );
}

function CurriculumItems({ curriculum, onSaved }: { curriculum: Curriculum; onSaved: () => void }) {
  const write = useTrainingWrite();
  const [editing, setEditing] = useState<CurriculumItem | null>(null);
  const [form, setForm] = useState({ prerequisites: "", priors: "", corequisites: "", source_page: "" });
  const rows = curriculum.items ?? [];
  const start = (item: CurriculumItem) => {
    setEditing(item);
    setForm({ prerequisites: item.prerequisites.join(", "), priors: item.priors.join(", "), corequisites: item.corequisites.join(", "),
      source_page: item.source_page ? String(item.source_page) : "" });
  };
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    const body = { prerequisites: codes(form.prerequisites), priors: codes(form.priors), corequisites: codes(form.corequisites), source_page: form.source_page ? Number(form.source_page) : null };
    const done = await write.run(trainingApi.updateCurriculumItem(curriculum.id, editing.id, body), {
      title: `Lưu quan hệ của ${editing.course_code}?`, confirmLabel: "Lưu",
      details: [{ label: "Tiên quyết", value: body.prerequisites.join(", ") || "—" }, { label: "Học trước", value: body.priors.join(", ") || "—" },
        { label: "Song hành", value: body.corequisites.join(", ") || "—" }, { label: "Trang nguồn", value: body.source_page ? `tr. ${body.source_page}` : "—" }],
    });
    if (done) { setEditing(null); onSaved(); }
  };
  if (!rows.length) return <p className="text-sm" data-testid="empty">Chương trình chưa có học phần.</p>;
  return (
    <div className="mt-2 space-y-2">
      <WriteOutcome error={write.error} findings={write.findings} />
      <table className="campus-table w-full text-sm">
        <thead><tr><th>Kỳ</th><th>Học phần</th><th>TC</th><th>Tiên quyết</th><th>Học trước</th><th>Song hành</th><th>Trang</th><th /></tr></thead>
        <tbody>{rows.map(item => (
          <tr key={item.id}><td>{item.semester_no}</td><td>{item.course_code} {item.course_name}</td>
            <td>{item.credits}{item.counts_toward_credits === 0 || item.counts_toward_credits === false ? " (chứng chỉ)" : ""}</td>
            <td>{item.prerequisites.join(", ") || "—"}</td><td>{item.priors.join(", ") || "—"}</td><td>{item.corequisites.join(", ") || "—"}</td>
            <td>{item.source_page ? `tr. ${item.source_page}` : "—"}</td>
            <td><button type="button" className="fluent-btn-secondary" onClick={() => start(item)}>Sửa quan hệ</button></td></tr>
        ))}</tbody>
      </table>
      {editing && (
        <form className="grid gap-2 sm:grid-cols-4" onSubmit={save} aria-label={`Quan hệ của ${editing.course_code}`}>
          <label className="text-sm">Tiên quyết<input value={form.prerequisites} onChange={e => setForm({ ...form, prerequisites: e.target.value })} placeholder="Mã, cách nhau bằng dấu phẩy" /></label>
          <label className="text-sm">Học trước<input value={form.priors} onChange={e => setForm({ ...form, priors: e.target.value })} /></label>
          <label className="text-sm">Song hành<input value={form.corequisites} onChange={e => setForm({ ...form, corequisites: e.target.value })} /></label>
          <label className="text-sm">Trang nguồn (sơ đồ)<input type="number" min={1} required value={form.source_page} onChange={e => setForm({ ...form, source_page: e.target.value })} /></label>
          <div className="flex gap-2 sm:col-span-4">
            <button type="submit" className="fluent-btn-primary" disabled={write.busy}>Lưu quan hệ</button>
            <button type="button" className="fluent-btn-secondary" onClick={() => setEditing(null)}>Bỏ</button>
          </div>
        </form>
      )}
    </div>
  );
}

/** The lines read from the KHGD with their source page, before anything is saved; certificate courses (not counted toward credits) are marked. */
function ImportRows({ preview }: { preview: ImportPreview }) {
  const { rows, semesterTotals, totalCredits } = importView(preview);
  if (rows.length === 0) return <p className="text-sm" data-testid="empty">Bản xem trước không kèm danh sách học phần.</p>;
  const notCounted = rows.filter(r => !counts(r)).length;
  return (
    <div className="space-y-1">
      <p className="text-sm" data-testid="import-summary">
        {rows.length} học phần{notCounted ? `, trong đó ${notCounted} học phần không tính tín chỉ tích lũy` : ""}
        {totalCredits !== null ? ` · tổng ${totalCredits} tín chỉ` : ""}
        {semesterTotals.length ? ` · theo kỳ: ${semesterTotals.map((n, i) => `kỳ ${i + 1}: ${n}`).join(", ")}` : ""}.
      </p>
      <div className="max-h-96 overflow-y-auto">
        <table className="campus-table w-full text-sm" aria-label="Học phần đọc từ KHGD">
          <thead><tr><th>Kỳ</th><th>Mã</th><th>Tên học phần</th><th>TC</th><th>Trang nguồn</th><th>Ghi chú</th></tr></thead>
          <tbody>{rows.map(row => (
            <tr key={`${row.semester_no}-${row.course_code}`} data-counted={counts(row) ? "yes" : "no"}>
              <td>{row.semester_no}</td><td>{row.course_code}</td><td>{row.course_name}</td><td>{row.credits}</td><td>tr. {row.source_page}</td>
              <td>{[!counts(row) && "Không tích lũy (chứng chỉ)", row.new_course && "Học phần mới"].filter(Boolean).join("; ") || "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
const counts = (row: { counts_toward_credits?: boolean | number }) => row.counts_toward_credits === undefined || !!row.counts_toward_credits;
