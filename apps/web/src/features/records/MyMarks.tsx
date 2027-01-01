"use client";

import React from "react";
import { Award, SpellCheck2 } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import Link from "@/components/shared/PageLink";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { gradesApi, type Standing } from "@/lib/records-api";
import { fullDate } from "@/lib/vn-date";
import { CaseStatus } from "@/features/tickets/CaseStatus";
import { Empty, Loading, LoadError, useLoad, useNumbers } from "./shared";

const STANDING: Record<Exclude<Standing, "NORMAL">, MessageKey> = {
  ABSENT_EXAM: "grd.absentExam", DEFERRED: "grd.deferred", MISSING: "grd.missing", ABSENCE_F: "grd.absenceF", RECOGNISED: "grd.recognised",
};
export const standingText = (standing: Standing, t: (key: MessageKey) => string) => standing === "NORMAL" ? "" : t(STANDING[standing]);

/** A student's own marks in one class: nothing before the lecturer shows them, the marks before the exam then, everything once published. */
export function MyMarks({ sectionId, courseName }: { sectionId: string; courseName: string }) {
  const t = useT();
  const { mark } = useNumbers();
  const own = useLoad(`my-marks:${sectionId}`, () => gradesApi.own(sectionId));
  if (own.error || own.forbidden) return <LoadError message={own.error} denied={t("cls.notYours")} onRetry={own.reload} />;
  if (!own.data) return <Loading label={t("grd.loadingMine")} />;
  const { scheme, marks, result, appeal, appeal_case: sent, status, versions } = own.data;
  return (
    <section className="campus-panel rec-panel" aria-label={t("cls.tabGrades")}>
      <h2>{t(status === "PUBLISHED" ? "grd.result" : status === "SHARED" ? "grd.sharedTitle" : "grd.waitTitle")}</h2>
      {result && (
        <div className="campus-figures">
          <div className="campus-figure"><span>{t("grd.score")}</span><AreaIcon icon={Award} area="grades" size={18} /><strong>{mark(result.score_x10)}</strong><small>{t("grd.published", { day: fullDate(result.published_at) })}</small></div>
          <div className="campus-figure"><span>{t("grd.letter")}</span><AreaIcon icon={SpellCheck2} area="classes" size={18} /><strong>{result.letter}</strong>{result.standing !== "NORMAL" && <small>{standingText(result.standing, t)}</small>}</div>
        </div>
      )}
      {status === "WAITING" && <p className="campus-note">{t("grd.waitNote")}</p>}
      {status === "SHARED" && <p className="campus-note">{t("grd.sharedNote")}</p>}
      {!scheme ? <Empty>{t("grd.noScheme")}</Empty> : (
        <table className="campus-table">
          <thead><tr><th scope="col">{t("grd.part")}</th><th scope="col" data-num>{t("grd.weight")}</th><th scope="col" data-num>{t("grd.mark")}</th></tr></thead>
          <tbody>{scheme.components.map(c => <tr key={c.key}><th scope="row">{c.label}</th><td data-num>{c.weight_pct}%</td><td data-num>{mark(marks[c.key])}</td></tr>)}</tbody>
        </table>
      )}
      {versions.length > 0 && <p className="campus-note">{t("grd.corrected", { day: fullDate(versions[versions.length - 1].published_at) })}</p>}
      {sent && <p className="rec-appeal"><Link className="fluent-btn-secondary" href={`/tickets?id=${encodeURIComponent(sent.id)}`}>{t("grd.appealSee")}</Link><span>{t(sent.open ? "grd.appealSent" : "grd.appealDone", { code: sent.code })} <CaseStatus status={sent.status} plain /></span></p>}
      {appeal && !sent?.open && (appeal.open
        ? <p className="rec-appeal"><Link className="fluent-btn-secondary" href={`/services?kind=GRADE_APPEAL&course=${encodeURIComponent(courseName)}`}>{t("grd.appeal")}</Link><span>{t("grd.appealUntil", { day: fullDate(appeal.until!), course: courseName })}</span></p>
        : <p className="campus-note">{t(appeal.code === "CLOSED" ? "grd.appealClosed" : appeal.code === "NOT_REMARKED" ? "grd.appealOral" : "grd.appealNoExam", { day: appeal.until ? fullDate(appeal.until) : "" })}</p>)}
    </section>
  );
}
