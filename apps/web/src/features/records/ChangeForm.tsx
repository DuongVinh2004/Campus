"use client";

import React, { useState } from "react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useFeature } from "@/lib/features";
import { gradesApi, type ChangeOrigin, type MarkRow, type MarkSheet, type Standing } from "@/lib/records-api";
import { markText, NOTE_MIN, REASON_MAX, RecordOutcome, useRecordWrite } from "./shared";

const ORIGIN: Record<ChangeOrigin, string> = { ERROR: "Nhập sai điểm", APPEAL: "Kết quả phúc khảo", COMPLETION: "Bổ sung điểm đã hoãn hoặc còn thiếu" };

/** Asking to correct a published result. The old one stays in the history; the new one counts after it is approved and applied. */
export function ChangeForm({ sheet, row, onClose, onDone }: { sheet: MarkSheet; row: MarkRow; onClose: () => void; onDone: () => void }) {
  const write = useRecordWrite();
  const examined = useFeature("grades.appeals"); // an appeal is then answered by its examiner, not by who teaches the class
  const waiting = row.standing === "DEFERRED" || row.standing === "MISSING";
  const [origin, setOrigin] = useState<ChangeOrigin>(waiting ? "COMPLETION" : "ERROR");
  const components = sheet.scheme?.components ?? [];
  const send = async (data: FormData) => {
    const marks = components.flatMap(c => {
      const value = String(data.get(`mark-${c.key}`) ?? "").trim();
      return value.replace(".", ",") === (row.marks?.[c.key] == null ? "" : markText(row.marks[c.key])) ? [] : [{ component_key: c.key, value }];
    });
    const standing = String(data.get("standing")) as Standing;
    if (await write.run(gradesApi.proposeChange({ section_id: sheet.section.id, enrolment_id: row.enrolment_id, marks, reason: String(data.get("reason")).trim(), origin,
      ...(standing !== row.standing ? { standing } : {}), ...(origin === "APPEAL" ? { ticket_code: String(data.get("ticket")).trim() } : {}) }),
    { title: "Gửi đề nghị sửa điểm?", confirmLabel: "Gửi đề nghị", details: [{ label: "Sinh viên", value: `${row.student_code} ${row.display_name ?? ""}` }] })) onDone();
  };
  return (
    <AccessibleDialog open closeOnBackdrop={false} onClose={onClose} preventClose={write.busy} labelledBy="change-title" className="campus-sheet">
      <div className="campus-sheet-head"><h2 id="change-title">Đề nghị sửa điểm</h2></div>
      <p className="campus-sheet-lead"><strong>{[row.student_code, row.display_name].filter(Boolean).join(" ")}</strong>, điểm hiện tại {markText(row.score_x10)}&nbsp;({row.letter}).</p>
      <CheckedForm label="Đề nghị sửa điểm" submit="Gửi đề nghị" busy={write.busy} onEdit={write.clear} onSubmit={data => void send(data)} onClose={onClose}>
        {components.map(c => <Field key={c.key} label={`${c.label} (${c.weight_pct}%)`}><input name={`mark-${c.key}`} inputMode="decimal" maxLength={24} pattern="(10([.,]0+)?|[0-9]([.,][0-9]{1,20})?)" data-hint="từ 0 đến 10" defaultValue={row.marks?.[c.key] == null ? "" : markText(row.marks[c.key])} /></Field>)}
        <Field wide label="Tình trạng"><select name="standing" defaultValue={row.standing}>{(Object.keys(sheet.standings) as Standing[]).filter(key => row.standing === key || (key !== "RECOGNISED" && (key !== "ABSENCE_F" || !row.absence || row.absence.level === 3))).map(key => <option key={key} value={key}>{sheet.standings[key]}</option>)}</select></Field>
        <Field wide label="Vì sao sửa"><select name="origin" value={origin} onChange={event => setOrigin(event.target.value as ChangeOrigin)}>{(Object.keys(ORIGIN) as ChangeOrigin[]).filter(key => key === "APPEAL" ? !examined : key !== "COMPLETION" || waiting).map(key => <option key={key} value={key}>{ORIGIN[key]}</option>)}</select></Field>
        {origin === "APPEAL" && <Field wide label="Mã hồ sơ phúc khảo" hint="Ghi trên hồ sơ của sinh viên."><input name="ticket" required maxLength={40} data-need="mã hồ sơ phúc khảo" /></Field>}
        <Field wide label={`Giải thích (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={3} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lời giải thích" /></Field>
      </CheckedForm>
      <RecordOutcome write={write} />
    </AccessibleDialog>
  );
}
