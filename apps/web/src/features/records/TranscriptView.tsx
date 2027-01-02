"use client";

import React from "react";
import { Award, BookCheck } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import Link from "@/components/shared/PageLink";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { say } from "@/lib/api/page-language";
import { accountApi } from "@/lib/account-api";
import { useFeature } from "@/lib/features";
import { gradesApi, type Transcript, type TranscriptRow } from "@/lib/records-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { termName } from "@/lib/training-api";
import { fullDate } from "@/lib/vn-date";
import { standingText } from "./MyMarks";
import { Empty, Forbidden, Loading, LoadError, RecordsNote, useLoad, useNumbers } from "./shared";

/** /grades: the student's own results, newest term first. */
export function TranscriptHome() {
  const t = useT();
  const actor = useShellActor();
  const gate = roleGate(actor, ["STUDENT"]);
  const mine = useLoad(gate === "call" ? "transcript" : null, gradesApi.transcript);
  // Code and class for the printed page come from the personal page; while that is switched off the name stands alone.
  const profileOn = useFeature("account.profile");
  const me = useLoad(gate === "call" && profileOn ? "account" : null, accountApi.profile).data;
  const who = { name: me?.display_name ?? actor?.displayName, code: me?.code, group: me?.place.find(item => item.key === "class_code")?.value };
  if (gate === "deny") return <Forbidden who="sinh viên" />;
  if (mine.forbidden) return <Forbidden who="sinh viên" />;
  if (mine.error) return <LoadError message={mine.error} onRetry={mine.reload} />;
  if (!mine.data) return <Loading label={t("trs.loading")} />;
  return <div className="tr-office rec"><TranscriptView data={mine.data} own who={who} /><RecordsNote /></div>;
}

const RANK: Record<string, MessageKey> = { "Xuất sắc": "trs.rankExcellent", "Giỏi": "trs.rankVeryGood", "Khá": "trs.rankGood", "Trung bình": "trs.rankAverage", "Yếu": "trs.rankWeak", "Kém": "trs.rankPoor" };

export interface Printed { name?: string | null; code?: string | null; group?: string | null }

export function TranscriptView({ data, own, who }: { data: Transcript; own?: boolean; who?: Printed }) {
  const t = useT();
  const { average } = useNumbers();
  if (data.terms.length === 0) return <Empty>{t(own ? "trs.none" : "trs.noneStaff")}</Empty>;
  return (
    <>
      <div className="rec-print-head">
        {who?.name && <p><strong>{who.name}</strong></p>}
        <p>{[who?.code && `${t("me.studentCode")}: ${who.code}`, who?.group && `${t("me.class")}: ${who.group}`, t("trs.printedOn", { day: new Date().toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" }) })].filter(Boolean).join(" · ")}</p>
      </div>
      <section className="campus-panel rec-panel" aria-label={t("trs.summary")}>
        <div className="campus-figures">
          <div className="campus-figure"><span>{t("trs.average")}</span><AreaIcon icon={Award} area="grades" size={18} /><strong>{average(data.average_x100)}</strong><small>{data.rank ? t("trs.rank", { rank: RANK[data.rank] ? t(RANK[data.rank]) : data.rank }) : t("trs.noAverage")}</small></div>
          <div className="campus-figure"><span>{t("trs.credits")}</span><AreaIcon icon={BookCheck} area="classes" size={18} /><strong>{data.earned_credits}</strong><small>{t("trs.creditsNote")}</small></div>
        </div>
        <p className="campus-note">{data.since ? t("trs.since", { term: data.since }) : t("trs.partial")}</p>
      </section>
      {data.terms.map(term => (
        <section key={term.term_id} className="campus-panel rec-panel" aria-label={termName({ name: term.term_name, year_code: term.year_code })}>
          <div className="campus-panel-head"><h2>{termName({ name: term.term_name, year_code: term.year_code })}</h2><span>{t("trs.termAverage", { value: average(term.average_x100) })}</span></div>
          <table className="campus-table campus-rows rec-transcript">
            <thead><tr><th scope="col">{t("trs.course")}</th><th scope="col" data-num>{t("trs.creditCol")}</th><th scope="col" data-num>{t("grd.score")}</th><th scope="col">{t("grd.letter")}</th><th scope="col">{t("trs.result")}</th></tr></thead>
            <tbody>{term.items.map(row => <Line key={row.section_id} row={row} own={own} />)}</tbody>
          </table>
        </section>
      ))}
      <p className="campus-note">{t("trs.basis", { basis: say(data.basis, data.basis.replaceAll("Điều", "Article").replaceAll(" và ", " and ")) })}</p>
    </>
  );
}

const NOTE: Record<Exclude<TranscriptRow["note_code"], "">, MessageKey> = {
  NOT_FINAL: "trs.noteNotFinal", RETAKEN: "trs.noteRetaken", BETTER_ELSEWHERE: "trs.noteBetter", OUTSIDE: "trs.noteOutside", PASS_ONLY: "trs.notePassOnly",
};

function Line({ row, own }: { row: TranscriptRow; own?: boolean }) {
  const t = useT();
  const { mark } = useNumbers();
  const waiting = row.standing === "DEFERRED" || row.standing === "MISSING";
  return (
    <tr data-old={!row.official || undefined}>
      <th scope="row">{own ? <Link plain href={`/classes?id=${encodeURIComponent(row.section_id)}&tab=grades`}>{row.course_name}</Link> : row.course_name}
        <small>{row.course_code} · {t("grd.published", { day: fullDate(row.published_at) })}{row.version > 1 && ` · ${t("trs.corrected")}`}</small>{row.note_code && <small>{t(NOTE[row.note_code])}</small>}</th>
      <td data-label={t("trs.creditCol")} data-num>{row.credits}</td>
      <td data-label={t("grd.score")} data-num>{mark(row.score_x10)}</td>
      <td data-label={t("grd.letter")}><strong>{row.letter}</strong></td>
      <td data-label={t("trs.result")}><span className="campus-pill" data-tone={waiting ? "warning" : row.passed ? "success" : "danger"}>{t(waiting ? "trs.waiting" : row.passed ? "trs.passed" : "trs.failed")}</span>{row.standing !== "NORMAL" && <small>{standingText(row.standing, t)}</small>}</td>
    </tr>
  );
}
