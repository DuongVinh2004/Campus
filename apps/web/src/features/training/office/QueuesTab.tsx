"use client";

// Tab 8 (plan item 8): the withdrawal requests to decide (ST tr. 27, 4 steps; a rejection needs a note the student sees)
// and the wishes per course, with "Mở lớp" that opens a section from them (students are told; they register in the
// LOPNV round).
import React, { useState } from "react";
import { WISH_STATUS_LABEL, trainingApi, viDateTime, type Withdrawal, type WishSummary } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { Empty, Loading, LoadError, NOTE_MIN, sectionName, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";

export function QueuesTab({ term, year, onOpenTab }: OfficeContext) {
  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  return (
    <>
      <Withdrawals termId={term.id} />
      <Wishes termId={term.id} editable={term.status !== "FINALIZED"} />
    </>
  );
}

/** Opens a form in its own list: only what is being written in that list is replaced, not a reason in the one above or below. */
const besides = (event: React.MouseEvent, go: () => void) => void leaveBy(go, "leave", event.currentTarget.closest("section"));

const who = (w: Withdrawal) => w.display_name ? `${w.display_name} (${w.student_code})` : w.student_code ?? "Chưa rõ";

function Withdrawals({ termId }: { termId: string }) {
  const list = useLoad(`withdrawals:${termId}`, () => trainingApi.withdrawals({ status: "PENDING", term: termId }));
  const write = useTrainingWrite();
  const [acting, setActing] = useState<{ id: string; note: string } | null>(null);
  const [touched, setTouched] = useState<string | null>(null);
  const decide = async (w: Withdrawal, decision: "APPROVED" | "REJECTED", note: string) => {
    setTouched(w.id);
    const what = w.section_code ? sectionName({ course_code: w.course_code, section_code: w.section_code }) : w.course_code;
    const done = await write.run(trainingApi.decideWithdrawal(w.id, decision, note.trim()), {
      title: decision === "APPROVED" ? "Chấp nhận yêu cầu rút bớt?" : "Từ chối yêu cầu rút bớt?",
      confirmLabel: decision === "APPROVED" ? "Chấp nhận" : "Từ chối", destructive: decision === "REJECTED",
      details: [{ label: "Sinh viên", value: who(w) }, { label: "Lớp học phần", value: what },
        { label: "Lý do của sinh viên", value: w.reason || "Không ghi" }, ...(note.trim() ? [{ label: "Lời nhắn", value: note.trim() }] : [])],
    });
    if (done) { setActing(null); list.reload(); }
  };
  const rows = list.data ?? [];
  return (
    <section className="campus-panel" aria-label="Yêu cầu rút bớt học phần">
      <h2>Yêu cầu rút bớt học phần{rows.length > 0 && <> <small className="campus-count">{rows.length}</small></>}</h2>
      {list.loading && !list.data ? <Loading label="Đang tải yêu cầu…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        rows.length === 0 ? <Empty>Không có yêu cầu nào đang chờ.</Empty> : (
          <ul className="campus-entries">{rows.map(w => {
            const open = acting?.id === w.id ? acting : null;
            return (
              <li key={w.id} className="campus-entry">
                <div className="campus-entry-what">
                  <strong>{who(w)} xin rút {w.section_code ? sectionName({ course_code: w.course_code, section_code: w.section_code }) : w.course_code}</strong>
                  <span>{w.reason ? `Lý do: ${w.reason}` : "Sinh viên không ghi lý do."}</span>
                  <small>Gửi lúc {viDateTime(w.created_at)}{w.class_code ? `, lớp ${w.class_code}` : ""}</small>
                </div>
                {!open && (
                  <div className="campus-entry-actions">
                    <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={event => besides(event, () => { write.clear(); setTouched(w.id); setActing({ id: w.id, note: "" }); })}>Từ chối</button>
                    <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => decide(w, "APPROVED", "")}>Chấp nhận</button>
                  </div>
                )}
                {touched === w.id && (write.error || write.findings.length > 0) && <div className="tr-outcome"><WriteOutcome error={write.error} findings={write.findings} /></div>}
                {open && (
                  <div className="campus-entry-form">
                    <CheckedForm label={`Từ chối yêu cầu của ${w.student_code}`} submit="Từ chối yêu cầu" danger busy={write.busy} onSubmit={() => void decide(w, "REJECTED", open.note)} onClose={() => setActing(null)}>
                      <Field label={`Lý do từ chối (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên đọc được lời này." wide>
                        <textarea required data-min={NOTE_MIN} rows={2} value={open.note} onChange={e => setActing({ id: w.id, note: e.target.value })} /></Field>
                    </CheckedForm>
                  </div>
                )}
              </li>
            );
          })}</ul>
        )}
    </section>
  );
}

function Wishes({ termId, editable }: { termId: string; editable: boolean }) {
  const list = useLoad(`wishes:${termId}`, () => trainingApi.wishes(termId));
  const write = useTrainingWrite();
  const [opening, setOpening] = useState<{ course: string; section_code: string; capacity: number } | null>(null);
  const [declining, setDeclining] = useState<{ course: string; reason: string } | null>(null);
  const open = async (wish: WishSummary) => {
    if (!opening) return;
    const done = await write.run(trainingApi.openSectionFromWishes(termId, { course_code: wish.course_code, section_code: opening.section_code.trim(),
      capacity: opening.capacity, delivery: "ONSITE", concentrated: false, target_classes: [] }), {
      title: "Mở lớp theo nguyện vọng?", confirmLabel: "Mở lớp",
      details: [{ label: "Học phần", value: `${wish.course_code} ${wish.course_name ?? ""}`.trim() }, { label: "Số nguyện vọng", value: String(wish.n) },
        { label: "Lớp", value: `${opening.section_code}, ${opening.capacity} chỗ` }],
    });
    if (done) { setOpening(null); list.reload(); }
  };
  const decline = async (wish: WishSummary) => {
    if (!declining) return;
    const done = await write.run(trainingApi.declineWishes(termId, wish.course_code, declining.reason.trim()), {
      title: "Không mở lớp theo nguyện vọng?", confirmLabel: "Báo không mở lớp", destructive: true,
      details: [{ label: "Học phần", value: `${wish.course_code} ${wish.course_name ?? ""}`.trim() }, { label: "Số nguyện vọng", value: String(wish.n) },
        { label: "Lý do", value: declining.reason.trim() }],
    });
    if (done) { setDeclining(null); list.reload(); }
  };
  const rows = [...(list.data ?? [])].sort((a, b) => b.n - a.n);
  return (
    <section className="campus-panel" aria-label="Nguyện vọng mở lớp">
      <h2>Nguyện vọng mở lớp</h2>
      {list.loading && !list.data ? <Loading label="Đang tải nguyện vọng…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        rows.length === 0 ? <Empty>Chưa có nguyện vọng nào.</Empty> : (
          <ul className="campus-entries">{rows.map(w => {
            const form = opening?.course === w.course_code && w.status === "OPEN" ? opening : null;
            const refusal = declining?.course === w.course_code && w.status === "OPEN" ? declining : null;
            return (
              <li key={`${w.course_code}-${w.status}`} className="campus-entry" data-muted={w.status === "OPEN" ? undefined : ""}>
                <div className="campus-entry-what"><strong>{w.course_name || w.course_code}</strong><span>{w.course_code}, {w.n} sinh viên muốn học</span></div>
                {w.status !== "OPEN" && <span className="campus-pill" data-tone={w.status === "FULFILLED" ? "success" : "neutral"}>{WISH_STATUS_LABEL[w.status]}</span>}
                {w.status === "OPEN" && !form && !refusal && <div className="campus-entry-actions">
                  <button type="button" className="campus-text-button" disabled={write.busy}
                    onClick={event => besides(event, () => { write.clear(); setOpening(null); setDeclining({ course: w.course_code, reason: "" }); })}>Không mở lớp<span className="sr-only"> {w.course_name || w.course_code}</span></button>
                  {editable && <button type="button" className="fluent-btn-secondary" disabled={write.busy}
                    onClick={event => besides(event, () => { write.clear(); setDeclining(null); setOpening({ course: w.course_code, section_code: `${w.course_code}-NV1`, capacity: Math.max(w.n, 20) }); })}>Mở lớp</button>}
                </div>}
                {refusal && (
                  <div className="campus-entry-form">
                    <WriteOutcome error={write.error} findings={write.findings} />
                    <CheckedForm label={`Không mở lớp ${w.course_code}`} submit="Báo không mở lớp" danger busy={write.busy} onSubmit={() => void decline(w)} onClose={() => setDeclining(null)}>
                      <Field label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Các sinh viên đã gửi nguyện vọng đọc được lời này." wide>
                        <textarea required data-min={NOTE_MIN} rows={2} value={refusal.reason} onChange={e => setDeclining({ ...refusal, reason: e.target.value })} /></Field>
                    </CheckedForm>
                  </div>
                )}
                {form && (
                  <div className="campus-entry-form">
                    <WriteOutcome error={write.error} findings={write.findings} />
                    <CheckedForm label={`Mở lớp ${w.course_code}`} submit="Mở lớp" busy={write.busy} onSubmit={() => void open(w)} onClose={() => setOpening(null)}>
                      <Field label="Mã lớp"><input required maxLength={40} value={form.section_code} onChange={e => setOpening({ ...form, section_code: e.target.value })} /></Field>
                      <Field label="Sĩ số tối đa"><input type="number" required min={1} max={500} value={form.capacity || ""} onChange={e => setOpening({ ...form, capacity: Number(e.target.value) })} /></Field>
                    </CheckedForm>
                  </div>
                )}
              </li>
            );
          })}</ul>
        )}
    </section>
  );
}
