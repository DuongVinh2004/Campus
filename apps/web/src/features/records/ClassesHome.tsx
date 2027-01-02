"use client";

// /classes: the classes of the person who asks. A lecturer sees the ones they teach, a student the ones they study in, a head of
// department also those of the department, the training office all of them. `?id=` opens one class (ClassDetail.tsx).
import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { CourseMark } from "@/components/brand/CourseMark";
import { SearchField } from "@/components/shared/fields";
import { ResultCount } from "@/components/shared/ResultCount";
import { useFeature } from "@/lib/features";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { classesApi, type ClassItem, type Relation } from "@/lib/records-api";
import { roleGate, shellAllows, useShellActor } from "@/lib/shell-actor";
import { AppealsPanel } from "./Appeals";
import { ClassDetail } from "./ClassDetail";
import { LeaveInbox } from "./LeavePanel";
import { SheetPill } from "./SheetPill";
import { Code } from "@/components/shared/Code";
import { Empty, Forbidden, Loading, LoadError, matches, RecordsNote, sessionText, TermSelect, useLoad } from "./shared";

/** UAM classes.view. */
const CLASS_ROLES = ["STUDENT", "LECTURER", "DEPARTMENT_HEAD", "TRAINING_OFFICER"];
const RELATION: Record<Relation, MessageKey> = { TEACHES: "cls.teaches", STUDIES: "cls.studies", HEADS: "cls.heads", OFFICE: "cls.office" };
const SEARCH_FROM = 8, SHOWN = 60;

export function ClassesHome() {
  const params = useSearchParams();
  const gate = roleGate(useShellActor(), CLASS_ROLES);
  if (gate === "deny") return <Forbidden who="sinh viên, giảng viên và Phòng Đào tạo" />;
  if (gate === "wait") return <Loading />;
  const id = params.get("id");
  return id ? <ClassDetail key={id} id={id} tab={params.get("tab")} session={params.get("session")} assignment={params.get("assignment")} /> : <ClassIndex />;
}

function ClassIndex() {
  const t = useT();
  const [termId, setTermId] = useState("");
  const [relation, setRelation] = useState<Relation | "">("");
  const [words, setWords] = useState("");
  const teaches = shellAllows(useShellActor(), ["LECTURER"]);
  const attendance = useFeature("classes.attendance");
  const list = useLoad(`classes:${termId}`, () => classesApi.mine(termId || undefined));
  const moved = useRef(false); // the term was just changed: its select is drawn anew when the list is there, and takes focus again
  useEffect(() => { if (list.data) moved.current = false; }, [list.data]);
  if (list.forbidden) return <Forbidden who="sinh viên, giảng viên và Phòng Đào tạo" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const data = list.data;
  const items = data?.items ?? [];
  const relations = [...new Set(items.map(item => item.relation))];
  const chosen = relation && relations.includes(relation) ? relation : relations.length > 1 && relations.includes("TEACHES") ? "TEACHES" : "";
  const shown = items.filter(item => (!chosen || item.relations.includes(chosen)) && matches(words, item.course_name, item.section_code, item.lecturer_name));
  return (
    <div className="tr-office rec">
      {teaches && attendance && <LeaveInbox />}
      {teaches && <AppealsPanel mine />}
      {data && (data.terms.length > 1 || items.length >= SEARCH_FROM) && (
        <div className="tr-filters">
          <TermSelect terms={data.terms} value={data.term_id ?? ""} onChange={id => { moved.current = true; setTermId(id); }} autoFocus={moved.current} />
          {items.length >= SEARCH_FROM && <SearchField label={t("cls.find")} value={words} placeholder={t("cls.findHint")} onChange={setWords} />}
        </div>
      )}
      {relations.length > 1 && (
        <div className="campus-quick" role="group" aria-label={t("cls.which")}>
          {relations.map(key => <button key={key} type="button" aria-pressed={chosen === key} onClick={() => setRelation(key)}>{t(RELATION[key])} <small>{items.filter(item => item.relations.includes(key)).length}</small></button>)}
        </div>
      )}
      <ResultCount count={data && (words || chosen) ? shown.length : null} />
      {!data ? <Loading label={t("cls.loading")} /> : items.length === 0 ? <Empty title={t(teaches ? "cls.noneTeach" : "cls.none")} action={<Link href={teaches ? "/schedule" : "/programme"} className="fluent-btn-secondary">{t(teaches ? "cls.toSchedule" : "cls.toProgramme")}</Link>}>{t(teaches ? "cls.noneTeachHelp" : "cls.noneHelp")}</Empty> : shown.length === 0 ? <Empty>{t("asx.noMatch")}</Empty> : (
        <>
          <ul className="rec-classes" aria-busy={list.loading || undefined}>{shown.slice(0, SHOWN).map(item => <li key={item.id}><ClassCard item={item} /></li>)}</ul>
          {shown.length > SHOWN && <p className="campus-note">{t("cls.more", { n: shown.length - SHOWN })}</p>}
        </>
      )}
      <RecordsNote />
    </div>
  );
}

function ClassCard({ item }: { item: ClassItem }) {
  const t = useT();
  const studying = item.relation === "STUDIES";
  const next = item.next_session;
  return (
    <Link href={`/classes?id=${item.id}`} className="rec-class">
      <CourseMark name={item.course_name} />
      <span className="rec-class-what">
        <strong>{item.course_name}</strong>
        <span><Code>{item.section_code}</Code> · {t("cls.credits", { n: item.credits })}</span>
        <span>{studying || item.relation === "HEADS" || item.relation === "OFFICE" ? item.lecturer_name ?? t("cls.noLecturer") : t("cls.students", { n: item.student_count })}</span>
      </span>
      <span className="rec-class-when">
        <small>{next ? t("cls.next") : t("cls.sessions", { held: item.sessions_held, total: item.sessions_total })}</small>
        {next && <span>{sessionText(next, t)}{next.room && `, ${next.room}`}</span>}
      </span>
      <span className="rec-class-marks">
        {!!item.not_taken && item.relation === "TEACHES" && <span className="campus-pill" data-tone="warning">{t("cls.notTaken", { n: item.not_taken })}</span>}
        {item.grade_status && (item.grade_status !== "DRAFT" || !next) && <SheetPill status={item.grade_status} />}
      </span>
      <ChevronRight size={20} aria-hidden="true" />
    </Link>
  );
}
