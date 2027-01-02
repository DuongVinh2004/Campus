"use client";

// /programme: where a student stands in the programme. The same view is part of the study record an advisor opens.
// Nothing here is a decision: the conditions of QĐ 1486 Điều 11.1 are shown with the student's own figures.
import React from "react";
import Link from "@/components/shared/PageLink";
import { Award, BookCheck, ChevronDown, Route } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { progressApi, type Condition, type ConditionCode, type CourseState, type Programme, type StudyWarning } from "@/lib/study-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { termName } from "@/lib/training-api";
import { useFeature } from "@/lib/features";
import { Empty, Facts, Forbidden, Loading, LoadError, RecordsNote, useLoad, useNumbers } from "./shared";

export function ProgrammeHome() {
  const t = useT();
  const gate = roleGate(useShellActor(), ["STUDENT"]);
  const mine = useLoad(gate === "call" ? "programme" : null, progressApi.mine);
  if (gate === "deny" || mine.forbidden) return <Forbidden who="sinh viên" />;
  if (mine.error) return <LoadError message={mine.error} onRetry={mine.reload} />;
  if (!mine.data) return <Loading label={t("prg.loading")} />;
  return <div className="tr-office rec"><ProgrammeView data={mine.data} own /><RecordsNote /></div>;
}

const STATE: Record<CourseState, { label: MessageKey; tone?: string }> = {
  DONE: { label: "prg.done", tone: "success" }, FAILED: { label: "prg.failed", tone: "danger" }, WAITING: { label: "prg.waiting", tone: "warning" },
  STUDYING: { label: "prg.studying", tone: "info" }, REGISTERED: { label: "prg.registered", tone: "info" }, TODO: { label: "prg.todo" },
};

export function ProgrammeView({ data, own }: { data: Programme; own?: boolean }) {
  const t = useT();
  const { average } = useNumbers();
  const plan = data.programme;
  return (
    <>
      <section className="campus-panel rec-panel" aria-label={t("prg.progress")}>
        <h2>{plan ? plan.name : t("prg.noPlan")}</h2>
        <div className="campus-figures">
          <div className="campus-figure"><span>{t("prg.earned")}</span><AreaIcon icon={BookCheck} area="classes" size={18} /><strong>{data.earned_credits}{data.total_credits ? `/${data.total_credits}` : ""}</strong><small>{data.percent !== null ? t("prg.percent", { n: data.percent }) : t("prg.credits")}</small></div>
          <div className="campus-figure"><span>{t("trs.average")}</span><AreaIcon icon={Award} area="grades" size={18} /><strong>{average(data.average_x100)}</strong><small>{data.year_level ? t("prg.year", { n: data.year_level }) : t("prg.fourPoint")}</small></div>
          {data.required_left !== null && <div className="campus-figure"><span>{t("prg.left")}</span><AreaIcon icon={Route} area="schedule" size={18} /><strong>{data.required_left}</strong><small>{t("prg.credits")}</small></div>}
        </div>
        {data.percent !== null && <div role="meter" aria-label={t("prg.progress")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={data.percent} aria-valuetext={t("prg.percent", { n: data.percent })} className="reg-meter"><span style={{ width: `${data.percent}%` }} /></div>}
        {data.since && <p>{t("prg.since", { term: termName({ name: data.since.term_name, year_code: data.since.year_code }) })}</p>}
        {plan?.simulated && !own && <p className="campus-note">{t("prg.simulated")}</p>}
        {!plan && <p className="campus-note">{t("prg.noPlanNote")}</p>}
        {(data.failed > 0 || data.behind > 0) && <p>{[data.failed > 0 && t("prg.nFailed", { n: data.failed }), data.behind > 0 && t("prg.nBehind", { n: data.behind })].filter(Boolean).join(" ")}</p>}
      </section>
      {data.warning && <WarningPanel warning={data.warning} own={own} />}
      {own && "advisor" in data && <AdvisorPanel advisor={data.advisor ?? null} />}
      {data.semesters.length > 0 && (
        <section className="campus-panel rec-panel" aria-label={t("prg.courses")}>
          <h2>{t("prg.courses")}</h2>
          <div className="campus-folds">{data.semesters.map(semester => {
            const done = semester.items.filter(item => item.state === "DONE").length;
            return (
              <details key={semester.semester_no} open={semester.semester_no === (data.semester_now ?? 1)}>
                <summary><span><strong>{t("prg.semester", { n: semester.semester_no })}</strong><small>{t("prg.doneOf", { done, all: semester.items.length })}</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
                <div><table className="campus-table campus-rows">
                  <thead><tr><th scope="col">{t("trs.course")}</th><th scope="col" data-num>{t("trs.creditCol")}</th><th scope="col">{t("grd.letter")}</th><th scope="col">{t("prg.state")}</th></tr></thead>
                  <tbody>{semester.items.map(item => (
                    <tr key={item.course_code}>
                      <th scope="row">{item.course_name}<small>{[item.course_code, !item.required && t("prg.elective"), !item.counts && t("prg.notCounted")].filter(Boolean).join(" · ")}</small></th>
                      <td data-label={t("trs.creditCol")} data-num>{item.credits}</td>
                      <td data-label={t("grd.letter")} data-empty={!item.letter || undefined}>{item.letter}</td>
                      <td data-label={t("prg.state")}><span className="campus-pill" data-tone={STATE[item.state].tone}>{t(STATE[item.state].label)}</span>{item.behind && <small className="campus-warn">{t("prg.behind")}</small>}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              </details>
            );
          })}</div>
          {data.outside.length > 0 && <p className="campus-note">{t("prg.outside", { list: data.outside.map(item => item.course_name).join(", ") })}</p>}
        </section>
      )}
      {!plan && data.semesters.length === 0 && own && <Empty>{t("prg.askOffice")}</Empty>}
    </>
  );
}

const NAME: Record<ConditionCode, MessageKey> = { FAILED_RATIO: "prg.cRatio", DEBT: "prg.cDebt", TERM_AVERAGE: "prg.cTerm", TOTAL_AVERAGE: "prg.cTotal" };

/** A figure of the rule as people read it: "11 tín chỉ", "55%", "0,75". */
export function useConditionText() {
  const t = useT();
  const { average } = useNumbers();
  return (condition: Condition) => {
    const say = (value: number | null) => value === null ? "–" : condition.code === "DEBT" ? t("prg.nCredits", { n: value }) : condition.code === "FAILED_RATIO" ? `${Math.round(value * 10) / 10}%`.replace(".", ",") : average(Math.round(value * 100));
    return { name: t(NAME[condition.code]), value: say(condition.value), limit: t(condition.op.startsWith(">") ? "prg.limitOver" : "prg.limitUnder", { limit: say(condition.limit) }) };
  };
}

const WHY = { NO_RULE: "prg.whyRule", OTHER_COHORT: "prg.whyOther", NO_COHORT: "prg.whyCohort", HISTORY: "prg.whyHistory", NO_PROGRAMME: "prg.whyProgramme", FIGURES: "prg.whyFigures" } as const satisfies Record<string, MessageKey>;

export function WarningPanel({ warning, own }: { warning: StudyWarning; own?: boolean }) {
  const t = useT();
  const text = useConditionText();
  const term = termName({ name: warning.term_name, year_code: warning.year_code });
  const tone = warning.status === "TOUCHED" ? "danger" : warning.status === "CLEAR" ? "success" : "info";
  return (
    <section className="campus-panel rec-panel" aria-label={t("prg.warning")}>
      <div className="campus-panel-head"><h2>{t("prg.warning")}</h2><span>{term}</span></div>
      <p><span className="campus-pill" data-tone={tone}>{t(warning.status === "TOUCHED" ? "prg.touched" : warning.status === "CLEAR" ? "prg.clear" : warning.status === "OPEN" ? "prg.open" : "prg.unknown")}</span></p>
      {warning.status === "UNKNOWN" && <p>{t(WHY[warning.why ?? "FIGURES"])}</p>}
      {warning.status === "OPEN" && <p>{t("prg.openNote", { n: warning.waiting })}</p>}
      {warning.status === "TOUCHED" && warning.waiting > 0 && <p>{t("prg.surely", { n: warning.waiting })}</p>}
      {warning.conditions.length > 0 && (
        <table className="campus-table campus-rows">
          <thead><tr><th scope="col">{t("prg.condition")}</th><th scope="col">{t(own ? "prg.yours" : "prg.theirs")}</th><th scope="col">{t("prg.when")}</th><th scope="col">{t("prg.state")}</th></tr></thead>
          <tbody>{warning.conditions.map(condition => {
            const said = text(condition);
            return (
              <tr key={condition.code}><th scope="row">{said.name}</th><td data-label={t(own ? "prg.yours" : "prg.theirs")}>{said.value}</td><td data-label={t("prg.when")}>{said.limit}</td>
                <td data-label={t("prg.state")}><span className="campus-pill" data-tone={condition.touched ? "danger" : condition.touched === null ? undefined : "success"}>{t(condition.touched ? "prg.yes" : condition.touched === null ? "prg.notYet" : "prg.no")}</span></td></tr>
            );
          })}</tbody>
        </table>
      )}
      <p className="campus-note">{t("prg.basis", { basis: warning.basis })}{own && warning.status === "TOUCHED" && <> <Link href="/chat">{t("prg.ask")}</Link></>}</p>
    </section>
  );
}

function AdvisorPanel({ advisor }: { advisor: Programme["advisor"] }) {
  const t = useT();
  if (!useFeature("advising.workspace")) return null;
  return (
    <section className="campus-panel rec-panel" aria-label={t("prg.advisor")}>
      <h2>{t("prg.advisor")}</h2>
      {advisor ? <Facts items={[{ label: t("cls.name"), value: advisor.display_name ?? t("cls.noName") }, { label: t("prg.contact"), value: advisor.contact || t("prg.noContact") }]} /> : <p>{t("prg.noAdvisor")}</p>}
      <p className="campus-note">{t("prg.advisorSees")}</p>
    </section>
  );
}
