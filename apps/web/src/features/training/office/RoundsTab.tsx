"use client";

// Tab 7 (plan item 7): the rounds of the term (ĐKMH, lấy nguyện vọng, đăng ký LOPNV, rút bớt). Open and close each with
// a confirm card that names what will happen (students notified, lists drawn up); follow the seats of the sections; and
// the two close-of-round lists of a main term: students under the credit minimum and students with no registration
// (Điều 7.3a, 19.5), which the app only lists; and the students whose registration is stopped over a late fee (Điều 19.4).
import React, { useState } from "react";
import { Plus } from "lucide-react";
import { DateInput } from "@/components/shared/DateInput";
import {
  ROUND_KIND_LABEL, ROUND_STATE_LABEL, roundLate, roundState, trainingApi, viDate, viDateTime,
  type RegistrationHold, type ReportKind, type RoundKind, type TrainingRound,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { ROUND_TONE } from "./OverviewTab";
import { Seats, seatsLeft } from "./SectionsTab";
import { Empty, Loading, LoadError, NOTE_MIN, sectionName, shortTerm, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { Field, CheckedForm } from "@/components/shared/fields";

const REPORT_LABEL: Record<ReportKind, string> = { BELOW_MIN: "Chưa đủ tín chỉ tối thiểu", NOT_REGISTERED: "Chưa đăng ký học phần nào" };
const REPORT_BASIS: Record<ReportKind, string> = { BELOW_MIN: "Điều 7.3a", NOT_REGISTERED: "Điều 19.5" };

export function RoundsTab({ term, year, reload, onOpenTab }: OfficeContext) {
  const rounds = useLoad(term ? `rounds:${term.id}` : null, () => trainingApi.rounds(term!.id));
  const sections = useLoad(term ? `sections:${term.id}:rounds` : null, () => trainingApi.sections(term!.id));
  const write = useTrainingWrite();
  const [form, setForm] = useState({ kind: "" as RoundKind | "", planned_from: "", planned_to: "", text: "" });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<TrainingRound | null>(null);
  const [report, setReport] = useState<ReportKind>("BELOW_MIN");

  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  const kinds = (Object.keys(ROUND_KIND_LABEL) as RoundKind[]).filter(k => term.kind === "MAIN" || k !== "ENROL");
  const kind = form.kind || kinds[0];
  const refresh = () => { rounds.reload(); sections.reload(); reload(); };

  const create = async () => {
    const done = await write.run(trainingApi.createRound(term.id, { kind, planned_from: form.planned_from, planned_to: form.planned_to,
      ...(form.text.trim() ? { notice: { text: form.text.trim() } } : {}) }), {
      title: "Thêm đợt vào kế hoạch?", confirmLabel: "Thêm đợt",
    });
    if (done) { setForm({ kind: "", planned_from: "", planned_to: "", text: "" }); setAdding(false); refresh(); }
  };
  const edit = (round: TrainingRound) => {
    write.clear(); setAdding(false); setEditing(round);
    setForm({ kind: round.kind, planned_from: round.planned_from ?? "", planned_to: round.planned_to ?? "", text: round.notice?.text ?? "" });
  };
  const closeForm = () => { setAdding(false); setEditing(null); setForm({ kind: "", planned_from: "", planned_to: "", text: "" }); };
  const save = async (round: TrainingRound) => {
    const text = form.text.trim();
    const done = await write.run(trainingApi.updateRound(round.id, { planned_from: form.planned_from, planned_to: form.planned_to,
      // The other settings of the round (a reason required, credits left after a withdrawal) stay as they are.
      ...(text !== (round.notice?.text ?? "") ? { notice: { ...round.notice, text: text || undefined } } : {}) }), {
      title: "Lưu thay đổi của đợt?", confirmLabel: "Lưu đợt",
    });
    if (done) { closeForm(); refresh(); }
  };
  const remove = async (round: TrainingRound) => {
    const done = await write.run(trainingApi.deleteRound(round.id), {
      title: `Bỏ đợt ${ROUND_KIND_LABEL[round.kind].toLowerCase()} khỏi kế hoạch?`, confirmLabel: "Bỏ đợt", destructive: true,
      details: [{ label: "Học kỳ", value: term.name }, { label: "Kế hoạch", value: `${viDate(round.planned_from)} – ${viDate(round.planned_to)}` }],
    });
    if (done) { closeForm(); refresh(); }
  };
  const list = rounds.data ?? [];
  const live = (sections.data ?? []).filter(s => s.status === "OPEN");
  const seats = live.reduce((n, s) => n + s.capacity, 0);
  const taken = live.reduce((n, s) => n + (s.active ?? 0), 0);
  const full = live.filter(s => seatsLeft(s) <= 0);
  const waiting = live.reduce((n, s) => n + (s.waiting ?? 0), 0);
  const thin = [...live].sort((a, b) => (a.active ?? 0) / a.capacity - (b.active ?? 0) / b.capacity).slice(0, 5);
  const editable = year?.status === "DRAFT";
  const approved = year?.status === "APPROVED";

  const toggle = async (round: TrainingRound) => {
    const opening = roundState(round) !== "OPEN";
    const again = roundState(round) === "CLOSED";
    const done = await write.run(opening ? trainingApi.openRound(round.id) : trainingApi.closeRound(round.id), {
      title: `${again ? "Mở lại" : opening ? "Mở" : "Đóng"} đợt ${ROUND_KIND_LABEL[round.kind].toLowerCase()}?`,
      confirmLabel: again ? "Mở lại đợt" : opening ? "Mở đợt" : "Đóng đợt", destructive: !opening,
      description: opening ? undefined : "Sinh viên không làm được gì trong đợt này nữa cho đến khi đợt được mở lại.",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Kế hoạch", value: `${viDate(round.planned_from)} – ${viDate(round.planned_to)}` },
        { label: "Số lớp đang mở", value: String(live.length) }, { label: "Số lượt đăng ký", value: String(taken) }],
    });
    if (done) refresh();
  };

  return (
    <>
      <section className="campus-panel" aria-label="Các đợt">
        <div className="campus-panel-head">
          <h2>Các đợt của {shortTerm(term.name)}</h2>
          {editable && !adding && !editing && list.length > 0 && <button type="button" className="campus-text-button" onClick={() => { write.clear(); setAdding(true); }}><Plus size={18} aria-hidden="true" />Thêm đợt</button>}
        </div>
        {!approved && <p className="campus-note">Mở được đợt sau khi Ban Giám hiệu duyệt kế hoạch năm học. Trừ đợt lấy nguyện vọng, còn phải công bố thời khóa biểu trước (Điều 6.6).</p>}
        {approved && term.status === "PLANNING" && list.some(r => r.kind !== "WISH_COLLECT" && roundState(r) !== "OPEN") && (
          <p className="campus-note">Đợt đăng ký mở được sau khi công bố thời khóa biểu (Điều 6.6). <button type="button" className="campus-text-button" onClick={() => onOpenTab("publish")}>Đến phần Công bố</button></p>
        )}
        <WriteOutcome error={write.error} findings={write.findings} />
        {(adding || editing) && (
          <CheckedForm label={editing ? "Sửa đợt" : "Thêm đợt"} title={editing ? "Sửa đợt" : "Thêm đợt"} submit={editing ? "Lưu đợt" : "Thêm đợt"} busy={write.busy}
            onSubmit={() => editing ? save(editing) : create()} onClose={closeForm}
            note={term.kind === "SUMMER" ? "Học kỳ phụ chỉ mở lớp theo nguyện vọng: dùng đợt lấy nguyện vọng rồi đợt đăng ký lớp nguyện vọng." : undefined}>
            <Field label="Loại đợt" hint={editing ? "Đổi loại thì bỏ đợt này và thêm đợt khác." : undefined}><select value={kind} disabled={!!editing} onChange={e => setForm({ ...form, kind: e.target.value as RoundKind })}>
              {kinds.map(k => <option key={k} value={k}>{ROUND_KIND_LABEL[k]}</option>)}</select></Field>
            <Field label="Từ ngày"><DateInput required value={form.planned_from} onChange={e => setForm({ ...form, planned_from: e.target.value })} /></Field>
            <Field label="Đến ngày"><DateInput required min={form.planned_from || undefined} value={form.planned_to} onChange={e => setForm({ ...form, planned_to: e.target.value })} /></Field>
            <Field label={<>Lời nhắn cho sinh viên <small>(không bắt buộc)</small></>} wide><input maxLength={2000} value={form.text} onChange={e => setForm({ ...form, text: e.target.value })} /></Field>
          </CheckedForm>
        )}
        {rounds.loading && !rounds.data ? <Loading label="Đang tải các đợt…" /> : rounds.error ? <LoadError message={rounds.error} onRetry={rounds.reload} /> :
          list.length === 0 ? !adding && (
            <div className="campus-empty-state" data-testid="empty">
              <p>{editable ? "Học kỳ chưa có đợt nào. Thêm các đợt trước khi trình Ban Giám hiệu." : "Học kỳ không có đợt đăng ký nào trong kế hoạch."}</p>
              {editable && <button type="button" className="fluent-btn-primary" onClick={() => setAdding(true)}>Thêm đợt</button>}
            </div>
          ) : (
            <ul className="campus-entries">{list.map(r => {
              const state = roundState(r);
              return (
                <li key={r.id} className="campus-entry" data-muted={state === "CLOSED" ? "" : undefined}>
                  <div className="campus-entry-what">
                    <strong>{ROUND_KIND_LABEL[r.kind]}</strong>
                    <span>Kế hoạch {viDate(r.planned_from)} – {viDate(r.planned_to)}</span>
                    {(r.opened_at || r.closed_at) && <small>{r.opened_at && `Mở lúc ${viDateTime(r.opened_at)}`}{r.closed_at && `, đóng lúc ${viDateTime(r.closed_at)}`}</small>}
                    {r.notice?.text && <small>Lời nhắn: {r.notice.text}</small>}
                  </div>
                  <span className="campus-pill" data-tone={roundLate(r) ? "warning" : ROUND_TONE[state]}>{roundLate(r) ? "Quá ngày, chưa đóng" : ROUND_STATE_LABEL[state]}</span>
                  {state === "PLANNED" && editable && editing?.id !== r.id && <>
                    <button type="button" className="campus-text-button" disabled={write.busy} aria-label={`Sửa đợt ${ROUND_KIND_LABEL[r.kind].toLowerCase()}`} onClick={() => edit(r)}>Sửa</button>
                    <button type="button" className="campus-text-button" disabled={write.busy} aria-label={`Bỏ đợt ${ROUND_KIND_LABEL[r.kind].toLowerCase()}`} onClick={() => void remove(r)}>Bỏ</button>
                  </>}
                  {approved && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => toggle(r)}>{state === "OPEN" ? "Đóng đợt" : state === "CLOSED" ? "Mở lại đợt" : "Mở đợt"}</button>}
                </li>
              );
            })}</ul>
          )}
      </section>
      <section className="campus-panel" aria-label="Theo dõi sĩ số">
        <h2>Sĩ số</h2>
        {sections.loading && !sections.data ? <Loading label="Đang tải sĩ số…" /> : sections.error ? <LoadError message={sections.error} onRetry={sections.reload} /> : live.length === 0 ? <p className="campus-note" data-testid="empty">Chưa có lớp nào mở.</p> : (
          <>
            <div className="tr-numbers">
              <p><strong>{live.length}</strong><span>lớp đang mở</span></p>
              <p><strong>{taken}</strong><span>lượt đăng ký trên {seats} chỗ</span></p>
              <p><strong>{full.length}</strong><span>lớp đã đủ chỗ</span></p>
              {waiting > 0 && <p><strong>{waiting}</strong><span>lượt chờ chỗ</span></p>}
            </div>
            <h3 className="tr-sub">{thin.length} lớp vắng nhất</h3>
            <ul className="campus-lines">{thin.map(s => <li key={s.id}><strong>{s.course_name}</strong><span>{sectionName(s)}</span><Seats section={s} /></li>)}</ul>
          </>
        )}
      </section>
      <Holds termId={term.id} editable={term.status !== "FINALIZED"} />
      {term.kind === "MAIN" && (
        <section className="campus-panel" aria-label="Danh sách khi đóng đợt">
          <h2>Sinh viên cần nhắc khi đóng đợt</h2>
          <div className="campus-quick" role="group" aria-label="Loại danh sách">
            {(Object.keys(REPORT_LABEL) as ReportKind[]).map(k => <button key={k} type="button" aria-pressed={report === k} onClick={() => setReport(k)}>{REPORT_LABEL[k]}</button>)}
          </div>
          <RoundList key={report} termId={term.id} kind={report} />
        </section>
      )}
    </>
  );
}

const LIST_STEP = 20;

/** The student codes of a pasted list: one per line, or parted by commas, semicolons or spaces. */
export const codesOf = (text: string) => [...new Set(text.split(/[\s,;]+/).filter(Boolean))];

function Holds({ termId, editable }: { termId: string; editable: boolean }) {
  const list = useLoad(`holds:${termId}`, () => trainingApi.holds(termId));
  const write = useTrainingWrite();
  const [form, setForm] = useState<{ codes: string; note: string } | null>(null);
  const [shown, setShown] = useState(LIST_STEP);
  const rows = list.data ?? [];
  const add = async () => {
    if (!form) return;
    const done = await write.run(trainingApi.setHolds(termId, codesOf(form.codes), form.note.trim()), { title: "Dừng đăng ký của các sinh viên này?", confirmLabel: "Dừng đăng ký", destructive: true });
    if (done) { setForm(null); list.reload(); }
  };
  const lift = async (hold: RegistrationHold) => {
    const done = await write.run(trainingApi.liftHold(hold.id), { title: "Cho sinh viên đăng ký trở lại?", confirmLabel: "Cho đăng ký lại",
      details: [{ label: "Sinh viên", value: hold.display_name ? `${hold.display_name} (${hold.student_code})` : hold.student_code }, { label: "Lời nhắn khi dừng", value: hold.note }] });
    if (done) list.reload();
  };
  return (
    <section className="campus-panel" aria-label="Dừng đăng ký do học phí">
      <div className="campus-panel-head">
        <h2>Dừng đăng ký do học phí{rows.length > 0 && <> <small className="campus-count">{rows.length}</small></>}</h2>
        {editable && !form && <button type="button" className="campus-text-button" onClick={() => { write.clear(); setForm({ codes: "", note: "" }); }}><Plus size={18} aria-hidden="true" />Nhập danh sách</button>}
      </div>
      <p className="campus-note">Sinh viên nộp học phí muộn so với thời hạn không được đăng ký học tập ở học kỳ tiếp theo (QĐ 1486 Điều 19.4). Danh sách do phòng Tài chính chuyển sang.</p>
      <WriteOutcome error={write.error} findings={write.findings} />
      {form && (
        <CheckedForm label="Nhập danh sách dừng đăng ký" title="Nhập danh sách" submit="Dừng đăng ký" danger busy={write.busy} onSubmit={() => void add()} onClose={() => setForm(null)}>
          <Field label="Mã sinh viên" hint="Mỗi dòng một mã, hoặc cách nhau bằng dấu phẩy." wide><textarea required rows={4} value={form.codes} onChange={e => setForm({ ...form, codes: e.target.value })} /></Field>
          <Field label={`Lời nhắn (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên đọc được lời này: nợ của học kỳ nào, liên hệ ở đâu." wide><textarea required data-min={NOTE_MIN} maxLength={1000} rows={2} value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></Field>
        </CheckedForm>
      )}
      {list.loading && !list.data ? <Loading label="Đang tải danh sách…" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> :
        rows.length === 0 ? !form && <Empty>Không có sinh viên nào đang bị dừng đăng ký.</Empty> : (
          <ul className="campus-entries">{rows.slice(0, shown).map(h => (
            <li key={h.id} className="campus-entry">
              <div className="campus-entry-what"><strong>{h.display_name ? `${h.display_name} (${h.student_code})` : h.student_code}</strong><span>{h.note}</span>
                <small>Dừng từ {viDateTime(h.created_at)}{h.class_code ? `, lớp ${h.class_code}` : ""}</small></div>
              <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void lift(h)}>Cho đăng ký lại<span className="sr-only"> {h.student_code}</span></button>
            </li>))}</ul>
        )}
      {rows.length > shown && <button type="button" className="campus-text-button" onClick={() => setShown(n => n + LIST_STEP * 5)}>Xem thêm, còn {rows.length - shown} sinh viên</button>}
    </section>
  );
}

function RoundList({ termId, kind }: { termId: string; kind: ReportKind }) {
  const data = useLoad(`report:${termId}:${kind}`, () => trainingApi.report(termId, kind));
  const [shown, setShown] = useState(LIST_STEP);
  if (data.loading) return <Loading label="Đang lập danh sách…" />;
  if (data.error) return <LoadError message={data.error} onRetry={data.reload} />;
  const rows = data.data?.items ?? [];
  const unknown = data.data?.unknown_program;
  return (
    <>
      <p className="campus-note">{data.data?.count ?? 0} sinh viên. Căn cứ: {REPORT_BASIS[kind]}.{unknown ? ` ${unknown} sinh viên chưa rõ chương trình đào tạo nên chưa tính.` : ""}</p>
      {rows.length > 0 && (
        <table className="campus-table campus-rows">
          <thead><tr><th scope="col">Sinh viên</th><th scope="col">Lớp</th><th scope="col">Tình trạng</th></tr></thead>
          <tbody>{rows.slice(0, shown).map(r => <tr key={r.student_code}><th scope="row">{r.display_name || r.student_code}{r.display_name && <small>{r.student_code}</small>}</th><td data-label="Lớp">{r.class_code || "Chưa rõ"}</td><td data-label="Tình trạng">{r.message}</td></tr>)}</tbody>
        </table>
      )}
      {rows.length > shown && <button type="button" className="campus-text-button" onClick={() => setShown(n => n + LIST_STEP * 5)}>Xem thêm, còn {rows.length - shown} sinh viên</button>}
    </>
  );
}
