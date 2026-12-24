"use client";

import React, { useState } from "react";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field } from "@/components/shared/fields";
import { gradesApi, type Component } from "@/lib/records-api";
import { assignmentsApi, type Assignment } from "@/lib/study-api";
import { addDays, clock, vnDate, vnToday } from "@/lib/vn-date";
import { LoadError, RecordOutcome, useLoad, useRecordWrite, useUnsaved } from "./shared";

/** "2026-12-31T23:00" as Vietnam reads it, and back to an instant. */
const local = (iso: string) => `${vnDate(iso)}T${clock(iso)}`;
const instant = (value: string) => `${value}:00+07:00`;

/** Setting a piece of coursework or changing one. A saved draft is seen by nobody but the lecturer. */
export function AssignmentForm({ sectionId, old, onClose, onDone }: { sectionId: string; old?: Assignment; onClose: () => void; onDone: (id: string) => void }) {
  const write = useRecordWrite();
  const sheet = useLoad(`scheme-of:${sectionId}`, () => gradesApi.sheet(sectionId));
  const parts: Component[] = (sheet.data?.scheme?.components ?? []).filter(part => part.kind === "PROCESS");
  const [due, setDue] = useState(old ? local(old.due_at) : `${addDays(vnToday(), 7)}T23:00`);
  const [allowLate, setAllowLate] = useState(!!old?.late_until);
  const [late, setLate] = useState(old?.late_until ? local(old.late_until) : "");
  const [part, setPart] = useState(old?.component_key ?? "");
  const [ways, setWays] = useState({ text: old ? old.accepts_text : true, files: old ? old.accepts_files : true });
  const [dirty, setDirty] = useState(false);
  const [noWay, setNoWay] = useState(false);
  useUnsaved(dirty);
  const open = old?.status === "OPEN";
  const send = async (data: FormData, publish: boolean) => {
    setNoWay(!ways.text && !ways.files);
    if (!ways.text && !ways.files) return;
    const done = await write.run(assignmentsApi.save({
      ...(old ? { id: old.id, revision: old.revision } : { section_id: sectionId }), title: String(data.get("title")).trim(), instructions: String(data.get("instructions")), component_key: part,
      weight: Number(data.get("weight") ?? 1), due_at: instant(due), late_until: allowLate && late ? instant(late) : null, late_penalty_pct: allowLate ? Number(data.get("penalty") ?? 0) : 0,
      max_attempts: Number(data.get("attempts")), accepts_text: ways.text, accepts_files: ways.files, publish,
    }), { title: publish && !open ? "Giao bài tập cho lớp?" : "Lưu bài tập?", confirmLabel: publish && !open ? "Giao bài" : "Lưu" });
    if (done) { setDirty(false); onDone(String(done.id)); }
  };
  const [draft, setDraft] = useState(false);
  return (
    <>
      <CheckedForm label="Bài tập" title={old ? "Sửa bài tập" : "Giao bài tập"} submit={open ? "Lưu thay đổi" : draft ? "Lưu bản nháp" : "Giao bài"} busy={write.busy} onEdit={() => { setDirty(true); write.clear(); }} onClose={onClose}
        note={open ? "Bài đã giao: chỉ lùi hạn về sau và tăng số lần nộp, không làm khó hơn điều đã báo." : undefined} onSubmit={data => void send(data, open || !draft)}>
        <Field wide label="Tên bài tập"><input name="title" required maxLength={120} defaultValue={old?.title} /></Field>
        <Field wide label="Đề bài"><textarea name="instructions" rows={8} maxLength={20000} defaultValue={old?.instructions} /></Field>
        <Field label="Hạn nộp"><DateInput type="datetime-local" required value={due} onChange={event => setDue(event.target.value)} /></Field>
        <Field label="Số lần nộp tối đa" hint="Chấm lần nộp sau cùng."><input name="attempts" type="number" min={1} max={20} required defaultValue={old?.max_attempts ?? 3} /></Field>
        <fieldset className="campus-field" data-wide><legend>Cách nộp</legend>
          <div className="rec-checks">
            <label><input type="checkbox" checked={ways.text} onChange={event => { setWays({ ...ways, text: event.target.checked }); setNoWay(false); }} /> Gõ bài làm</label>
            <label><input type="checkbox" checked={ways.files} onChange={event => { setWays({ ...ways, files: event.target.checked }); setNoWay(false); }} /> Gửi tệp</label>
          </div>
          {noWay && <p role="alert" className="campus-field-error">Chọn ít nhất một cách nộp.</p>}
        </fieldset>
        <fieldset className="campus-field" data-wide><legend>Nộp muộn</legend>
          <div className="rec-checks"><label><input type="checkbox" checked={allowLate} onChange={event => { setAllowLate(event.target.checked); if (event.target.checked && !late) setLate(`${addDays(due.slice(0, 10), 2)}T23:00`); }} /> Nhận bài sau hạn</label></div>
        </fieldset>
        {allowLate && <Field label="Nhận bài muộn đến"><DateInput type="datetime-local" required value={late} onChange={event => setLate(event.target.value)} /></Field>}
        {allowLate && <Field label="Trừ khi nộp muộn (%)" hint="Phần trăm số điểm, trừ một lần."><input name="penalty" type="number" min={0} max={100} required defaultValue={old?.late_until ? old.late_penalty_pct : 10} /></Field>}
        <Field label="Tính vào điểm" hint={sheet.error ? "Chưa tải được cơ cấu điểm của học phần." : parts.length || !sheet.data ? "Điểm chỉ vào bảng điểm khi bạn chuyển, sau khi trả bài." : "Học phần chưa có cơ cấu điểm."}>
          <select value={part} onChange={event => setPart(event.target.value)}><option value="">Không tính</option>{part && !parts.some(p => p.key === part) && <option value={part}>{part}</option>}{parts.map(p => <option key={p.key} value={p.key}>{p.label} ({p.weight_pct}%)</option>)}</select>
        </Field>
        {part && <Field label="Hệ số" hint="So với các bài khác cùng thành phần."><input name="weight" type="number" min={1} max={100} required defaultValue={old?.weight ?? 1} /></Field>}
        {!open && <div className="campus-field" data-wide><div className="rec-checks"><label><input type="checkbox" checked={draft} onChange={event => setDraft(event.target.checked)} /> Chỉ lưu bản nháp, chưa giao cho lớp</label></div></div>}
      </CheckedForm>
      {sheet.error && <LoadError message={sheet.error} onRetry={sheet.reload} />}
      <RecordOutcome write={write} />
    </>
  );
}
