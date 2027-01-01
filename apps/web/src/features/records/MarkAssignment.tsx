"use client";

// One piece of coursework for the lecturer: what the class handed in, the marks, giving it back, and the way into the mark sheet.
import React, { useState } from "react";
import Link from "@/components/shared/PageLink";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { gradesApi, type ClassDetail } from "@/lib/records-api";
import { assignmentsApi, type SubmissionRow, type Submissions } from "@/lib/study-api";
import { AssignmentForm } from "./AssignmentForm";
import { BackToAssignments, HandedIn, Task } from "./AssignmentsPanel";
import { Empty, KeepTyped, Loading, LoadError, markText, NOTE_MIN, REASON_MAX, RecordOutcome, useLoad, useRecordWrite, useUnsaved } from "./shared";

export function MarkAssignment({ id, section }: { id: string; section: ClassDetail }) {
  const task = useLoad(`assignment:${id}`, () => assignmentsApi.one(id));
  const work = useLoad(`submissions:${id}`, () => assignmentsApi.submissions(id));
  const [form, setForm] = useState<"edit" | "cancel" | null>(null);
  const top = <BackToAssignments sectionId={section.id} />;
  const reload = () => { task.reload(); work.reload(); };
  const wrong = task.error ?? work.error;
  if (wrong || task.forbidden) return <>{top}<LoadError message={wrong} denied={"Bạn không phụ trách lớp này."} onRetry={reload} /></>;
  if (!task.data || !work.data) return <>{top}<Loading label="Đang tải bài tập…" /></>;
  const data = task.data;
  return (
    <>
      {top}
      <section className="campus-panel rec-panel" aria-label={data.title}>
        {form === "edit" ? <AssignmentForm sectionId={section.id} old={data} onClose={() => setForm(null)} onDone={() => { setForm(null); reload(); }} /> : (
          <>
            <div className="campus-panel-head"><h2>{data.title}</h2><span className="campus-pill" data-tone={data.status === "OPEN" ? "info" : undefined}>{data.status_label}</span></div>
            <Task data={data} />
            {data.status !== "CANCELLED" && !form && <div className="rec-actions">
              <button type="button" className="fluent-btn-secondary" onClick={() => setForm("edit")}>{data.status === "DRAFT" ? "Sửa hoặc giao bài" : "Sửa bài tập"}</button>
              {!data.counts?.returned && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setForm("cancel")}>Hủy bài tập</button>}
            </div>}
            {form === "cancel" && <Cancel id={id} opened={data.status === "OPEN"} onClose={() => setForm(null)} onDone={() => { setForm(null); reload(); }} />}
          </>
        )}
      </section>
      {data.status === "OPEN" && <Marks data={work.data} onDone={reload} />}
      {data.status === "OPEN" && data.component_key && <ToSheet data={work.data} section={section} />}
    </>
  );
}

function Cancel({ id, opened, onClose, onDone }: { id: string; opened: boolean; onClose: () => void; onDone: () => void }) {
  const write = useRecordWrite();
  const send = async (form: FormData) => { if (await write.run(assignmentsApi.cancel(id, String(form.get("reason") ?? "").trim()), { title: "Hủy bài tập?", confirmLabel: "Hủy bài tập", cancelLabel: "Giữ lại", destructive: true })) onDone(); };
  return (
    <>
      <CheckedForm label="Hủy bài tập" submit="Hủy bài tập" danger busy={write.busy} onClose={onClose} onSubmit={form => void send(form)}>
        <Field wide label={opened ? `Lý do (ít nhất ${NOTE_MIN} ký tự)` : "Lý do"} hint={opened ? "Cả lớp đọc được lý do này." : undefined}><textarea name="reason" rows={2} required={opened} data-min={opened ? NOTE_MIN : undefined} maxLength={REASON_MAX} data-need="lý do" /></Field><KeepTyped />
      </CheckedForm>
      <RecordOutcome write={write} />
    </>
  );
}

/** Only what was typed here, and the attempt that was on the screen then: a mark for one attempt is not one for the next. */
interface Typed { value?: string; feedback?: string; attempt: number }
const was = (row: SubmissionRow) => ({ value: row.score_x10 === null ? "" : markText(row.score_x10), feedback: row.feedback });
const FILTERS = [["mark", "Chờ chấm"], ["all", "Cả lớp"], ["none", "Chưa nộp"]] as const;
const toMark = (row: SubmissionRow) => !!row.submission && (row.score_x10 === null || row.newer);

function Marks({ data, onDone }: { data: Submissions; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const waiting = data.items.filter(toMark).length;
  const [shown, setShown] = useState<"mark" | "all" | "none">(waiting ? "mark" : "all");
  const [typed, setTyped] = useState<Record<string, Typed>>({});
  const mine = (row: SubmissionRow) => ({ ...was(row), ...(typed[row.student_code] ?? { attempt: row.submission?.attempt ?? 0 }) });
  const changed = data.items.filter(row => row.student_code in typed && (mine(row).value.trim().replace(".", ",") !== was(row).value || mine(row).feedback !== row.feedback));
  useUnsaved(changed.length > 0);
  const { counts } = data;
  const unreturned = data.items.filter(row => row.score_x10 !== null && !row.returned_at).length;
  const rows = data.items.filter(row => shown === "all" || (shown === "mark" ? toMark(row) || row.student_code in typed : !row.submission));
  const set = (row: SubmissionRow, part: Partial<Typed>) => { write.clear(); setTyped(now => ({ ...now, [row.student_code]: { ...now[row.student_code], ...part, attempt: row.submission?.attempt ?? 0 } })); };
  const save = async () => {
    const marks = changed.map(row => { const now = mine(row); return { student_code: row.student_code, value: now.value.trim(), feedback: now.feedback, attempt: now.attempt }; });
    if (await write.run(assignmentsApi.mark(data.id, data.revision, marks), { title: `Lưu điểm của ${marks.length} sinh viên?`, confirmLabel: "Lưu điểm" })) {
      setTyped(now => Object.fromEntries(Object.entries(now).filter(([code, one]) => one !== typed[code]))); // what was typed for others meanwhile stays
      onDone();
    }
  };
  const giveBack = async () => { if (await write.run(assignmentsApi.giveBack(data.id, data.revision), { title: `Trả bài cho ${unreturned} sinh viên?`, confirmLabel: "Trả bài" })) onDone(); };
  const count = { mark: waiting, all: data.items.length, none: data.items.filter(row => !row.submission).length };
  return (
    <section className="campus-panel rec-panel" aria-label="Bài nộp">
      <h2>{counts.submitted}/{counts.students} sinh viên đã nộp</h2>
      <p>{counts.marked} đã có điểm, {counts.returned} đã trả bài.{data.late_penalty_pct > 0 && ` Bài nộp muộn bị trừ ${data.late_penalty_pct}% số điểm khi tính.`}</p>
      <div className="campus-quick" role="group" aria-label="Lọc bài nộp">{FILTERS.map(([key, label]) => <button key={key} type="button" aria-pressed={shown === key} onClick={() => setShown(key)}>{label} <small>{count[key]}</small></button>)}</div>
      {rows.length === 0 ? <Empty>{shown === "mark" ? "Không còn bài nào chờ chấm." : shown === "none" ? "Cả lớp đã nộp bài." : "Lớp chưa có sinh viên nào."}</Empty> : (
        <ul className="campus-entries rec-work">{rows.map(row => {
          const now = mine(row);
          const bad = write.problems.find(p => p.ref === row.student_code);
          return (
            <li key={row.student_code} className="campus-entry" data-problem={bad ? true : undefined}>
              <div className="campus-entry-what">
                <strong>{row.student_code} {row.display_name}</strong>
                {!row.submission && <span>Chưa nộp</span>}
                {row.submission && <HandedIn attempt={row.submission} />}
              </div>
              <span className="rec-work-state">{row.newer ? <span className="campus-pill" data-tone="warning">Nộp lại sau khi chấm</span> : row.returned_at ? <span className="campus-pill" data-tone="success">Đã trả bài</span> : row.score_x10 !== null && <span className="campus-pill" data-tone="info">Chưa trả</span>}</span>
              <div className="campus-entry-form rec-work-form">
                <label className="campus-field"><span>Điểm<span className="sr-only"> của {row.display_name}</span></span><input inputMode="decimal" maxLength={8} value={now.value} aria-invalid={bad ? true : undefined} onChange={event => set(row, { value: event.target.value })} /></label>
                <label className="campus-field"><span>Nhận xét<span className="sr-only"> cho {row.display_name}</span></span><textarea rows={2} maxLength={4000} value={now.feedback} onChange={event => set(row, { feedback: event.target.value })} /></label>
              </div>
              {row.counted_x10 !== null && row.counted_x10 !== row.score_x10 && <small>Tính {markText(row.counted_x10)} sau khi trừ nộp muộn.</small>}
              {bad && <p role="alert" className="campus-field-error">{bad.message}</p>}
            </li>
          );
        })}</ul>
      )}
      <div className="reg-bar rec-bar" role="group" aria-label="Lưu điểm và trả bài">
        <p>{changed.length > 0 ? `${changed.length} điểm hoặc nhận xét chưa lưu.` : unreturned > 0 ? `${unreturned} sinh viên đã có điểm, chưa trả bài.` : waiting > 0 ? `${waiting} bài đang chờ chấm.` : counts.returned > 0 ? t("asg.nothingLeft") : "Chưa có bài nào để chấm."}</p>
        {changed.length > 0 ? <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void save()}>Lưu điểm</button>
          : unreturned > 0 && <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void giveBack()}>Trả bài cho {unreturned} sinh viên</button>}
      </div>
      <RecordOutcome write={write} />
      {write.error && changed.length > 0 && <button type="button" className="fluent-btn-secondary rec-ask" onClick={() => { write.clear(); onDone(); }}>Tải bài và điểm mới, giữ phần đang gõ</button>}
    </section>
  );
}

function ToSheet({ data, section }: { data: Submissions; section: ClassDetail }) {
  const write = useRecordWrite();
  const [zero, setZero] = useState(false);
  const [done, setDone] = useState(false);
  const sheet = useLoad(section.can.enter_grades ? `mark-sheet:${section.id}` : null, () => gradesApi.sheet(section.id));
  const part = data.components.find(c => c.key === data.component_key);
  if (!section.can.enter_grades || !part) return null;
  const send = async () => {
    if (await write.run(assignmentsApi.toMarkSheet(section.id, part.key, sheet.data!.revision, zero), { title: `Đưa điểm vào cột ${part.label}?`, confirmLabel: "Đưa vào bảng điểm" })) { setDone(true); sheet.reload(); }
  };
  return (
    <section className="campus-panel rec-panel" data-one-save aria-label="Đưa vào bảng điểm">
      <h2>Đưa vào bảng điểm</h2>
      <p>Cột “{part.label}” nhận trung bình có hệ số của mọi bài đã trả gắn với cột này. Điểm sửa sau đó không tự chuyển sang, bạn đưa lại lần nữa.</p>
      <div className="rec-checks"><label><input type="checkbox" checked={zero} onChange={event => { setZero(event.target.checked); write.clear(); }} /> Tính 0 điểm cho người không nộp bài đã hết hạn</label></div>
      <div className="rec-actions"><button type="button" className="fluent-btn-secondary" disabled={write.busy || !sheet.data} onClick={() => void send()}>Xem trước và đưa vào</button>
        <Link href={`/classes?id=${encodeURIComponent(section.id)}&tab=grades`} className="campus-text-button">Mở bảng điểm</Link></div>
      {sheet.error && <LoadError message={sheet.error} onRetry={sheet.reload} />}
      {done && <p role="status" className="campus-alert" data-tone="success">Đã lưu vào bảng điểm nháp.</p>}
      <RecordOutcome write={write} />
    </section>
  );
}
