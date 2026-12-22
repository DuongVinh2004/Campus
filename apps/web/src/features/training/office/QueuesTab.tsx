"use client";

// Tab 8 (plan item 8): the withdrawal requests to decide (ST tr. 27, 4 steps; a rejection needs a note the student sees)
// and the wishes per course, with "Mở lớp" that opens a section from them (students are told; they register in the
// LOPNV round).
import React, { useState } from "react";
import { WISH_STATUS_LABEL, trainingApi, viDateTime, type Withdrawal, type WishSummary } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { Empty, Loading, LoadError, NOTE_MIN, useLoad, useTrainingWrite, WriteOutcome } from "../shared";

export function QueuesTab({ term }: OfficeContext) {
  if (!term) return <NeedTerm term={term} />;
  return (
    <div className="space-y-4">
      <Withdrawals termId={term.id} />
      <Wishes termId={term.id} editable={term.status !== "FINALIZED"} />
    </div>
  );
}

function Withdrawals({ termId }: { termId: string }) {
  const list = useLoad(`withdrawals:${termId}`, () => trainingApi.withdrawals({ status: "PENDING", term: termId }));
  const write = useTrainingWrite();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const decide = async (w: Withdrawal, decision: "APPROVED" | "REJECTED") => {
    const note = (notes[w.id] ?? "").trim();
    const done = await write.run(trainingApi.decideWithdrawal(w.id, decision, note), {
      title: decision === "APPROVED" ? "Chấp nhận yêu cầu rút bớt?" : "Từ chối yêu cầu rút bớt?",
      confirmLabel: decision === "APPROVED" ? "Chấp nhận" : "Từ chối", destructive: decision === "REJECTED",
      description: "Sinh viên nhận thông báo kết quả.",
      details: [{ label: "Sinh viên", value: w.student_code ?? "—" }, { label: "Học phần", value: `${w.course_code} ${w.section_code ?? ""}` },
        { label: "Lý do của sinh viên", value: w.reason || "—" }, ...(note ? [{ label: "Ghi chú", value: note }] : [])],
    });
    if (done) list.reload();
  };
  return (
    <section className="campus-card space-y-2" aria-label="Yêu cầu rút bớt học phần">
      <h2 className="text-base font-semibold">Yêu cầu rút bớt học phần chờ xử lý</h2>
      <WriteOutcome error={write.error} findings={write.findings} />
      {list.loading ? <Loading inline label="Đang tải yêu cầu…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        (list.data ?? []).length === 0 ? <Empty>Không có yêu cầu nào đang chờ.</Empty> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Sinh viên</th><th>Học phần</th><th>Lý do</th><th>Gửi lúc</th><th>Ghi chú</th><th /></tr></thead>
            <tbody>{list.data!.map(w => (
              <tr key={w.id}><td>{w.student_code}</td><td>{w.course_code} {w.section_code}</td><td>{w.reason || "—"}</td><td>{viDateTime(w.created_at)}</td>
                <td><input aria-label={`Ghi chú cho ${w.student_code}`} value={notes[w.id] ?? ""} placeholder={`Bắt buộc khi từ chối (≥ ${NOTE_MIN} ký tự)`}
                  onChange={e => setNotes(n => ({ ...n, [w.id]: e.target.value }))} /></td>
                <td className="flex gap-1">
                  <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => decide(w, "APPROVED")}>Chấp nhận</button>
                  <button type="button" className="fluent-btn-secondary" disabled={write.busy || (notes[w.id] ?? "").trim().length < NOTE_MIN} onClick={() => decide(w, "REJECTED")}>Từ chối</button>
                </td></tr>
            ))}</tbody>
          </table>
        )}
    </section>
  );
}

function Wishes({ termId, editable }: { termId: string; editable: boolean }) {
  const list = useLoad(`wishes:${termId}`, () => trainingApi.wishes(termId));
  const write = useTrainingWrite();
  const [opening, setOpening] = useState<{ course: string; section_code: string; capacity: number } | null>(null);
  const open = async (wish: WishSummary) => {
    if (!opening) return;
    const done = await write.run(trainingApi.openSectionFromWishes(termId, { course_code: wish.course_code, section_code: opening.section_code.trim(),
      capacity: opening.capacity, delivery: "ONSITE", concentrated: false, target_classes: [] }), {
      title: "Mở lớp theo nguyện vọng?", confirmLabel: "Mở lớp",
      details: [{ label: "Học phần", value: `${wish.course_code} ${wish.course_name ?? ""}` }, { label: "Số nguyện vọng", value: String(wish.n) },
        { label: "Lớp", value: `${opening.section_code} · ${opening.capacity} chỗ` }],
    });
    if (done) { setOpening(null); list.reload(); }
  };
  return (
    <section className="campus-card space-y-2" aria-label="Nguyện vọng mở lớp">
      <h2 className="text-base font-semibold">Nguyện vọng mở lớp</h2>
      <WriteOutcome error={write.error} findings={write.findings} />
      {list.loading ? <Loading inline label="Đang tải nguyện vọng…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        (list.data ?? []).length === 0 ? <Empty>Chưa có nguyện vọng nào.</Empty> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Học phần</th><th>Số nguyện vọng</th><th>Trạng thái</th>{editable && <th />}</tr></thead>
            <tbody>{list.data!.map(w => (
              <tr key={`${w.course_code}-${w.status}`}><td>{w.course_code} {w.course_name}</td><td>{w.n}</td><td>{WISH_STATUS_LABEL[w.status]}</td>
                {editable && <td>{w.status === "OPEN" && (opening?.course === w.course_code ? (
                  <form className="flex flex-wrap gap-1" onSubmit={e => { e.preventDefault(); open(w); }} aria-label={`Mở lớp ${w.course_code}`}>
                    <input aria-label="Mã lớp" required value={opening.section_code} placeholder="Mã lớp" className="w-28" onChange={e => setOpening({ ...opening, section_code: e.target.value })} />
                    <input aria-label="Sĩ số" type="number" min={1} max={500} value={opening.capacity} className="w-20" onChange={e => setOpening({ ...opening, capacity: Number(e.target.value) })} />
                    <button type="submit" className="fluent-btn-primary" disabled={write.busy}>Mở lớp</button>
                  </form>
                ) : <button type="button" className="fluent-btn-secondary" onClick={() => setOpening({ course: w.course_code, section_code: `${w.course_code}-NV1`, capacity: Math.max(w.n, 20) })}>Mở lớp</button>)}</td>}
              </tr>
            ))}</tbody>
          </table>
        )}
    </section>
  );
}
