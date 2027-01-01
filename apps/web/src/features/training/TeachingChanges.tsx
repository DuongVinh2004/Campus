"use client";

// /teaching (Vietnamese only): a lecturer cannot teach one session and says when to make it up; the training office decides; what is called off
// and not made up yet stays on a list. No HUCE document on this procedure is in the project, so the page says it is a proposal.
import React, { useState } from "react";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import { teachingApi, type MakeupPlace, type TaughtSession, type TeachingChanges as Data, type TeachingRequest, type TeachingTerm } from "@/lib/study-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { dayName, slotText, whenIn } from "@/lib/vn-date";
import { periodUnit } from "./WeekGrid";
import { KeepTyped } from "@/features/records/shared";
import { Code } from "@/components/shared/Code";
import { Empty, Forbidden, Loading, LoadError, NOTE_MIN, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";

/** UAM teaching.request, training.schedule, training.assign. The system administrator schedules too. */
const READERS = ["LECTURER", "TRAINING_OFFICER", "SYSTEM_ADMIN"];
const TONE: Record<TeachingRequest["status"], string | undefined> = { PENDING: "warning", APPROVED: "success", REJECTED: "danger", RETRACTED: undefined };

export function TeachingChanges() {
  const gate = roleGate(useShellActor(), READERS);
  const list = useLoad(gate === "call" ? "teaching" : null, teachingApi.all);
  if (gate === "deny" || list.forbidden) return <Forbidden who="giảng viên và Phòng Đào tạo" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading label="Đang tải lịch nghỉ, bù…" />;
  const data = list.data;
  const waiting = data.items.filter(x => x.status === "PENDING"), rest = data.items.filter(x => x.status !== "PENDING");
  return (
    <div className="tr-office rec">
      {data.can_ask && <Ask key={data.items.length} data={data} onDone={list.reload} />}
      {(data.can_decide || waiting.length > 0) && <section className="campus-panel rec-panel" aria-label="Đơn chờ trả lời"><h2>{waiting.length} đơn xin nghỉ dạy chờ trả lời</h2>
        {waiting.length ? <ul className="campus-entries">{waiting.map(x => <Request key={x.id} item={x} data={data} onDone={list.reload} />)}</ul> : <Empty>Không có đơn nào đang chờ.</Empty>}</section>}
      <section className="campus-panel rec-panel" aria-label="Buổi cần dạy bù"><h2>{data.to_make_up.length} buổi nghỉ chưa có buổi bù</h2>
        {data.to_make_up.length ? <ul className="campus-entries">{data.to_make_up.map(x => <CalledOff key={`${x.meeting_id}${x.week}`} item={x} data={data} onDone={list.reload} />)}</ul> : <Empty>Mọi buổi nghỉ đều đã có buổi bù.</Empty>}</section>
      {data.made_up.length > 0 && <section className="campus-panel rec-panel" aria-label="Buổi dạy bù"><h2>Buổi dạy bù đã xếp</h2><ul className="campus-entries">{data.made_up.map(x => <CalledOff key={`${x.meeting_id}${x.week}`} item={x} data={data} onDone={list.reload} />)}</ul></section>}
      {rest.length > 0 && <section className="campus-panel rec-panel" aria-label="Đơn đã trả lời"><h2>Đơn đã trả lời</h2><ul className="campus-entries">{rest.slice(0, 50).map(x => <Request key={x.id} item={x} data={data} onDone={list.reload} />)}</ul></section>}
      <p className="campus-note">Quy trình này là đề xuất của ứng dụng; tài liệu đang có của trường chưa quy định cách xin nghỉ dạy và dạy bù.</p>
      <SimulatedNote />
    </div>
  );
}

const termOf = (data: Data, id: string) => data.terms.find(term => term.id === id);
const placeText = (place: MakeupPlace, term: TeachingTerm | undefined, t: Parameters<typeof dayName>[1]) => {
  const from = term?.periods.find(p => p.no === place.period_from), to = term?.periods.find(p => p.no === place.period_to);
  return `${dayName(place.day, t)}, ${from && to ? `${from.starts} – ${to.ends}` : `tiết ${place.period_from}–${place.period_to}`}${place.room_code ? `, ${place.room_code}` : ""}`;
};

/** Day, first and last period, and for the office a free room. */
function PlaceFields({ term, place, onPlace, rooms, original, seats = 0 }: { term: TeachingTerm; place: MakeupPlace; onPlace: (place: MakeupPlace) => void; rooms?: boolean; original: string; seats?: number }) {
  const ready = !!place.day && place.period_from <= place.period_to;
  const free = useLoad(rooms && ready ? `free:${term.id}:${place.day}:${place.period_from}:${place.period_to}` : null, () => teachingApi.rooms(term.id, place));
  // Rooms that hold the class come first; the others are named, so that nobody wonders where they went.
  const list = [...(free.data ?? [])].sort((a, b) => Number(a.capacity < seats) - Number(b.capacity < seats));
  const unit = periodUnit(term.periods);
  const slot = (key: "period_from" | "period_to") => <select value={place[key]} onChange={event => onPlace({ ...place, [key]: Number(event.target.value), ...(key === "period_from" && Number(event.target.value) > place.period_to ? { period_to: Number(event.target.value) } : {}) })}>
    {term.periods.map(p => <option key={p.no} value={p.no} disabled={key === "period_to" && p.no < place.period_from}>{unit} {p.no} ({key === "period_from" ? p.starts : p.ends})</option>)}</select>;
  return (
    <>
      <Field label="Ngày dạy bù"><DateInput required value={place.day} min={term.starts_on} max={term.ends_on} onChange={event => onPlace({ ...place, day: event.target.value })} /></Field>
      <Field label="Từ">{slot("period_from")}</Field>
      <Field label="Đến">{slot("period_to")}</Field>
      {rooms && <Field label="Phòng" hint={free.error ?? (ready && free.data && !list.some(r => r.room_code === original) ? `Phòng cũ ${original} không trống vào giờ này.` : undefined)}>
        <select required value={place.room_code ?? ""} data-need="phòng" onChange={event => onPlace({ ...place, room_code: event.target.value })}><option value="" disabled>{ready ? free.data ? "Chọn phòng trống" : "Đang tìm phòng…" : "Chọn ngày và tiết trước"}</option>
          {place.room_code && !list.some(r => r.room_code === place.room_code) && <option value={place.room_code}>{place.room_code} (đề xuất)</option>}
          {list.map(r => <option key={r.room_code} value={r.room_code} disabled={r.capacity < seats}>{r.room_code}, {r.capacity} chỗ{r.capacity < seats && ", không đủ cho lớp"}</option>)}</select></Field>}
    </>
  );
}

/** The periods the session had, so that a make-up session is as long as the one it replaces. */
const sameLength = (item: TaughtSession, term: TeachingTerm): MakeupPlace => {
  const clockOf = (iso: string) => new Date(Date.parse(iso) + 7 * 3600000).toISOString().slice(11, 16);
  const from = term.periods.find(p => p.starts === clockOf(item.planned.starts_at))?.no ?? term.periods[0].no;
  return { day: "", period_from: from, period_to: term.periods.find(p => p.ends === clockOf(item.planned.ends_at))?.no ?? from };
};

function Ask({ data, onDone }: { data: Data; onDone: () => void }) {
  const t = useT();
  const write = useTrainingWrite();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState("");
  const [makeup, setMakeup] = useState(true);
  const [place, setPlace] = useState<MakeupPlace | null>(null);
  if (!open) return data.mine.length ? <button type="button" className="fluent-btn-primary rec-ask rec-headed" onClick={() => setOpen(true)}>Xin nghỉ dạy một buổi</button> : <p className="campus-note">{data.items.some(x => x.mine && x.status === "PENDING") ? "Mọi buổi dạy của bạn trong 8 tuần tới đều đã có đơn chờ trả lời." : "Bạn không có buổi dạy nào trong 8 tuần tới."}</p>;
  const item = data.mine.find(x => `${x.meeting_id}|${x.week}` === chosen);
  const term = item && termOf(data, item.term_id);
  const pick = (key: string) => { setChosen(key); write.clear(); const next = data.mine.find(x => `${x.meeting_id}|${x.week}` === key); const its = next && termOf(data, next.term_id); setPlace(next && its ? sameLength(next, its) : null); };
  const send = async (form: FormData) => {
    if (!item) return;
    if (await write.run(teachingApi.ask({ meeting_id: item.meeting_id, week: item.week, reason: String(form.get("reason")).trim(), ...(makeup && place ? { makeup: place } : {}) }), { title: "Gửi đơn xin nghỉ dạy?", confirmLabel: "Gửi đơn" })) onDone();
  };
  return (
    <section className="campus-panel rec-panel" aria-label="Xin nghỉ dạy">
      <CheckedForm label="Xin nghỉ dạy" title="Xin nghỉ dạy một buổi" note="Phòng Đào tạo trả lời. Khi chưa được duyệt, buổi học vẫn diễn ra theo lịch." submit="Gửi đơn" busy={write.busy} onEdit={write.clear} onClose={() => setOpen(false)} onSubmit={form => void send(form)}>
        <Field wide label="Buổi xin nghỉ"><select required value={chosen} data-need="buổi xin nghỉ" onChange={event => pick(event.target.value)}><option value="" disabled>Chọn buổi</option>
          {data.mine.map(x => <option key={`${x.meeting_id}|${x.week}`} value={`${x.meeting_id}|${x.week}`}>{slotText(x.held!.starts_at, x.held!.ends_at, t)}, {x.course_name} ({x.section_code})</option>)}</select></Field>
        <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên của lớp đọc được khi đơn được duyệt."><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={1000} data-need="lý do" /></Field>
        <div className="campus-field" data-wide><div className="rec-checks"><label><input type="checkbox" checked={makeup} onChange={event => setMakeup(event.target.checked)} /> Đề xuất luôn buổi dạy bù</label></div></div>
        {makeup && term && place && <PlaceFields term={term} place={place} onPlace={setPlace} original={item.planned.room_code} />}
        <KeepTyped />
      </CheckedForm>
      <WriteOutcome error={write.error} findings={write.findings} />
    </section>
  );
}

function Request({ item, data, onDone }: { item: TeachingRequest; data: Data; onDone: () => void }) {
  const t = useT();
  const write = useTrainingWrite();
  const term = termOf(data, item.term_id);
  const [form, setForm] = useState<"yes" | "no" | null>(null);
  const [how, setHow] = useState<"as" | "other" | "none">(item.proposed ? "as" : "none");
  const [place, setPlace] = useState<MakeupPlace | null>(() => term ? item.proposed ?? sameLength(item, term) : null);
  const facts = [{ label: "Lớp", value: `${item.course_name}, ${item.section_code}` }, { label: "Giảng viên xin nghỉ", value: item.asked_by ?? item.lecturer_name ?? "" }];
  const decide = async (approve: boolean, note: string) => {
    if (await write.run(teachingApi.decide(item.id, { approve, ...(note ? { note } : {}), ...(approve && how !== "as" ? { makeup: how === "none" ? null : place } : {}) }), approve ? { title: "Duyệt đơn xin nghỉ dạy?", confirmLabel: "Duyệt đơn", details: facts }
      : { title: "Không duyệt đơn xin nghỉ dạy?", confirmLabel: "Không duyệt", destructive: true, details: facts })) onDone();
  };
  const retract = async () => { if (await write.run(teachingApi.retract(item.id), { title: "Rút đơn xin nghỉ dạy?", confirmLabel: "Rút đơn", cancelLabel: "Giữ đơn", destructive: true })) onDone(); };
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{item.course_name}, lớp <Code>{item.section_code}</Code></strong>
        <span>Nghỉ: {slotText(item.planned.starts_at, item.planned.ends_at, t)}, <Code>{item.planned.room_code}</Code></span>
        <span>{item.proposed ? `Đề xuất bù: ${placeText(item.proposed, term, t)}` : "Chưa đề xuất buổi bù"}</span>
        <span>{!item.mine && `${item.asked_by ?? item.lecturer_name}: `}{item.ask_reason}</span>{item.status === "PENDING" && item.lecturer_changed && <span className="campus-warn">Lớp đã đổi giảng viên sau khi gửi đơn nên đơn này không duyệt được.</span>}{item.note && <span>Trả lời: {item.note}</span>}<small>Gửi {whenIn(item.created_at, t)}</small>
      </div>
      <span className="campus-pill" data-tone={TONE[item.status]}>{item.status_label}</span>
      {item.status === "PENDING" && !form && <span className="rec-actions">
        {data.can_decide && !item.lecturer_changed && <button type="button" className="fluent-btn-secondary" onClick={() => setForm("yes")}>Duyệt<span className="sr-only"> đơn lớp {item.section_code}</span></button>}
        {data.can_decide && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setForm("no")}>Không duyệt<span className="sr-only"> đơn lớp {item.section_code}</span></button>}
        {item.mine && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void retract()}>Rút đơn</button>}
      </span>}
      {form && <div className="campus-entry-form"><CheckedForm key={form} label={form === "yes" ? "Duyệt đơn" : "Không duyệt"} submit={form === "yes" ? "Duyệt đơn" : "Không duyệt"} danger={form === "no"} busy={write.busy} onEdit={write.clear} onClose={() => { setForm(null); write.clear(); }} onSubmit={data_ => void decide(form === "yes", String(data_.get("note") ?? "").trim())}>
        {form === "yes" && <fieldset className="campus-field" data-wide><legend>Buổi dạy bù</legend><div className="rec-checks">
          {item.proposed && <label><input type="radio" name="how" checked={how === "as"} onChange={() => setHow("as")} /> Như giảng viên đề xuất</label>}
          <label><input type="radio" name="how" checked={how === "other"} onChange={() => setHow("other")} /> Xếp ngày, giờ hoặc phòng khác</label>
          <label><input type="radio" name="how" checked={how === "none"} onChange={() => setHow("none")} /> Để sau, đưa vào danh sách cần dạy bù</label></div></fieldset>}
        {form === "yes" && how === "other" && term && place && <PlaceFields term={term} place={place} onPlace={setPlace} rooms original={item.planned.room_code} seats={item.capacity} />}
        <Field wide label={form === "no" ? `Lý do không duyệt (ít nhất ${NOTE_MIN} ký tự)` : "Ghi chú cho giảng viên (không bắt buộc)"}><textarea name="note" rows={2} required={form === "no"} data-min={form === "no" ? NOTE_MIN : undefined} maxLength={1000} data-need="lý do" /></Field><KeepTyped />
      </CheckedForm></div>}
      <WriteOutcome error={write.error} findings={write.findings} />
    </li>
  );
}

function CalledOff({ item, data, onDone }: { item: TaughtSession; data: Data; onDone: () => void }) {
  const t = useT();
  const write = useTrainingWrite();
  const term = termOf(data, item.term_id);
  const [form, setForm] = useState<"set" | "cancel" | null>(null);
  const [place, setPlace] = useState<MakeupPlace | null>(() => term ? sameLength(item, term) : null);
  const past = !!item.held && Date.parse(item.held.starts_at) <= Date.now();
  const save = async (reason: string) => {
    const done = form === "set" ? place && await write.run(teachingApi.setMakeup({ meeting_id: item.meeting_id, week: item.week, reason, makeup: place }), { title: "Xếp buổi dạy bù?", confirmLabel: "Xếp buổi bù" })
      : await write.run(teachingApi.cancelMakeup({ meeting_id: item.meeting_id, week: item.week, reason }), { title: "Hủy buổi dạy bù?", confirmLabel: "Hủy buổi bù", cancelLabel: "Giữ lại", destructive: true });
    if (done) onDone();
  };
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{item.course_name}, lớp <Code>{item.section_code}</Code></strong>
        <span>Nghỉ: {slotText(item.planned.starts_at, item.planned.ends_at, t)}</span>
        {item.held && <span>Bù: {slotText(item.held.starts_at, item.held.ends_at, t)}, <Code>{item.held.room_code}</Code></span>}
        <small>{item.lecturer_name}{item.reason && `. ${item.reason}`}</small>
      </div>
      {data.can_decide && !form && !past && <span className="rec-actions"><button type="button" className="fluent-btn-secondary" onClick={() => setForm("set")}>{item.made_up ? "Đổi buổi bù" : "Xếp buổi bù"}<span className="sr-only"> lớp {item.section_code}</span></button>
        {item.made_up && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setForm("cancel")}>Hủy buổi bù<span className="sr-only"> lớp {item.section_code}</span></button>}</span>}
      {!data.can_decide && !item.held && <span className="rec-share">Phòng Đào tạo sẽ xếp buổi bù</span>}
      {past && <span className="campus-pill" data-tone="success">Đã dạy bù</span>}
      {form && <div className="campus-entry-form"><CheckedForm key={form} label={form === "set" ? "Xếp buổi bù" : "Hủy buổi bù"} submit={form === "set" ? "Xếp buổi bù" : "Hủy buổi bù"} danger={form === "cancel"} busy={write.busy} onEdit={write.clear} onClose={() => { setForm(null); write.clear(); }} onSubmit={form_ => void save(String(form_.get("reason")).trim())}>
        {form === "set" && term && place && <PlaceFields term={term} place={place} onPlace={setPlace} rooms original={item.planned.room_code} seats={item.capacity} />}
        <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Cả lớp đọc được."><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={1000} data-need="lý do" /></Field><KeepTyped />
      </CheckedForm></div>}
      <WriteOutcome error={write.error} findings={write.findings} />
    </li>
  );
}
