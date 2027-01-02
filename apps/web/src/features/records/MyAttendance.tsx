"use client";

import React from "react";
import Link from "next/link";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { classesApi, type ClassDetail } from "@/lib/records-api";
import { AbsencePill, Empty, Loading, LoadError, sessionText, STATE_KEY, STATE_TONE, useLoad, useNumbers } from "./shared";

/** A student's own attendance in one class: how much of the allowed absence is used, and every session that has been. */
export function MyAttendance({ section }: { section: ClassDetail }) {
  const t = useT();
  const { share } = useNumbers();
  const own = useLoad(`my-attendance:${section.id}`, () => classesApi.own(section.id));
  if (own.error || own.forbidden) return <LoadError message={own.error} denied={t("cls.notYours")} onRetry={own.reload} />;
  if (!own.data) return <Loading label={t("att.loading")} />;
  const { summary, limit_pct, basis, by_timetable } = own.data;
  const past = own.data.items.filter(item => item.state !== "UPCOMING").reverse();
  const used = Math.min(100, summary.percent_x10 / limit_pct * 10);
  return (
    <>
      <section className="campus-panel rec-panel rec-absence" data-level={summary.level} aria-label={t("att.mine")}>
        <div className="reg-credits-head"><p><strong>{share(summary.percent_x10)}%</strong> {t("att.ofCourse")}</p><AbsencePill absence={summary.level ? summary : null} /></div>
        <div role="meter" aria-label={t("att.meter")} aria-valuemin={0} aria-valuemax={limit_pct} aria-valuenow={Math.min(limit_pct, summary.percent_x10 / 10)} aria-valuetext={t("att.meterText", { pct: share(summary.percent_x10), max: limit_pct })} className="reg-meter"><span style={{ width: `${used}%` }} /></div>
        <p className="campus-note">{summary.level === 3 ? t("att.overNote", { max: limit_pct }) : summary.left_sessions !== null ? t("att.left", { n: summary.left_sessions, max: limit_pct }) : t("att.rule", { max: limit_pct })} {t(by_timetable ? "att.byTimetable" : "att.byHours")} ({basis})</p>
        <p className="rec-tally">{([["att.present", summary.present], ["att.late", summary.late], ["att.excused", summary.excused], ["att.unexcused", summary.unexcused]] as const).map(([key, n]) => <span key={key}><strong>{n}</strong> {t(key)}</span>)}</p>
      </section>
      <section className="campus-panel rec-panel" aria-label={t("att.sessions")}>
        <div className="campus-panel-head"><h2>{t("att.sessions")}</h2>{section.can.ask_leave && !section.leave_closed && <Link className="campus-text-button" href={`/classes?id=${encodeURIComponent(section.id)}&tab=leave`} scroll={false}>{t("lv.ask")}</Link>}</div>
        {past.length === 0 ? <Empty>{t("att.noneYet")}</Empty> : (
          <ol className="campus-lines">{past.map(item => (
            <li key={item.key}><strong>{sessionText(item, t)}</strong><span>{t("cls.week", { n: item.week })}{item.leave === "PENDING" && ` · ${t("lv.pendingHere")}`}</span>
              <span className="campus-pill" data-tone={STATE_TONE[item.state]}>{t(STATE_KEY[item.state])}</span></li>
          ))}</ol>
        )}
        <p className="campus-note">{t("att.wrong")}</p>
      </section>
    </>
  );
}
