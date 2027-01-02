"use client";

// Requests to sit an exam later (QĐ 1486 Điều 9.2). The student asks, the training office answers, the lecturer sees it in the mark sheet.
import { KeepCodes } from "@/components/shared/Code";
import React, { useState } from "react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { examsApi, type ExamRequest, type ExamToDefer, type RequestStatus } from "@/lib/study-api";
import { momentText, whenIn } from "@/lib/vn-date";
import { Empty, KeepTyped, Loading, LoadError, NOTE_MIN, REASON_MAX, RecordOutcome, useLoad, useRecordWrite } from "./shared";

const STATUS: Record<RequestStatus, { label: MessageKey; tone?: string }> = {
  PENDING: { label: "exm.pending", tone: "warning" }, APPROVED: { label: "exm.approved", tone: "success" }, REJECTED: { label: "exm.rejected", tone: "danger" }, CANCELLED: { label: "exm.cancelled" },
};

export function ExamRequests({ staff }: { staff: boolean }) {
  const t = useT();
  const list = useLoad("exam-requests", examsApi.requests);
  const [asking, setAsking] = useState(false);
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={t("cls.notYours")} onRetry={list.reload} />;
  if (!list.data) return <Loading label={t("exm.loadingRequests")} />;
  const { items, can_ask } = list.data;
  const waiting = items.filter(x => x.status === "PENDING"), rest = items.filter(x => x.status !== "PENDING");
  const lines = (rows: ExamRequest[]) => <ul className="campus-entries">{rows.map(item => <Request key={item.id} item={item} staff={staff} onDone={list.reload} />)}</ul>;
  return (
    <>
      {!staff && asking && <Ask key={items.length} exams={can_ask} onDone={() => { setAsking(false); list.reload(); }} onClose={() => setAsking(false)} />}
      {staff && <section className="campus-panel rec-panel" aria-label="Đơn chờ trả lời"><h2>{waiting.length} đơn hoãn thi chờ trả lời</h2>{waiting.length ? lines(waiting) : <Empty>Không có đơn nào đang chờ.</Empty>}</section>}
      {(staff ? rest.length > 0 : true) && <section className="campus-panel rec-panel" aria-label={t(staff ? "exm.answered" : "exm.sentRequests")}><div className="campus-panel-head"><h2>{t(staff ? "exm.answered" : "exm.sentRequests")}</h2>{!staff && !asking && can_ask.length > 0 && <button type="button" className="fluent-btn-primary" onClick={() => setAsking(true)}>{t("exm.ask")}</button>}</div>{(staff ? rest : items).length ? lines(staff ? rest : items) : <Empty>{t("exm.noRequests")}</Empty>}</section>}
    </>
  );
}

function Ask({ exams, onDone, onClose }: { exams: ExamToDefer[]; onDone: () => void; onClose: () => void }) {
  const t = useT();
  const write = useRecordWrite();

  const send = async (form: FormData) => { if (await write.run(examsApi.askLater(String(form.get("exam")), String(form.get("reason")).trim()), { title: t("exm.askTitle"), confirmLabel: t("lv.send") })) onDone(); };
  return (
    <section className="campus-panel rec-panel" aria-label={t("exm.ask")}>
      <CheckedForm label={t("exm.ask")} title={t("exm.ask")} note={t("exm.askNote")} submit={t("lv.send")} busy={write.busy} closeLabel={t("lv.close")} onEdit={write.clear} onClose={onClose} onSubmit={form => void send(form)}>
        <Field wide label={t("exm.which")}><select name="exam" required>{exams.map(x => <option key={x.exam_id} value={x.exam_id}>{x.course_name}, {x.kind_label.toLowerCase()}, {momentText(x.starts_at, t)}</option>)}</select></Field>
        <Field wide label={t("lv.why", { n: NOTE_MIN })} hint={t("exm.whyHint")}><textarea name="reason" rows={3} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need={t("lv.reason")} /></Field><KeepTyped />
      </CheckedForm>
      <RecordOutcome write={write} />
    </section>
  );
}

function Request({ item, staff, onDone }: { item: ExamRequest; staff: boolean; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [refusing, setRefusing] = useState(false);
  const what = `${item.course_name}, ${item.section_code}`, who = [item.display_name, item.student_code].filter(Boolean).join(" · ");
  const decide = async (approve: boolean, note = "") => {
    if (await write.run(examsApi.answer(item.id, approve, note), approve ? { title: "Cho hoãn thi?", confirmLabel: "Cho hoãn thi", details: [{ label: "Sinh viên", value: who }, { label: "Kỳ thi", value: what }] }
      : { title: "Không cho hoãn thi?", confirmLabel: "Không cho hoãn", destructive: true, details: [{ label: "Lý do", value: note }] })) setRefusing(false);
    onDone(); // refused too: somebody may have answered in the meantime
  };
  const cancel = async () => { if (await write.run(examsApi.cancelRequest(item.id), { title: t("exm.cancelAsk"), confirmLabel: t("lv.cancel"), cancelLabel: t("lv.keep"), destructive: true })) write.clear(); onDone(); };
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{staff ? <KeepCodes text={who} /> : item.course_name}</strong>
        <span>{staff && `${what} · `}{item.starts_at && momentText(item.starts_at, t)}</span>
        <span>{t("lv.reason")}: {item.reason}</span>{item.note && <span>{t("exm.answer")}: {item.note}</span>}<small>{t("lv.sent", { when: whenIn(item.created_at, t) })}</small>
      </div>
      <span className="campus-pill" data-tone={STATUS[item.status].tone}>{t(STATUS[item.status].label)}</span>
      {staff && !refusing && (item.status === "PENDING" || item.status === "APPROVED") && <span className="rec-actions">
        {item.status === "PENDING" && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void decide(true)}>Cho hoãn<span className="sr-only"> thi {item.course_name}, {item.display_name}</span></button>}
        <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => setRefusing(true)}>{item.status === "PENDING" ? "Không cho" : "Rút lại"}<span className="sr-only"> hoãn thi {item.course_name}, {item.display_name}</span></button></span>}
      {!staff && item.status === "PENDING" && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void cancel()}>{t("lv.cancel")}</button>}
      {refusing && <div className="campus-entry-form"><CheckedForm label="Không cho hoãn thi" submit="Không cho hoãn" danger busy={write.busy} onClose={() => setRefusing(false)} onSubmit={form => void decide(false, String(form.get("note")).trim())}>
        <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên đọc được lý do này."><textarea name="note" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field><KeepTyped /></CheckedForm></div>}
      <RecordOutcome write={write} />
    </li>
  );
}
