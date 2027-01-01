"use client";

// Requests to be away from single sessions. A student picks sessions and says why; the lecturer of the class answers. This is not a
// leave of absence from studies nor a postponed exam: those are procedures of the office.
import React, { useState } from "react";
import { CalendarOff } from "lucide-react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { classesApi, type ClassDetail, type LeaveRequest, type LeaveStatus, type OwnAttendance } from "@/lib/records-api";
import { whenIn } from "@/lib/vn-date";
import { Empty, Loading, LoadError, NOTE_MIN, REASON_MAX, RecordOutcome, sessionText, useLoad, useRecordWrite } from "./shared";

const STATUS: Record<LeaveStatus, { label: MessageKey; tone?: string }> = {
  PENDING: { label: "lv.pending", tone: "warning" }, APPROVED: { label: "lv.approved", tone: "success" }, REJECTED: { label: "lv.rejected", tone: "danger" }, CANCELLED: { label: "lv.cancelled" },
};
/** The API takes requests for sessions of the last seven days (LEAVE_BACK) and refuses older ones. */
const BACK_MS = 7 * 86_400_000;

export function LeavePanel({ section }: { section: ClassDetail }) {
  const t = useT();
  const list = useLoad(`leaves:${section.id}`, () => classesApi.leaves({ section_id: section.id }));
  // After a request is sent or taken back the form starts again with the sessions that can be asked for now.
  const [round, setRound] = useState(0);
  const changed = () => { setRound(n => n + 1); list.reload(); };
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={t("cls.notYours")} onRetry={list.reload} />;
  return (
    <>
      {section.can.ask_leave && (section.leave_closed ? <p className="campus-note">{t("lv.closed")}</p> : <AskLeave sectionId={section.id} key={round} onSent={changed} />)}
      <section className="campus-panel rec-panel" aria-label={t("lv.title")}>
        <h2>{t("lv.title")}</h2>
        {!list.data ? <Loading label={t("lv.loading")} /> : list.data.items.length === 0 ? <Empty>{t(section.can.ask_leave ? "lv.none" : "lv.noneStaff")}</Empty> : (
          <ul className="campus-entries">{list.data.items.map(item => <Request key={item.id} item={item} staff={list.data!.can_decide} onDone={changed} />)}</ul>
        )}
      </section>
    </>
  );
}

/** Requests of all the lecturer's classes that wait for an answer; nothing at all when there are none. */
export function LeaveInbox() {
  const list = useLoad("leaves:pending", () => classesApi.leaves({ status: "PENDING" }));
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  // A request about sessions that are all off waits for nobody, until one of them is made up.
  const items = list.data?.items.filter(item => item.sessions.some(s => !s.cancelled)) ?? [];
  if (!items.length || !list.data?.can_decide) return null;
  return (
    <section className="campus-panel rec-panel" aria-label="Đơn xin nghỉ chờ trả lời">
      <h2>{items.length} đơn xin nghỉ chờ trả lời</h2>
      <ul className="campus-entries">{items.map(item => <Request key={item.id} item={item} staff named onDone={list.reload} />)}</ul>
    </section>
  );
}

function Request({ item, staff, named, onDone }: { item: LeaveRequest; staff: boolean; named?: boolean; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [refusing, setRefusing] = useState(false);
  const what = { label: t("lv.sessions"), value: item.sessions.map(s => sessionText(s, t)).join("; ") || "–" };
  const decide = async (approve: boolean, note = "") => {
    const done = await write.run(classesApi.decideLeave(item.id, approve, note), approve
      ? { title: "Duyệt đơn xin nghỉ?", confirmLabel: "Duyệt đơn", details: [{ label: "Sinh viên", value: `${item.student_code} ${item.display_name ?? ""}` }, what] }
      : { title: "Không duyệt đơn xin nghỉ?", confirmLabel: "Không duyệt", destructive: true, details: [{ label: "Lý do", value: note }] });
    if (done) { setRefusing(false); onDone(); } // the answered request stays in the list: without its form
  };
  const cancel = async () => {
    if (await write.run(classesApi.cancelLeave(item.id), { title: t("lv.cancelAsk"), confirmLabel: t("lv.cancel"), cancelLabel: t("lv.keep"), destructive: true, details: [what] })) onDone();
  };
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{staff ? `${item.student_code} ${item.display_name ?? ""}` : item.sessions.map(s => sessionText(s, t)).join("; ")}</strong>
        {staff && <span>{named && `${item.course_name}, lớp ${item.section_code}: `}{item.sessions.map(s => sessionText(s, t)).join("; ")}</span>}
        <span>{t("lv.reason")}: {item.reason}</span>
        {item.note && <span>{t("lv.answer")}: {item.note}</span>}
        <small>{t("lv.sent", { when: whenIn(item.created_at, t) })}</small>
      </div>
      <span className="campus-pill" data-tone={STATUS[item.status].tone}>{t(STATUS[item.status].label)}</span>
      {item.status === "PENDING" && (staff ? !refusing && (
        <span className="rec-actions">
          <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void decide(true)}>Duyệt<span className="sr-only"> đơn của {item.display_name}</span></button>
          <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => setRefusing(true)}>Không duyệt<span className="sr-only"> đơn của {item.display_name}</span></button>
        </span>
      ) : <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void cancel()}>{t("lv.cancel")}</button>)}
      {refusing && (
        <div className="campus-entry-form">
          <CheckedForm label="Không duyệt đơn" submit="Không duyệt" danger busy={write.busy} onClose={() => setRefusing(false)} onSubmit={data => void decide(false, String(data.get("note")).trim())}>
            <Field wide label={`Lý do không duyệt (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên đọc được lý do này."><textarea name="note" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do không duyệt" /></Field>
          </CheckedForm>
        </div>
      )}
      <RecordOutcome write={write} />
    </li>
  );
}

const askable = (own: OwnAttendance, now = Date.now()) => own.items.filter(s => !["CANCELLED", "NOT_IN_CLASS", "PRESENT", "EXCUSED"].includes(s.state)
  && Date.parse(s.starts_at) > now - BACK_MS && s.leave !== "PENDING" && s.leave !== "APPROVED");
const SHOWN = 6;

function AskLeave({ sectionId, onSent }: { sectionId: string; onSent: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [open, setOpen] = useState(false);
  const [all, setAll] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [none, setNone] = useState(false);
  const own = useLoad(open ? `leave-sessions:${sectionId}` : null, () => classesApi.own(sectionId));
  if (!open) return <button type="button" className="fluent-btn-primary rec-ask" onClick={() => setOpen(true)}><CalendarOff size={18} aria-hidden="true" />{t("lv.ask")}</button>;
  const sessions = own.data ? askable(own.data) : [];
  const send = async (data: FormData) => {
    setNone(chosen.length === 0);
    if (!chosen.length) return;
    if (await write.run(classesApi.askLeave({ section_id: sectionId, meeting_keys: chosen, reason: String(data.get("reason")).trim() }), { title: t("lv.askTitle"), confirmLabel: t("lv.send") })) onSent();
  };
  return (
    <section className="campus-panel rec-panel" aria-label={t("lv.ask")}>
      {own.error || own.forbidden ? <LoadError message={own.error} denied={t("cls.notYours")} onRetry={own.reload} /> : !own.data ? <Loading label={t("cls.loadingDays")} /> : sessions.length === 0 ? <Empty>{t("lv.noSessions")}</Empty> : (
        <CheckedForm label={t("lv.ask")} title={t("lv.ask")} note={t("lv.note")} submit={t("lv.send")} busy={write.busy} onSubmit={data => void send(data)} onClose={() => setOpen(false)} closeLabel={t("lv.close")}>
          <fieldset className="campus-field" data-wide>
            <legend>{t("lv.pick")}</legend>
            <ul className="rec-picks">{(all ? sessions : sessions.slice(0, SHOWN)).map(s => (
              <li key={s.key}><label><input type="checkbox" checked={chosen.includes(s.key)} onChange={event => { setChosen(now => event.target.checked ? [...now, s.key] : now.filter(key => key !== s.key)); setNone(false); }} /><span>{sessionText(s, t)}</span></label></li>
            ))}</ul>
            {!all && sessions.length > SHOWN && <button type="button" className="campus-text-button" onClick={() => setAll(true)}>{t("lv.more", { n: sessions.length - SHOWN })}</button>}
            {none && <p role="alert" className="campus-field-error">{t("lv.pickFirst")}</p>}
          </fieldset>
          <Field wide label={t("lv.why", { n: NOTE_MIN })} hint={t("lv.whyHint")}><textarea name="reason" rows={3} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need={t("lv.reason")} /></Field>
        </CheckedForm>
      )}
      <RecordOutcome write={write} />
    </section>
  );
}
