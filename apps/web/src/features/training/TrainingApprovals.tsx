"use client";

// Ban giám hiệu, /training/approvals (plan section 7): the year plans waiting for approval, each with its terms, week
// strip and rule findings; "Duyệt" or "Trả lại" with a note of at least 8 characters (both required by the API); and the
// Rector's decisions: organising a summer term (Điều 6.2, needed before approval when the plan has one) and a special
// schedule for a section (Điều 6.4). Nobody approves a plan they submitted unless they are the only approver.
import React, { useState } from "react";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { TERM_STATUS_LABEL, YEAR_STATUS_LABEL, trainingApi, viDate, viDateTime, type TrainingYear } from "@/lib/training-api";
import { WeekStrip, useTermsDaysOff } from "./WeekStrip";
import { Empty, FindingList, Forbidden, Loading, LoadError, NOTE_MIN, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";

// UAM training.year_approve: the queue answers 403 to everyone else, so it is not asked.
const APPROVER_ROLES = ["ACADEMIC_BOARD", "SYSTEM_ADMIN"];

export function TrainingApprovals() {
  const gate = roleGate(useShellActor(), APPROVER_ROLES);
  const list = useLoad(gate === "call" ? "approvals" : null, () => trainingApi.approvals());
  if (gate === "deny" || list.forbidden) return <Forbidden who="Ban giám hiệu" />;
  return (
    <div className="space-y-4">
      <SimulatedNote />
      {list.data === null && !list.error ? <Loading label="Đang tải kế hoạch chờ duyệt…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        (list.data ?? []).length === 0 ? <Empty>Không có kế hoạch năm học nào đang chờ duyệt.</Empty> :
          list.data!.map(year => <PlanCard key={year.id} year={year} onDone={list.reload} />)}
    </div>
  );
}

function PlanCard({ year, onDone }: { year: TrainingYear; onDone: () => void }) {
  const write = useTrainingWrite();
  const [note, setNote] = useState("");
  const terms = year.terms ?? [];
  const calendar = useTermsDaysOff(terms);
  const summer = terms.filter(t => t.kind === "SUMMER");
  const decided = new Set((year.decisions ?? []).filter(d => d.kind === "SUMMER_TERM").map(d => d.term_id));
  const [decision, setDecision] = useState({ kind: "SUMMER_TERM" as "SUMMER_TERM" | "SPECIAL_SCHEDULE", term_id: "", section_id: "", note: "" });
  const ok = note.trim().length >= NOTE_MIN;
  const canDecide = year.can_decide !== false;

  const decide = async (approve: boolean) => {
    const done = await write.run(approve ? trainingApi.approveYear(year.id, note.trim()) : trainingApi.returnYear(year.id, note.trim()), {
      title: approve ? `Duyệt kế hoạch năm học ${year.code}?` : `Trả lại kế hoạch năm học ${year.code}?`,
      confirmLabel: approve ? "Duyệt" : "Trả lại", destructive: !approve,
      description: approve ? "Phòng Đào tạo được mở các đợt và công bố thời khóa biểu theo kế hoạch này." : "Kế hoạch về lại bản nháp để Phòng Đào tạo sửa.",
      details: [{ label: "Năm học", value: year.name || year.code }, { label: "Ghi chú", value: note.trim() }],
    });
    if (done) { setNote(""); onDone(); }
  };
  const record = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = decision.kind === "SUMMER_TERM" ? { kind: decision.kind, term_id: decision.term_id, note: decision.note.trim() }
      : { kind: decision.kind, section_id: decision.section_id.trim(), note: decision.note.trim() };
    const done = await write.run(trainingApi.createDecision(body), {
      title: decision.kind === "SUMMER_TERM" ? "Ra quyết định tổ chức học kỳ phụ?" : "Ra quyết định lịch học đặc thù?", confirmLabel: "Ra quyết định",
      details: [{ label: "Áp dụng cho", value: decision.kind === "SUMMER_TERM" ? terms.find(t => t.id === decision.term_id)?.name ?? "—" : decision.section_id },
        { label: "Nội dung", value: decision.note.trim() }],
    });
    if (done) { setDecision(d => ({ ...d, note: "", section_id: "" })); onDone(); }
  };

  return (
    <article className="campus-card space-y-3" aria-label={`Kế hoạch năm học ${year.code}`}>
      <header>
        <h2 className="text-base font-semibold">{year.name || year.code}</h2>
        <p className="text-sm">{YEAR_STATUS_LABEL[year.status]} · trình lúc {viDateTime(year.submitted_at)} · tuần 1 từ {viDate(year.week1_monday)}</p>
      </header>
      <table className="campus-table w-full text-sm">
        <thead><tr><th>Học kỳ</th><th>Từ</th><th>Đến</th><th>Tuần học</th><th>Tuần thi</th><th>Các đợt</th><th>Trạng thái</th></tr></thead>
        <tbody>{terms.map(t => (
          <tr key={t.id}><td>{t.name}</td><td>{viDate(t.starts_on)}</td><td>{viDate(t.ends_on)}</td><td>{t.teaching_weeks}</td><td>{t.exam_weeks}</td>
            <td>{(t.rounds ?? []).map(r => `${r.label ?? r.kind} ${viDate(r.planned_from)}–${viDate(r.planned_to)}`).join("; ") || "—"}</td>
            <td>{TERM_STATUS_LABEL[t.status]}{t.kind === "SUMMER" && (decided.has(t.id) ? " · đã có quyết định" : " · chờ quyết định học kỳ phụ")}</td></tr>
        ))}</tbody>
      </table>
      <WeekStrip year={year} terms={terms} daysOff={calendar.days} />
      <FindingList findings={year.findings ?? []} title="Kiểm kế hoạch theo quy chế" />
      <WriteOutcome error={write.error} findings={write.findings} />
      {!canDecide ? <p className="text-sm" role="note">Bạn là người trình kế hoạch này; người duyệt khác trong Ban giám hiệu sẽ quyết định.</p> : (
        <div className="space-y-2">
          <label className="block text-sm">Ghi chú của Ban giám hiệu (ít nhất {NOTE_MIN} ký tự)
            <textarea rows={2} value={note} onChange={e => setNote(e.target.value)} /></label>
          {year.self_submitted && <p className="text-xs">Bạn tự trình và là người duyệt duy nhất: việc tự duyệt được ghi nhật ký.</p>}
          <div className="flex gap-2">
            <button type="button" className="fluent-btn-primary" disabled={!ok || write.busy} onClick={() => decide(true)}>Duyệt</button>
            <button type="button" className="fluent-btn-secondary" disabled={!ok || write.busy} onClick={() => decide(false)}>Trả lại</button>
          </div>
        </div>
      )}
      <form className="space-y-2 border-t pt-2" onSubmit={record} aria-label="Quyết định của Hiệu trưởng">
        <h3 className="text-sm font-semibold">Quyết định của Hiệu trưởng</h3>
        <div className="flex flex-wrap gap-2 text-sm">
          <label>Loại<select value={decision.kind} onChange={e => setDecision({ ...decision, kind: e.target.value as typeof decision.kind })}>
            <option value="SUMMER_TERM">Tổ chức học kỳ phụ (Điều 6.2)</option><option value="SPECIAL_SCHEDULE">Lịch học đặc thù của một lớp (Điều 6.4)</option></select></label>
          {decision.kind === "SUMMER_TERM" ? (
            <label>Học kỳ phụ<select required value={decision.term_id} onChange={e => setDecision({ ...decision, term_id: e.target.value })}>
              <option value="">{summer.length ? "Chọn học kỳ" : "Kế hoạch không có học kỳ phụ"}</option>
              {summer.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
          ) : (
            <label>Mã lớp học phần (id)<input required value={decision.section_id} onChange={e => setDecision({ ...decision, section_id: e.target.value })} /></label>
          )}
        </div>
        <label className="block text-sm">Nội dung (ít nhất {NOTE_MIN} ký tự)<textarea rows={2} value={decision.note} onChange={e => setDecision({ ...decision, note: e.target.value })} /></label>
        <button type="submit" className="fluent-btn-secondary" disabled={write.busy || decision.note.trim().length < NOTE_MIN
          || (decision.kind === "SUMMER_TERM" ? !decision.term_id : !decision.section_id.trim())}>Ra quyết định</button>
      </form>
    </article>
  );
}
