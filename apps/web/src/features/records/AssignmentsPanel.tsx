"use client";

// The part "Bài tập" of a class. `&assignment=` in the address opens one; what a person may do with it comes from the API.
import React, { useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowLeft, ChevronDown, ChevronRight, FileUp, Paperclip, Plus, X } from "lucide-react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { fileSize } from "@/lib/file-size";
import { tellDone } from "@/lib/mutation-feedback";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { saveFile, type ClassDetail } from "@/lib/records-api";
import { assignmentsApi, type Assignment, type AssignmentItem, type Attempt, type HandedFile } from "@/lib/study-api";
import { trainingErrorMessage } from "@/lib/training-api";
import { momentText, whenIn, whenText } from "@/lib/vn-date";
import { AssignmentForm } from "./AssignmentForm";

import { Empty, Loading, LoadError, RecordOutcome, useLoad, useNumbers, useRecordWrite, useUnsaved } from "./shared";

// Only who marks the class opens this.
const MarkAssignment = dynamic(() => import("./MarkAssignment").then(module => module.MarkAssignment), { loading: () => <Loading /> });

export const assignmentHref = (sectionId: string, id?: string) => `/classes?id=${encodeURIComponent(sectionId)}&tab=assignments${id ? `&assignment=${encodeURIComponent(id)}` : ""}`;

export function AssignmentsPanel({ section, open }: { section: ClassDetail; open: string | null }) {
  const t = useT();
  const staff = !!section.can.set_assignments;
  const [adding, setAdding] = useState(false);
  const list = useLoad(open ? null : `assignments:${section.id}`, () => assignmentsApi.list(section.id));
  if (open) return staff ? <MarkAssignment key={open} id={open} section={section} /> : <Work key={open} id={open} sectionId={section.id} />;
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={t("cls.notYours")} onRetry={list.reload} />;
  if (!list.data) return <Loading label={t("asg.loading")} />;
  const { items } = list.data;
  return (
    <>
      {staff && adding && <section className="campus-panel rec-panel" aria-label="Giao bài tập"><AssignmentForm sectionId={section.id} onClose={() => setAdding(false)} onDone={() => { setAdding(false); list.reload(); }} /></section>}
      <section className="campus-panel rec-panel" aria-label={t("asg.title")}>
        <div className="campus-panel-head"><h2>{t("asg.title")}</h2>{staff && !adding && <button type="button" className="fluent-btn-primary" onClick={() => setAdding(true)}><Plus size={18} aria-hidden="true" />Giao bài tập</button>}</div>
        {items.length === 0 ? <Empty>{t(staff ? "asg.noneStaff" : "asg.none")}</Empty> : <ul className="rec-sessions">{items.map(item => <Line key={item.id} item={item} staff={staff} />)}</ul>}
      </section>
    </>
  );
}

function Line({ item, staff }: { item: AssignmentItem; staff: boolean }) {
  const t = useT();
  const { mark } = useNumbers();
  const c = item.counts;
  const state: { text: string; tone?: string } = staff
    ? item.status !== "OPEN" ? { text: item.status_label } : c!.to_mark > 0 ? { text: `${c!.to_mark} bài chờ chấm`, tone: "warning" } : { text: `${c!.submitted}/${c!.students} đã nộp`, tone: "info" }
    : item.mine!.returned_at ? { text: t("asg.markIs", { mark: mark(item.mine!.score_x10) }), tone: "success" } : item.mine!.attempts > 0 ? { text: t("asg.handedIn"), tone: "info" }
      : item.phase === "OVER" ? { text: t("asg.missed"), tone: "danger" } : { text: t(item.phase === "LATE" ? "asg.late" : "asg.todo"), tone: "warning" };
  return (
    <li><Link className="rec-session" href={assignmentHref(item.section_id, item.id)} data-muted={item.status === "CANCELLED" || undefined}>
      <span><strong>{item.title}</strong><span>{t("asg.due", { when: momentText(item.due_at, t) })}{staff && item.component_key && ` · tính vào điểm quá trình, hệ số ${item.weight}`}</span></span>
      <span className="campus-pill" data-tone={state.tone}>{state.text}</span><ChevronRight size={20} aria-hidden="true" /></Link></li>
  );
}

export function BackToAssignments({ sectionId }: { sectionId: string }) {
  const t = useT();
  return <Link href={assignmentHref(sectionId)} scroll={false} className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />{t("asg.all")}</Link>;
}

/** The task as it was set: how long, how often, what is taken. */
export function Task({ data }: { data: Assignment }) {
  const t = useT();
  return (
    <>
      <p>{t("asg.due", { when: momentText(data.due_at, t) })}. {data.late_until ? t("asg.lateRule", { when: momentText(data.late_until, t), n: data.late_penalty_pct }) : t("asg.noLate")} {t("asg.attempts", { n: data.max_attempts })}</p>
      {data.instructions ? <div className="rec-task">{data.instructions}</div> : <p className="campus-note">{t("asg.noText")}</p>}
      {data.status === "CANCELLED" && <p className="campus-alert" data-tone="warning">{t("asg.cancelled")}{data.note && `: ${data.note}`}</p>}
    </>
  );
}

export function Files({ files }: { files: HandedFile[] }) {
  const [error, setError] = useState("");
  if (!files.length) return null;
  const open = async (file: HandedFile) => { setError(""); try { await saveFile(file.download_url); } catch (caught) { setError(trainingErrorMessage(caught)); } };
  return (
    <>
      <ul className="rec-files">{files.map(file => <li key={file.id}><button type="button" className="campus-text-button" onClick={() => void open(file)}><Paperclip size={16} aria-hidden="true" />{file.filename}</button> <small>{fileSize(file.byte_size)}</small></li>)}</ul>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
    </>
  );
}

export function HandedIn({ attempt }: { attempt: Attempt }) {
  const t = useT();
  return (
    <div className="rec-attempt">
      <p><strong>{t("asg.attempt", { n: attempt.attempt })}</strong> <span>{whenText(attempt.submitted_at, t)}</span> {attempt.late && <span className="campus-pill" data-tone="warning">{t("asg.wasLate")}</span>}</p>
      {attempt.body && <div className="rec-task">{attempt.body}</div>}
      <Files files={attempt.files} />
    </div>
  );
}

function Work({ id, sectionId }: { id: string; sectionId: string }) {
  const t = useT();
  const { mark } = useNumbers();
  const found = useLoad(`assignment:${id}`, () => assignmentsApi.one(id));
  const [said, setSaid] = useState("");
  const top = <BackToAssignments sectionId={sectionId} />;
  if (found.error || found.forbidden) return <>{top}<LoadError missing={found.missing} message={found.error} denied={t("cls.notYours")} onRetry={found.reload} /></>;
  if (!found.data) return <>{top}<Loading label={t("asg.loadingOne")} /></>;
  const data = found.data;
  const back = data.mark;
  return (
    <>
      {top}
      <section className="campus-panel rec-panel" aria-label={data.title}><h2>{data.title}</h2><Task data={data} /></section>
      {back && (
        <section className="campus-panel rec-panel" aria-label={t("asg.result")}>
          <h2>{t("asg.result")}</h2>
          <div className="campus-figures"><div className="campus-figure"><span>{t("grd.mark")}</span><strong>{mark(back.score_x10)}</strong><small>{back.before_penalty_x10 !== back.score_x10 ? t("asg.before", { mark: mark(back.before_penalty_x10), n: data.late_penalty_pct }) : t("asg.returned", { when: whenIn(back.returned_at, t) })}</small></div></div>
          {back.feedback && <><h3>{t("asg.feedback")}</h3><div className="rec-task">{back.feedback}</div></>}
        </section>
      )}
      {said && <p role="status" className="campus-alert" data-tone="success">{said}</p>}
      {data.submissions!.length > 0 && <section className="campus-panel rec-panel" aria-label={t("asg.sent")}><h2>{t("asg.sent")}</h2>{data.submissions!.map(attempt => <HandedIn key={attempt.attempt} attempt={attempt} />)}</section>}
      {data.can.submit ? <HandIn key={data.submissions!.length} data={data} onDone={text => { setSaid(text); found.reload(); }} /> : !back && data.why_not && data.status === "OPEN" && <p className="campus-note">{data.why_not}</p>}
    </>
  );
}

const ENDINGS = ".pdf,.docx,.xlsx,.pptx,.zip,.png,.jpg,.jpeg";

function HandIn({ data, onDone }: { data: Assignment; onDone: (said: string) => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [files, setFiles] = useState(data.waiting_files ?? []);
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useUnsaved(!!text.trim());
  const add = async (picked: FileList | null) => {
    setProblem("");
    for (const file of Array.from(picked ?? [])) {
      if (file.size > data.limits.file_bytes) { setProblem(t("asg.tooLarge", { name: file.name, size: fileSize(data.limits.file_bytes) })); continue; }
      setSending(file.name);
      try { const kept = await assignmentsApi.addFile(data.id, file); setFiles(now => [...now, kept]); } catch (caught) { setProblem(`${file.name}: ${trainingErrorMessage(caught)}`); }
    }
    setSending("");
    if (input.current) input.current.value = "";
  };
  const drop = async (file: HandedFile) => {
    setProblem("");
    try { await assignmentsApi.removeFile(file.id); setFiles(now => now.filter(x => x.id !== file.id)); input.current?.focus(); } catch (caught) { setProblem(trainingErrorMessage(caught)); }
  };
  const send = async () => {
    if (!text.trim() && !files.length) { setProblem(t("asg.empty")); return; }
    if (await write.run(assignmentsApi.submit(data.id, text, files.map(file => file.id)), { title: t("asg.sendAsk"), confirmLabel: t("asg.send") })) { setText(""); onDone(""); return; }
    const now = await assignmentsApi.one(data.id).catch(() => null);
    if (!now) return;
    // Nobody could tell whether it was handed in: the attempts can. Handing it in once more would count as another, without the files of this one.
    const mine = now.submissions!.find(one => one.attempt > data.submissions!.length && one.body === text.replace(/\r\n/g, "\n").trim()
      && one.files.length === files.length && files.every(file => one.files.some(x => x.id === file.id)));
    if (mine) { const said = t("asg.arrived", { n: mine.attempt }); setText(""); tellDone(said); onDone(said); return; }
    // A file can be gone meanwhile (dropped or handed in from another window, or kept for a day only): it leaves the list, and it is said. The words stay.
    const missing = files.filter(file => !now.waiting_files!.some(one => one.id === file.id));
    if (missing.length) { setFiles(left => left.filter(file => !missing.includes(file))); setProblem(t("asg.filesGone", { names: missing.map(file => file.filename).join(", ") })); }
  };
  const again = data.submissions!.length > 0, title = t(again ? "asg.sendAgain" : "asg.handIn");
  const form = (
    <>
      <CheckedForm label={title} title={again ? undefined : title} submit={t("asg.send")} busy={write.busy || !!sending} onEdit={write.clear} onSubmit={() => void send()}>
        {data.accepts_text && <Field wide label={t("asg.text")}><textarea rows={8} maxLength={data.limits.text} value={text} onChange={event => { setText(event.target.value); setProblem(""); }} /></Field>}
        {data.accepts_files && (
          <div className="campus-field" data-wide>
            <span className="campus-field-name" aria-hidden="true">{t("asg.files")}</span>
            {files.length > 0 && <ul className="rec-files">{files.map(file => <li key={file.id}><Paperclip size={16} aria-hidden="true" /><span>{file.filename}</span> <small>{fileSize(file.byte_size)}</small>
              <button type="button" className="campus-icon-btn" onClick={() => void drop(file)} aria-label={t("asg.dropFile", { name: file.filename })}><X size={18} aria-hidden="true" /></button></li>)}</ul>}
            <div className="campus-upload">
              <input ref={input} id={`files-${data.id}`} type="file" multiple accept={ENDINGS} className="sr-only" aria-label={t("asg.files")} aria-describedby={`files-${data.id}-hint`} disabled={!!sending || files.length >= data.limits.files} onChange={event => void add(event.target.files)} />
              <label htmlFor={`files-${data.id}`}><FileUp size={18} aria-hidden="true" />{t("asg.addFile")}</label>
              <small id={`files-${data.id}-hint`}>{t("asg.fileRule", { n: data.limits.files, size: fileSize(data.limits.file_bytes) })}</small>
            </div>
            <p role="status">{sending && t("asg.scanning", { name: sending })}</p>
          </div>
        )}
      </CheckedForm>
      {problem && <p role="alert" className="campus-field-error">{problem}</p>}
      <RecordOutcome write={write} />
    </>
  );
  // Handed in already: what was sent comes first, and sending once more is there for who wants it.
  return (
    <section className="campus-panel rec-panel" aria-label={title}>
      {again ? <div className="campus-folds"><details open={!!data.waiting_files?.length}>
        <summary><span><strong>{title}</strong><small>{t("asg.used", { n: data.submissions!.length, max: data.max_attempts })}</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
        <div>{form}</div>
      </details></div> : form}
    </section>
  );
}
