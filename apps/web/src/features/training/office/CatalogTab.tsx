"use client";

// Tab 3: curricula, courses and departments. A curriculum is imported from the original KHGD PDF of the document catalog:
// the preview says what will be written (and lists the rows with their source page when the API returns them); a PDF
// that cannot be read is refused with the reason. Nothing is saved until the confirmation. The prerequisite / prior /
// corequisite arrows of the curriculum diagram are not machine-readable, so they are entered by hand with their page.
import React, { useState } from "react";
import { ChevronDown, Pencil, Plus, Trash2 } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import {
  ROOM_KIND_LABEL, hasBlock, newIdempotencyKey, trainingApi, trainingErrorMessage,
  importView, type Curriculum, type CurriculumItem, type Department, type ImportPreview, type PlanDocument, type TrainingCourse,
} from "@/lib/training-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { changedOnly, codes, Empty, FindingList, Loading, LoadError, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm, SearchField } from "@/components/shared/fields";

type Part = "curricula" | "courses" | "departments";
const PARTS = [["curricula", "Chương trình"], ["courses", "Học phần"], ["departments", "Bộ môn"]] as const;
const DEGREE_LABEL: Record<string, string> = { CU_NHAN: "Cử nhân", KY_SU: "Kỹ sư", KTS: "Kiến trúc sư" };
const plain = (name: string) => name.replace(/^Bộ môn\s+|\s*\(mô phỏng\)\s*$/gi, "");

export function CatalogTab() {
  const [part, setPart] = useState<Part>("curricula");
  return (
    <>
      <div className="campus-segments tr-catalog" role="group" aria-label="Danh mục">
        {PARTS.map(([key, label]) => <button key={key} type="button" aria-pressed={part === key} onClick={() => setPart(key)}>{label}</button>)}
      </div>
      {part === "courses" && <Courses />}
      {part === "departments" && <Departments />}
      {part === "curricula" && <Curricula />}
    </>
  );
}

function Courses() {
  const list = useLoad("courses", () => trainingApi.courses());
  const departments = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const names = Object.fromEntries((departments.data ?? []).map(d => [d.code, plain(d.name)]));

  const close = () => { setAdding(false); setEditing(null); };
  const saved = () => { close(); list.reload(); };
  const remove = async (course: TrainingCourse) => {
    const done = await write.run(trainingApi.deleteCourse(course.id), {
      title: "Xóa học phần khỏi danh mục?", confirmLabel: "Xóa", destructive: true,
      description: "Học phần đang có lớp hoặc nằm trong chương trình thì không xóa được.",
    });
    if (done) list.reload();
  };

  if (list.loading && !list.data) return <Loading label="Đang tải học phần…" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const all = list.data ?? [];
  const rows = all.filter(c => c.id === editing || !q || `${c.code} ${c.name}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <section className="campus-panel" aria-label="Học phần">
      <div className="campus-panel-head">
        <h2>{all.length} học phần</h2>
        {!adding && <button type="button" className="campus-text-button" onClick={() => { write.clear(); setEditing(null); setAdding(true); }}><Plus size={18} aria-hidden="true" />Thêm học phần</button>}
      </div>
      {!editing && <WriteOutcome error={write.error} findings={write.findings} />}
      {adding && <CourseForm course={null} departments={departments.data ?? []} write={write} onDone={saved} onClose={close} />}
      <div className="tr-filters"><SearchField label="Tìm học phần" value={q} placeholder="Mã hoặc tên học phần" onChange={setQ} /></div>
      {rows.length === 0 ? <Empty>{q ? "Không có học phần nào khớp." : "Chưa có học phần nào."}</Empty> : (
        <table className="campus-table campus-rows">
          <thead><tr><th scope="col">Học phần</th><th scope="col">Tín chỉ</th><th scope="col">Bộ môn</th><th scope="col">Phòng</th><th scope="col"><span className="sr-only">Thao tác</span></th></tr></thead>
          <tbody>{rows.map(c => <React.Fragment key={c.id}>
            <tr data-open={editing === c.id ? "" : undefined}>
              <th scope="row">{c.name}<small>{c.code}{c.special ? ", học phần đặc thù" : ""}</small></th>
              <td data-label="Tín chỉ">{c.credits}{!c.counts_toward_credits && <small>Không tích lũy, cấp chứng chỉ</small>}</td>
              <td data-label="Bộ môn">{c.department_code ? names[c.department_code] ?? c.department_code : <span className="campus-warn">Chưa có bộ môn</span>}</td>
              <td data-label="Phòng" data-empty={c.room_kind ? undefined : ""}>{c.room_kind ? ROOM_KIND_LABEL[c.room_kind] ?? c.room_kind : "Không yêu cầu"}</td>
              <td>{editing !== c.id && <div className="tr-row-icons">
                <IconButton label={`Sửa ${c.name}`} icon={<Pencil size={18} />} disabled={write.busy} onClick={() => { write.clear(); setAdding(false); setEditing(c.id); }} />
                <IconButton label={`Xóa ${c.name}`} icon={<Trash2 size={18} />} variant="danger" disabled={write.busy} onClick={() => remove(c)} />
              </div>}</td>
            </tr>
            {editing === c.id && (
              <tr className="tr-form-row"><td colSpan={5}>
                <WriteOutcome error={write.error} findings={write.findings} />
                <CourseForm course={c} departments={departments.data ?? []} write={write} onDone={saved} onClose={close} />
              </td></tr>
            )}
          </React.Fragment>)}</tbody>
        </table>
      )}
    </section>
  );
}

function CourseForm({ course, departments, write, onDone, onClose }: {
  course: TrainingCourse | null; departments: Department[]; write: ReturnType<typeof useTrainingWrite>; onDone: () => void; onClose: () => void;
}) {
  const before = {
    name: course?.name ?? "", credits: course?.credits ?? 3, department_code: course?.department_code ?? "", room_kind: course ? course.room_kind ?? "" : "lecture",
    counts_toward_credits: course ? !!course.counts_toward_credits : true, special: !!course?.special,
  };
  const [form, setForm] = useState({ code: course?.code ?? "", ...before });
  const save = async () => {
    const { code, ...rest } = { ...form, name: form.name.trim() };
    const done = await write.run(course ? trainingApi.updateCourse(course.id, changedOnly(before, rest)) : trainingApi.createCourse({ code: code.trim().toUpperCase(), ...rest }), {
      title: course ? `Lưu học phần ${course.code}?` : "Thêm học phần?", confirmLabel: course ? "Lưu học phần" : "Thêm",
    });
    if (done) onDone();
  };
  return (
    <CheckedForm label={course ? "Sửa học phần" : "Thêm học phần"} title={course ? `Sửa ${course.name}` : "Thêm học phần"} submit={course ? "Lưu học phần" : "Thêm học phần"} busy={write.busy} onSubmit={save} onClose={onClose}>
      <Field label="Mã học phần" hint={course ? "Mã không đổi được." : undefined}><input required maxLength={20} value={form.code} disabled={!!course} autoCapitalize="characters" onChange={e => setForm({ ...form, code: e.target.value })} /></Field>
      <Field label="Tên học phần"><input required maxLength={200} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label="Số tín chỉ"><input type="number" required min={0} max={30} value={form.credits} onChange={e => setForm({ ...form, credits: Number(e.target.value) })} /></Field>
      <Field label="Bộ môn"><select required value={form.department_code} onChange={e => setForm({ ...form, department_code: e.target.value })}>
        <option value="">Chọn bộ môn</option>
        {departments.map(d => <option key={d.code} value={d.code}>{plain(d.name)}</option>)}</select></Field>
      <Field label="Loại phòng"><select value={form.room_kind} onChange={e => setForm({ ...form, room_kind: e.target.value })}>
        {!before.room_kind && <option value="">Không yêu cầu</option>}
        {Object.entries(ROOM_KIND_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></Field>
      <label className="campus-check" data-wide><input type="checkbox" checked={form.counts_toward_credits}
        onChange={e => setForm({ ...form, counts_toward_credits: e.target.checked })} /><span>Tính vào tín chỉ tích lũy<small>Bỏ chọn cho học phần cấp chứng chỉ (Điều 3).</small></span></label>
      <label className="campus-check" data-wide><input type="checkbox" checked={form.special}
        onChange={e => setForm({ ...form, special: e.target.checked })} /><span>Học phần đặc thù<small>Muốn xếp học tập trung thì cần quyết định của Hiệu trưởng (Điều 6.4).</small></span></label>
    </CheckedForm>
  );
}

function Departments() {
  const list = useLoad("departments", () => trainingApi.departments());
  const write = useTrainingWrite();
  const [adding, setAdding] = useState(false);
  const empty = { code: "", name: "", faculty_code: "" };
  const [form, setForm] = useState(empty);
  const add = async () => {
    const done = await write.run(trainingApi.createDepartment({ code: form.code.trim().toUpperCase(), name: form.name.trim(), faculty_code: form.faculty_code.trim() || undefined }), {
      title: "Thêm bộ môn?", confirmLabel: "Thêm",
    });
    if (done) { setForm(empty); setAdding(false); list.reload(); }
  };
  if (list.loading && !list.data) return <Loading label="Đang tải bộ môn…" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const rows = list.data ?? [];
  return (
    <section className="campus-panel" aria-label="Bộ môn">
      <div className="campus-panel-head">
        <h2>{rows.length} bộ môn</h2>
        {!adding && <button type="button" className="campus-text-button" onClick={() => { write.clear(); setAdding(true); }}><Plus size={18} aria-hidden="true" />Thêm bộ môn</button>}
      </div>
      <WriteOutcome error={write.error} findings={write.findings} />
      {adding && (
        <CheckedForm label="Thêm bộ môn" title="Thêm bộ môn" submit="Thêm bộ môn" busy={write.busy} onSubmit={add} onClose={() => setAdding(false)}>
          <Field label="Mã bộ môn"><input required maxLength={20} value={form.code} autoCapitalize="characters" onChange={e => setForm({ ...form, code: e.target.value })} /></Field>
          <Field label="Tên bộ môn"><input required maxLength={200} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label={<>Mã khoa <small>(không bắt buộc)</small></>}><input maxLength={20} value={form.faculty_code} onChange={e => setForm({ ...form, faculty_code: e.target.value })} /></Field>
        </CheckedForm>
      )}
      {rows.length === 0 ? <Empty>Chưa có bộ môn nào.</Empty> : (
        <table className="campus-table campus-rows">
          <thead><tr><th scope="col">Bộ môn</th><th scope="col">Mã</th><th scope="col">Khoa</th></tr></thead>
          <tbody>{rows.map(d => <tr key={d.code}><th scope="row">{plain(d.name)}{!!d.simulated && <small>Dữ liệu mô phỏng</small>}</th><td data-label="Mã">{d.code}</td><td data-label="Khoa">{d.faculty_code || "Chưa ghi"}</td></tr>)}</tbody>
        </table>
      )}
    </section>
  );
}

const cohortText = (cohort: string) => cohort === "K70_and_earlier" ? "K70 trở về trước" : cohort;

/** The documents by cohort, each with a name of its own (a programme can have more than one plan). */
function planNames(documents: PlanDocument[]): Map<string, { cohort: string; name: string }> {
  const seen = new Map<string, number>();
  return new Map(documents.map(d => {
    const nth = (seen.get(`${d.major}|${d.cohort}`) ?? 0) + 1;
    seen.set(`${d.major}|${d.cohort}`, nth);
    return [d.id, { cohort: cohortText(d.cohort), name: nth > 1 ? `${d.major} (bản ${nth})` : d.major }];
  }));
}

function Curricula() {
  const list = useLoad("curricula", () => trainingApi.curricula());
  const rows = list.data?.items ?? [], documents = list.data?.documents ?? [];
  const names = planNames(documents);
  const documentName = (id: string) => { const found = names.get(id); return found ? `${found.name}, ${found.cohort}` : id; };
  const confirm = useConfirm();
  const write = useTrainingWrite();
  const remove = async (curriculum: Curriculum) => {
    const done = await write.run(trainingApi.deleteCurriculum(curriculum.id), {
      title: `Xóa chương trình ${curriculum.program_code} ${curriculum.cohort}?`, confirmLabel: "Xóa", destructive: true,
    });
    if (done) list.reload();
  };
  const [form, setForm] = useState({ catalog_id: "", program_code: "", cohort: "", degree: "" });
  const [importing, setImporting] = useState(false);
  const [preview, setPreview] = useState<(ImportPreview & { name: string; document: string }) | null>(null); // named by what was read
  const fill = (patch: Partial<typeof form>) => { setForm({ ...form, ...patch }); setPreview(null); }; // what was read is not for this any more
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const read = async () => {
    setBusy(true); setError(null); setNotice(null); setPreview(null);
    const program_code = form.program_code.trim().toUpperCase(), cohort = form.cohort.trim().toUpperCase();
    try {
      const found = await trainingApi.importCurriculumPreview({ catalog_id: form.catalog_id.trim(), program_code, cohort, ...(form.degree ? { degree: form.degree } : {}) });
      setPreview({ ...found, name: `${program_code} ${cohort}`, document: documentName(form.catalog_id) });
    } catch (caught) { setError(trainingErrorMessage(caught, "Không đọc được văn bản kế hoạch giảng dạy.")); }
    finally { setBusy(false); }
  };
  const save = async () => {
    if (!preview) return;
    const accepted = await confirm({
      title: "Nhập chương trình đào tạo?", confirmLabel: "Nhập",
      description: <ul className="confirm-effects">{preview.effects.map((line, index) => <li key={index}>{line}</li>)}</ul>,
      details: [{ label: "Ngành, khóa", value: preview.name }, { label: "Văn bản", value: preview.document }],
    });
    if (!accepted) return;
    setBusy(true); setError(null);
    try {
      await trainingApi.importCurriculum(preview.preview_id, newIdempotencyKey());
      setNotice(`Đã nhập chương trình ${preview.name}.`); setPreview(null); setImporting(false); list.reload();
    } catch (caught) { setError(trainingErrorMessage(caught)); }
    finally { setBusy(false); }
  };

  return (
    <>
      {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      {importing ? (
        <section className="campus-panel">
          <h2>Nhập chương trình từ kế hoạch giảng dạy</h2>
          <CheckedForm label="Nhập từ kế hoạch giảng dạy" submit="Xem trước" busy={busy} onSubmit={read} onClose={() => { setImporting(false); setPreview(null); setError(null); }}
            note="Hệ thống đọc tệp PDF gốc trong kho tài liệu và cho xem trước. Chưa có gì được lưu cho đến khi bạn xác nhận.">
            {documents.length > 0 ? (
              <Field label="Kế hoạch giảng dạy" hint="Văn bản trong kho tài liệu, theo ngành và khóa." wide>
                <select required value={form.catalog_id} onChange={e => {
                  const cohort = documents.find(d => d.id === e.target.value)?.cohort ?? "";
                  fill({ catalog_id: e.target.value, cohort: /^K\d+$/.test(cohort) ? cohort : form.cohort });
                }}>
                  <option value="">Chọn văn bản</option>
                  {[...new Set(documents.map(d => cohortText(d.cohort)))].map(cohort => (
                    <optgroup key={cohort} label={`Khóa ${cohort}`}>
                      {documents.filter(d => cohortText(d.cohort) === cohort).map(d => <option key={d.id} value={d.id}>{names.get(d.id)!.name}</option>)}
                    </optgroup>
                  ))}
                </select></Field>
            ) : <Field label="Mã văn bản trong kho tài liệu"><input required value={form.catalog_id} onChange={e => fill({ catalog_id: e.target.value })} /></Field>}
            <Field label="Mã ngành"><input required value={form.program_code} placeholder="KHMT" autoCapitalize="characters" onChange={e => fill({ program_code: e.target.value })} /></Field>
            <Field label="Khóa"><input required value={form.cohort} placeholder="K71" autoCapitalize="characters" onChange={e => fill({ cohort: e.target.value })} /></Field>
            <Field label="Văn bằng"><select value={form.degree} onChange={e => fill({ degree: e.target.value })}>
              <option value="">Theo tài liệu</option>
              {Object.entries(DEGREE_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></Field>
          </CheckedForm>
          {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
          {preview && (
            <section className="tr-preview" aria-label="Xem trước khi nhập">
              <h3>Xem trước, chưa lưu</h3>
              <ul className="confirm-effects">{preview.effects.map((line, index) => <li key={index}>{line}</li>)}</ul>
              <FindingList findings={preview.findings ?? []} />
              <ImportRows preview={preview} />
              {preview.can_confirm && !hasBlock(preview.findings)
                ? <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={save}>Xác nhận nhập</button></div>
                : <p className="campus-field-error">Chưa nhập được vì còn mục “Phải sửa” ở trên.</p>}
            </section>
          )}
        </section>
      ) : (
        <section className="campus-panel" aria-label="Chương trình đào tạo">
          <div className="campus-panel-head">
            <h2>{list.data ? `${rows.length} chương trình đào tạo` : "Chương trình đào tạo"}</h2>
            <button type="button" className="campus-text-button" onClick={() => { setNotice(null); setImporting(true); }}><Plus size={18} aria-hidden="true" />Nhập chương trình</button>
          </div>
          <WriteOutcome error={write.error} findings={write.findings} />
          <p className="campus-note">Chương trình nhập từ kế hoạch giảng dạy gốc có ghi văn bản và trang nguồn.</p>
          {list.loading && !list.data ? <Loading label="Đang tải chương trình…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
            rows.length === 0 ? <Empty>Chưa có chương trình đào tạo nào.</Empty> : (
              <div className="campus-folds">{rows.map(c => (
                <details key={c.id}>
                  <summary>
                    <span><strong>Ngành {c.program_code}, khóa {c.cohort}</strong>
                      <small>{DEGREE_LABEL[c.degree] ?? c.degree}, {c.semesters} học kỳ, {c.total_credits} tín chỉ{c.simulated ? ", dữ liệu mô phỏng" : c.source_catalog_id ? `, theo kế hoạch giảng dạy ${names.has(c.source_catalog_id) ? documentName(c.source_catalog_id) : "gốc"}` : ""}</small></span>
                    <ChevronDown size={20} aria-hidden="true" />
                  </summary>
                  <CurriculumItems curriculum={c} onSaved={list.reload} />
                  <div className="campus-form-foot"><button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => remove(c)}><Trash2 size={18} aria-hidden="true" />Xóa chương trình</button></div>
                </details>
              ))}</div>
            )}
        </section>
      )}
    </>
  );
}

function CurriculumItems({ curriculum, onSaved }: { curriculum: Curriculum; onSaved: () => void }) {
  const write = useTrainingWrite();
  const [editing, setEditing] = useState<string | null>(null);
  const rows = curriculum.items ?? [];
  if (!rows.length) return <p className="campus-note" data-testid="empty">Chương trình chưa có học phần.</p>;
  const semesters = [...new Set(rows.map(r => r.semester_no))].sort((a, b) => a - b);
  return (
    <div className="tr-semesters">
      <WriteOutcome error={write.error} findings={write.findings} />
      {semesters.map(no => {
        const items = rows.filter(r => r.semester_no === no);
        return (
          <section key={no} aria-label={`Kỳ ${no}`}>
            <h3>Kỳ {no}<small>{items.filter(counts).reduce((n, r) => n + r.credits, 0)} tín chỉ</small></h3>
            <ul className="campus-entries">{items.map(item => (
              <li key={item.id} className="campus-entry">
                <div className="campus-entry-what">
                  <strong>{item.course_name || item.course_code}</strong>
                  <small>{item.course_code}, {item.credits} tín chỉ{counts(item) ? "" : " (cấp chứng chỉ, không tích lũy)"}{item.source_page ? `, trang ${item.source_page} của văn bản` : ""}</small>
                  {relations(item).map(([label, list]) => <span key={label}>{label}: {list.join(", ")}</span>)}
                </div>
                {editing !== item.id && <IconButton label={`Sửa điều kiện của ${item.course_name || item.course_code}`} icon={<Pencil size={18} />} onClick={() => { write.clear(); setEditing(item.id); }} />}
                {editing === item.id && <RelationForm curriculumId={curriculum.id} item={item} write={write} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); onSaved(); }} />}
              </li>
            ))}</ul>
          </section>
        );
      })}
    </div>
  );
}

const relations = (item: CurriculumItem) => ([["Tiên quyết", item.prerequisites], ["Học trước", item.priors], ["Song hành", item.corequisites]] as [string, string[]][]).filter(([, list]) => list.length > 0);

function RelationForm({ curriculumId, item, write, onClose, onSaved }: {
  curriculumId: string; item: CurriculumItem; write: ReturnType<typeof useTrainingWrite>; onClose: () => void; onSaved: () => void;
}) {
  const [form, setForm] = useState({ prerequisites: item.prerequisites.join(", "), priors: item.priors.join(", "), corequisites: item.corequisites.join(", "),
    source_page: item.source_page ? String(item.source_page) : "" });
  const save = async () => {
    const body = { prerequisites: codes(form.prerequisites), priors: codes(form.priors), corequisites: codes(form.corequisites), source_page: form.source_page.trim() };
    const done = await write.run(trainingApi.updateCurriculumItem(curriculumId, item.id, body), {
      title: `Lưu điều kiện của ${item.course_code}?`, confirmLabel: "Lưu",
      details: [{ label: "Tiên quyết", value: body.prerequisites.join(", ") || "Không có" }, { label: "Học trước", value: body.priors.join(", ") || "Không có" },
        { label: "Song hành", value: body.corequisites.join(", ") || "Không có" }, { label: "Trang nguồn", value: body.source_page ? `Trang ${body.source_page}` : "Không ghi" }],
    });
    if (done) onSaved();
  };
  return (
    <div className="campus-entry-form">
      <CheckedForm label={`Điều kiện của ${item.course_code}`} submit="Lưu điều kiện" busy={write.busy} onSubmit={save} onClose={onClose} note="Ghi mã học phần, cách nhau bằng dấu phẩy.">
        <Field label="Tiên quyết"><input value={form.prerequisites} onChange={e => setForm({ ...form, prerequisites: e.target.value })} /></Field>
        <Field label="Học trước"><input value={form.priors} onChange={e => setForm({ ...form, priors: e.target.value })} /></Field>
        <Field label="Song hành"><input value={form.corequisites} onChange={e => setForm({ ...form, corequisites: e.target.value })} /></Field>
        <Field label="Trang nguồn" hint="Trang có sơ đồ trong văn bản."><input type="number" min={1} required value={form.source_page} onChange={e => setForm({ ...form, source_page: e.target.value })} /></Field>
      </CheckedForm>
    </div>
  );
}

/** The lines read from the KHGD with their source page, before anything is saved; certificate courses (not counted toward credits) are marked. */
function ImportRows({ preview }: { preview: ImportPreview }) {
  const { rows, semesterTotals, totalCredits } = importView(preview);
  if (rows.length === 0) return <p className="campus-note" data-testid="empty">Bản xem trước không kèm danh sách học phần.</p>;
  const notCounted = rows.filter(r => !counts(r)).length;
  return (
    <>
      <p className="campus-note" data-testid="import-summary">
        {rows.length} học phần{notCounted ? `, trong đó ${notCounted} học phần không tính tín chỉ tích lũy` : ""}
        {totalCredits !== null ? `. Tổng ${totalCredits} tín chỉ` : ""}
        {semesterTotals.length ? `: ${semesterTotals.map((n, i) => `kỳ ${i + 1} có ${n}`).join(", ")}` : ""}.
      </p>
      <div className="tr-scroll" tabIndex={0} role="group" aria-label="Danh sách học phần đọc được">
        <table className="campus-table campus-rows" aria-label="Học phần đọc từ kế hoạch giảng dạy">
          <thead><tr><th scope="col">Học phần</th><th scope="col">Kỳ</th><th scope="col">Tín chỉ</th><th scope="col">Trang nguồn</th></tr></thead>
          <tbody>{rows.map(row => (
            <tr key={`${row.semester_no}-${row.course_code}`} data-counted={counts(row) ? "yes" : "no"}>
              <th scope="row">{row.course_name}<small>{row.course_code}{row.new_course ? ", học phần mới" : ""}</small></th>
              <td data-label="Kỳ">{row.semester_no}</td>
              <td data-label="Tín chỉ">{row.credits}{!counts(row) && <small>Không tích lũy, cấp chứng chỉ</small>}</td>
              <td data-label="Trang nguồn">Trang {row.source_page}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </>
  );
}
const counts = (row: { counts_toward_credits?: boolean | number }) => row.counts_toward_credits === undefined || !!row.counts_toward_credits;
