"use client";

// Tab 7 (plan item 7): the rounds of the term (ĐKMH, lấy nguyện vọng, đăng ký LOPNV, rút bớt). Open and close each with
// a confirm card that names what will happen (students notified, lists drawn up); follow the seats of the sections; and
// the two close-of-round lists of a main term: students under the credit minimum and students with no registration
// (Điều 7.3a, 7.5). The app only lists them.
import React, { useState } from "react";
import {
  ROUND_KIND_LABEL, ROUND_STATE_LABEL, roundState, trainingApi, viDate, viDateTime,
  type ReportKind, type RoundKind, type TrainingRound,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { Empty, Loading, LoadError, useLoad, useTrainingWrite, WriteOutcome } from "../shared";

const REPORT_LABEL: Record<ReportKind, string> = { BELOW_MIN: "Dưới mức tín chỉ tối thiểu (Điều 7.3a)", NOT_REGISTERED: "Chưa đăng ký học phần nào (Điều 7.5)" };

export function RoundsTab({ term, year, reload }: OfficeContext) {
  const rounds = useLoad(term ? `rounds:${term.id}` : null, () => trainingApi.rounds(term!.id));
  const sections = useLoad(term ? `sections:${term.id}:rounds` : null, () => trainingApi.sections(term!.id));
  const write = useTrainingWrite();
  const [form, setForm] = useState({ kind: "ENROL" as RoundKind, planned_from: "", planned_to: "", text: "" });
  const [report, setReport] = useState<ReportKind | null>(null);

  if (!term) return <NeedTerm term={term} />;
  const kinds = (Object.keys(ROUND_KIND_LABEL) as RoundKind[]).filter(k => term.kind === "MAIN" || k !== "ENROL");
  const refresh = () => { rounds.reload(); sections.reload(); reload(); };

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    const done = await write.run(trainingApi.createRound(term.id, { kind: form.kind, planned_from: form.planned_from, planned_to: form.planned_to,
      ...(form.text.trim() ? { notice: { text: form.text.trim() } } : {}) }), {
      title: "Thêm đợt vào kế hoạch?", confirmLabel: "Thêm đợt",
      details: [{ label: "Đợt", value: ROUND_KIND_LABEL[form.kind] }, { label: "Thời gian", value: `${viDate(form.planned_from)}–${viDate(form.planned_to)}` }],
    });
    if (done) { setForm(f => ({ ...f, planned_from: "", planned_to: "", text: "" })); refresh(); }
  };
  const toggle = async (round: TrainingRound) => {
    const opening = roundState(round) !== "OPEN";
    const live = (sections.data ?? []).filter(s => s.status === "OPEN");
    const done = await write.run(opening ? trainingApi.openRound(round.id) : trainingApi.closeRound(round.id), {
      title: opening ? `Mở đợt ${ROUND_KIND_LABEL[round.kind]}?` : `Đóng đợt ${ROUND_KIND_LABEL[round.kind]}?`,
      confirmLabel: opening ? "Mở đợt" : "Đóng đợt", destructive: !opening,
      details: [{ label: "Học kỳ", value: term.name }, { label: "Kế hoạch", value: `${viDate(round.planned_from)}–${viDate(round.planned_to)}` },
        { label: "Số lớp đang mở", value: String(live.length) }, { label: "Số lượt đăng ký", value: String(live.reduce((n, s) => n + (s.active ?? 0), 0)) }],
    });
    if (done) refresh();
  };

  const list = rounds.data ?? [];
  const live = (sections.data ?? []).filter(s => s.status === "OPEN");
  const seats = live.reduce((n, s) => n + s.capacity, 0);
  const taken = live.reduce((n, s) => n + (s.active ?? 0), 0);
  const full = live.filter(s => (s.seats_left ?? s.capacity - (s.active ?? 0)) <= 0);
  const thin = [...live].sort((a, b) => (a.active ?? 0) / a.capacity - (b.active ?? 0) / b.capacity).slice(0, 5);
  const editable = year?.status === "DRAFT";

  return (
    <div className="space-y-4">
      <WriteOutcome error={write.error} findings={write.findings} />
      {year?.status !== "APPROVED" && <p className="text-sm">Các đợt chỉ mở được sau khi Ban giám hiệu duyệt kế hoạch năm học; trừ đợt lấy nguyện vọng, phải công bố thời khóa biểu trước (Điều 6.6).</p>}
      {rounds.loading ? <Loading label="Đang tải các đợt…" /> : rounds.error ? <LoadError message={rounds.error} onRetry={rounds.reload} /> :
        list.length === 0 ? <Empty>Học kỳ chưa có đợt nào.</Empty> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Đợt</th><th>Kế hoạch</th><th>Trạng thái</th><th>Mở lúc</th><th>Đóng lúc</th><th /></tr></thead>
            <tbody>{list.map(r => {
              const state = roundState(r);
              return (
                <tr key={r.id}><td>{ROUND_KIND_LABEL[r.kind]}{r.notice?.text && <span className="block text-xs">{r.notice.text}</span>}</td>
                  <td>{viDate(r.planned_from)}–{viDate(r.planned_to)}</td><td>{ROUND_STATE_LABEL[state]}</td>
                  <td>{viDateTime(r.opened_at)}</td><td>{viDateTime(r.closed_at)}</td>
                  <td>{state !== "CLOSED" && <button type="button" className="fluent-btn-secondary" disabled={write.busy || year?.status !== "APPROVED"} onClick={() => toggle(r)}>
                    {state === "OPEN" ? "Đóng đợt" : "Mở đợt"}</button>}</td></tr>
              );
            })}</tbody>
          </table>
        )}
      {editable && (
        <form className="campus-card grid gap-2 sm:grid-cols-4" onSubmit={create} aria-label="Thêm đợt">
          <label className="text-sm">Đợt<select value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value as RoundKind })}>
            {kinds.map(k => <option key={k} value={k}>{ROUND_KIND_LABEL[k]}</option>)}</select></label>
          <label className="text-sm">Từ ngày<input type="date" required value={form.planned_from} onChange={e => setForm({ ...form, planned_from: e.target.value })} /></label>
          <label className="text-sm">Đến ngày<input type="date" required value={form.planned_to} onChange={e => setForm({ ...form, planned_to: e.target.value })} /></label>
          <label className="text-sm">Thông báo cho sinh viên<input value={form.text} onChange={e => setForm({ ...form, text: e.target.value })} /></label>
          {term.kind === "SUMMER" && <p className="text-xs sm:col-span-4">Học kỳ phụ chỉ mở lớp theo nguyện vọng: dùng đợt lấy nguyện vọng và đăng ký LOPNV.</p>}
          <button type="submit" className="fluent-btn-secondary sm:w-max" disabled={write.busy}>Thêm đợt</button>
        </form>
      )}
      <section className="campus-card space-y-1 text-sm" aria-label="Theo dõi sĩ số">
        <h2 className="text-base font-semibold">Sĩ số</h2>
        {sections.loading ? <p role="status">Đang tải…</p> : sections.error ? <p role="alert">{sections.error}</p> : live.length === 0 ? <p data-testid="empty">Chưa có lớp nào mở.</p> : (
          <>
            <p>{live.length} lớp mở · {taken}/{seats} chỗ đã đăng ký · {full.length} lớp đã đủ</p>
            <p>Lớp ít người đăng ký nhất: {thin.map(s => `${s.course_code} ${s.section_code} (${s.active ?? 0}/${s.capacity})`).join("; ")}</p>
          </>
        )}
      </section>
      {term.kind === "MAIN" && (
        <section className="campus-card space-y-2" aria-label="Danh sách khi đóng đợt">
          <h2 className="text-base font-semibold">Danh sách khi đóng đợt</h2>
          <div className="flex flex-wrap gap-2">
            {(Object.keys(REPORT_LABEL) as ReportKind[]).map(k => (
              <button key={k} type="button" aria-pressed={report === k} className={report === k ? "fluent-btn-primary" : "fluent-btn-secondary"} onClick={() => setReport(k)}>{REPORT_LABEL[k]}</button>
            ))}
          </div>
          {report && <RoundList termId={term.id} kind={report} />}
        </section>
      )}
    </div>
  );
}

function RoundList({ termId, kind }: { termId: string; kind: ReportKind }) {
  const data = useLoad(`report:${termId}:${kind}`, () => trainingApi.report(termId, kind));
  if (data.loading) return <Loading inline label="Đang lập danh sách…" />;
  if (data.error) return <LoadError message={data.error} onRetry={data.reload} />;
  const rows = data.data?.items ?? [];
  return (
    <div className="space-y-1 text-sm">
      <p>{data.data?.count ?? 0} sinh viên{data.data?.unknown_program ? ` · ${data.data.unknown_program} sinh viên chưa xác định được chương trình nên chưa tính` : ""}.</p>
      {rows.length === 0 ? <p data-testid="empty">Không có sinh viên nào trong danh sách.</p> : (
        <table className="campus-table w-full">
          <thead><tr><th>Mã SV</th><th>Họ tên</th><th>Lớp</th><th>Nội dung</th></tr></thead>
          <tbody>{rows.map(r => <tr key={r.student_code}><td>{r.student_code}</td><td>{r.display_name || "—"}</td><td>{r.class_code || "—"}</td><td>{r.message}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}
