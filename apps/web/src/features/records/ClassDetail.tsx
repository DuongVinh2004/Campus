"use client";

// One class: who is in it, its days, attendance, leave requests and marks. The open part is in the address (`?id=…&tab=…`), so a
// notification can lead straight to it. What a person may do here comes from the API (`can`).
import React, { useState } from "react";
import dynamic from "next/dynamic";
import Link from "@/components/shared/PageLink";
import { ArrowLeft, BookOpen } from "lucide-react";
import { SearchField } from "@/components/shared/fields";
import { useNavEnabled } from "@/lib/features";
import { NAV_FEATURE } from "@/lib/feature-registry.generated";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { PersonMark } from "@/components/brand/PersonMark";
import { CourseMark } from "@/components/brand/CourseMark";
import { classesApi, type ClassDetail as Detail, type ClassStudent } from "@/lib/records-api";
import { termName } from "@/lib/training-api";
import { slotText } from "@/lib/vn-date";
import { AssignmentsPanel } from "./AssignmentsPanel";
import { AttendancePanel } from "./AttendancePanel";
import { Code } from "@/components/shared/Code";
import { LeavePanel } from "./LeavePanel";

import { MyAttendance } from "./MyAttendance";
import { MyMarks } from "./MyMarks";
import { AbsencePill, Empty, Loading, LoadError, matches, RecordsNote, SaveFileButton, sessionDay, sessionTime, useLoad, useOpenPart } from "./shared";

// Only who marks the class opens this.
const MarkSheet = dynamic(() => import("./MarkSheet").then(module => module.MarkSheet), { loading: () => <Loading /> });

export const CLASS_TABS = ["students", "schedule", "attendance", "leave", "assignments", "grades"] as const;
export type ClassTab = (typeof CLASS_TABS)[number];
const LABEL: Record<ClassTab, MessageKey> = { students: "cls.tabStudents", schedule: "cls.tabSchedule", attendance: "cls.tabAttendance", leave: "cls.tabLeave", assignments: "cls.tabAssignments", grades: "cls.tabGrades" };
export const classHref = (id: string, tab: ClassTab, more = "") => `/classes?id=${encodeURIComponent(id)}&tab=${tab}${more}`;

export function ClassDetail({ id, tab: asked, session, assignment }: { id: string; tab: string | null; session: string | null; assignment?: string | null }) {
  const t = useT();
  const found = useLoad(`class:${id}`, () => classesApi.one(id));
  const data = found.data;
  const tabs = data ? CLASS_TABS.filter(key => key === "students" || key === "schedule" || (key === "attendance" && data.can.attendance)
    || (key === "leave" && (data.can.ask_leave || data.can.decide_leave)) || (key === "assignments" && data.can.assignments) || (key === "grades" && data.can.grades)) : [];
  const tab = tabs.find(key => key === asked) ?? "students";
  const bar = useOpenPart(tab, data);

  const back = <Link href="/classes" className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />{t("cls.all")}</Link>;
  if (found.forbidden || found.error) return <div className="tr-office rec">{back}<LoadError missing={found.missing} message={found.error} denied={t("cls.notYours")} onRetry={found.reload} /></div>;
  if (!data) return <div className="tr-office rec">{back}<Loading label={t("cls.loadingOne")} /></div>;
  const student = data.relation === "STUDIES";
  // Recording is done standing in front of the class: the names come first, without the card and the parts of the class above them.
  if (tab === "attendance" && !student && session) return <div className="tr-office rec"><AttendancePanel section={data} session={session} onChanged={found.reload} /><RecordsNote /></div>;
  return (
    <div className="tr-office rec">
      {back}
      <ClassHead data={data} />
      <nav ref={bar} aria-label={t("cls.parts")} className="campus-segments tr-tabs">
        {tabs.map(key => <Link key={key} href={classHref(id, key)} scroll={false} aria-current={key === tab ? "page" : undefined}>{t(LABEL[key])}</Link>)}
      </nav>
      {tab === "students" && <Students data={data} />}
      {tab === "schedule" && <Days data={data} />}
      {tab === "attendance" && (student ? <MyAttendance section={data} /> : <AttendancePanel section={data} session={null} onChanged={found.reload} />)}
      {tab === "leave" && <LeavePanel section={data} />}
      {tab === "assignments" && <AssignmentsPanel section={data} open={assignment ?? null} />}
      {tab === "grades" && (student ? <MyMarks sectionId={id} courseName={data.course_name} /> : <MarkSheet sectionId={id} onChanged={found.reload} />)}
      <RecordsNote />
    </div>
  );
}

function ClassHead({ data }: { data: Detail }) {
  const t = useT();
  // The lectures open for the people of the class only; a head of department or the office would meet a refusal there.
  const learning = useNavEnabled(NAV_FEATURE)("learning") && data.relations.some(r => r === "TEACHES" || r === "STUDIES") && data.learning_offering_id;
  return (
    <section className="campus-panel rec-head" aria-label={data.course_name}>
      <CourseMark name={data.course_name} large />
      <div>
        <h2>{data.course_name}</h2>
        <p><Code>{data.section_code}</Code> · {t("cls.credits", { n: data.credits })} · {termName({ name: data.term_name, year_code: data.year_code })}</p>
        <p>{t("cls.lecturer")}: <strong>{data.lecturer_name ?? t("cls.noLecturer")}</strong>{data.target_classes.length > 0 && <> · {t("cls.for", { classes: data.target_classes.join(", ") })}</>}</p>
      </div>
      <div className="rec-head-side">
        <span>{t("cls.students", { n: data.student_count })}</span>
        <span>{t("cls.sessions", { held: data.sessions_held, total: data.sessions_total })}</span>
        {learning && <Link href={`/learning?offering_id=${data.learning_offering_id}`} className="campus-text-button"><BookOpen size={18} aria-hidden="true" />{t("cls.lectures")}</Link>}
      </div>
    </section>
  );
}

const SEARCH_FROM = 12;

function Students({ data }: { data: Detail }) {
  const t = useT();
  const [words, setWords] = useState("");
  const list = useLoad(`class-students:${data.id}`, () => classesApi.students(data.id));
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={t("cls.notYours")} onRetry={list.reload} />;
  if (!list.data) return <Loading label={t("cls.loadingStudents")} />;
  const rows = list.data.filter(row => matches(words, row.student_code, row.display_name, row.class_code));
  const staff = data.relation !== "STUDIES";
  const absence = staff && list.data.some(row => row.absence);
  return (
    <section className="campus-panel rec-panel" aria-label={t("cls.tabStudents")}>
      <div className="campus-panel-head"><h2>{t("cls.students", { n: list.data.length })}</h2>
        {data.can.export && list.data.length > 0 && <SaveFileButton path={classesApi.exportPath(data.id)} plain>{t("cls.export")}</SaveFileButton>}</div>
      {!staff && <p className="campus-note">{t("cls.matesNote")}</p>}
      {list.data.length >= SEARCH_FROM && <SearchField label={t("cls.findStudent")} value={words} placeholder={t("cls.findStudentHint")} onChange={setWords} />}
      {list.data.length === 0 ? <Empty>{t("cls.noStudents")}</Empty> : rows.length === 0 ? <Empty>{t("asx.noMatch")}</Empty> : (
        <table className="campus-table campus-rows rec-students">
          <thead><tr><th scope="col">{t("cls.no")}</th><th scope="col">{t("cls.code")}</th><th scope="col">{t("cls.name")}</th><th scope="col">{t("cls.homeClass")}</th>
            {absence && <th scope="col">{t("cls.away")}</th>}</tr></thead>
          <tbody>{rows.map(row => <StudentRow key={row.student_code} row={row} absence={absence} />)}</tbody>
        </table>
      )}
    </section>
  );
}

function StudentRow({ row, absence }: { row: ClassStudent; absence: boolean }) {
  const t = useT();
  const a = row.absence;
  const parts = a ? [a.unexcused && t("att.nUnexcused", { n: a.unexcused }), a.excused && t("att.nExcused", { n: a.excused }), a.late && t("att.nLate", { n: a.late })].filter(Boolean) : [];
  return (
    <tr>
      <td className="rec-no">{row.no}</td>
      <td className="rec-code">{row.student_code}</td>
      <th scope="row"><span className="person"><PersonMark name={row.display_name ?? ""} /><span>{row.display_name ?? t("cls.noName")}{row.joined_at && <small>{t("cls.joined", { day: sessionDay({ starts_at: row.joined_at }, t) })}</small>}</span></span></th>
      <td data-label={t("cls.homeClass")} data-empty={!row.class_code || undefined}><Code>{row.class_code}</Code></td>
      {absence && <td data-label={t("cls.away")}>{parts.length ? <span>{parts.join(", ")}</span> : <span>{t("att.never")}</span>} <AbsencePill absence={a} /></td>}
    </tr>
  );
}

function Days({ data }: { data: Detail }) {
  const t = useT();
  const days = useLoad(`class-days:${data.id}`, () => classesApi.sessions(data.id));
  if (days.error || days.forbidden) return <LoadError message={days.error} denied={t("cls.notYours")} onRetry={days.reload} />;
  if (!days.data) return <Loading label={t("cls.loadingDays")} />;
  const items = days.data.items;
  const next = items.findIndex(item => !item.cancelled && Date.parse(item.ends_at) > Date.now());
  return (
    <>
      {data.exams.length > 0 && (
        <section className="campus-panel rec-panel" aria-label={t("cls.exams")}>
          <h2>{t("cls.exams")}</h2>
          <ul className="campus-lines">{data.exams.map(exam => (
            <li key={exam.id}><strong>{t(exam.kind === "FINAL" ? "cls.examFinal" : "cls.examMid")}</strong><span>{slotText(exam.starts_at, exam.ends_at, t)}{exam.rooms.length > 0 && `, ${exam.rooms.join(", ")}`}{exam.note && `. ${exam.note}`}</span></li>
          ))}</ul>
        </section>
      )}
      <section className="campus-panel rec-panel" aria-label={t("cls.tabSchedule")}>
        <h2>{t("cls.sessionCount", { n: items.filter(item => !item.cancelled).length })}</h2>
        {items.length === 0 ? <Empty>{t("cls.noDays")}</Empty> : (
          <ol className="campus-lines rec-days">{items.map((item, index) => (
            <li key={item.key} data-past={next < 0 || index < next || undefined} data-off={item.cancelled || undefined}>
              <strong>{sessionDay(item, t)}, {sessionTime(item)}</strong>
              <span>{t("cls.week", { n: item.week })}{item.room && ` · ${item.room}`}{item.kind !== "LT" && ` · ${t(item.kind === "TH" ? "cls.kindPractice" : "cls.kindLab")}`}</span>
              {item.cancelled ? <span className="campus-pill" data-tone="danger">{t("att.cancelled")}</span> : index === next ? <span className="campus-pill" data-tone="info">{t("cls.nextOne")}</span> : null}
            </li>
          ))}</ol>
        )}
      </section>
    </>
  );
}
