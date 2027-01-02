"use client";

import React from "react";
import { type ChangeFacts, gradesApi } from "@/lib/records-api";
import { useT } from "@/lib/i18n";
import { whenIn } from "@/lib/vn-date";
import { markText, RecordOutcome, useRecordWrite } from "./shared";

export const changeSide = (side: ChangeFacts["before"]) => `${markText(side.score_x10)}\u00a0(${side.letter})${side.standing !== "NORMAL" ? `, ${side.standing_label.toLowerCase()}` : ""}`;
const TONE: Record<string, string | undefined> = { PROPOSED: "warning", APPROVED: "info", APPLIED: "success", REJECTED: "danger" };

/** What a correction asks for, the same words for the lecturer who sent it and for the ones who decide. */
export function ChangeWhat({ change, course }: { change: ChangeFacts; course?: string }) {
  const t = useT();
  return (
    <>
      <div className="campus-entry-what">
        <strong>{[change.display_name, change.student_code].filter(Boolean).join(" · ")}</strong>
        {course && <span>{course}</span>}
        <span>Điểm học phần: {changeSide(change.before)} thành <strong>{changeSide(change.after)}</strong></span>
        <span>{change.origin_label}{change.ticket_code && ` (hồ sơ ${change.ticket_code})`}: {change.reason}</span>
        <small>Gửi {whenIn(change.created_at, t)}{change.by && `, ${change.by}`}</small>
        {change.note && <span><strong>Trả lời:</strong> {change.note}</span>}
      </div>
      <span className="campus-pill" data-tone={TONE[change.status]}>{change.status_label}</span>
    </>
  );
}

/** The corrections of a published sheet: what was asked, what became of it, and taking back one nobody has answered. */
export function SheetChanges({ changes, onDone }: { changes: ChangeFacts[]; onDone: () => void }) {
  const write = useRecordWrite();
  if (!changes.length) return null;
  const back = async (change: ChangeFacts) => {
    if (await write.run(gradesApi.withdrawChange(change.id), { title: "Rút đề nghị sửa điểm?", confirmLabel: "Rút đề nghị", destructive: true,
      details: [{ label: "Sinh viên", value: `${change.student_code} ${change.display_name ?? ""}` }] })) onDone();
  };
  return (
    <section className="campus-panel rec-panel" aria-label="Đề nghị sửa điểm">
      <h2>{changes.length} đề nghị sửa điểm</h2>
      <ul className="campus-entries">{changes.map(change => (
        <li key={change.id} className="campus-entry rec-leave">
          <ChangeWhat change={change} />
          {change.can_withdraw && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void back(change)}>Rút đề nghị<span className="sr-only"> của {change.display_name}</span></button>}
        </li>
      ))}</ul>
      <RecordOutcome write={write} />
    </section>
  );
}
