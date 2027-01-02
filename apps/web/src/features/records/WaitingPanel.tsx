"use client";

import React, { useCallback, useEffect } from "react";
import Link from "@/components/shared/PageLink";
import { ArrowRight, Award, CalendarClock, CalendarX2, ClipboardCheck, DoorOpen, FileCheck2, MessageSquareWarning, NotebookPen, TriangleAlert, UserRoundCheck, type LucideIcon } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { classesApi, type WaitingItem, type WaitingKind } from "@/lib/records-api";
import { vnClock, vnDayMonth } from "@/lib/schedule-time";
import type { Translate } from "@/lib/vn-date";
import { LoadProblem, useLoaded } from "../home/loaded";
import { Code } from "@/components/shared/Code";
import { useNumbers } from "./shared";

const SHOWN = 5;
const ROWS: Record<WaitingKind, { icon: LucideIcon; text: MessageKey; tab?: string; href?: string }> = {
  GRADES_RETURNED: { icon: FileCheck2, text: "wait.returned", tab: "grades" },
  GRADES_DUE: { icon: FileCheck2, text: "wait.due", tab: "grades" },
  LEAVE: { icon: CalendarX2, text: "wait.leave", tab: "leave" },
  NOT_TAKEN: { icon: UserRoundCheck, text: "wait.notTaken", tab: "attendance" },
  PUBLISHED: { icon: Award, text: "wait.published", tab: "grades" },
  ABSENCE: { icon: TriangleAlert, text: "wait.absence", tab: "attendance" },
  TO_APPROVE: { icon: ClipboardCheck, text: "wait.approve" },
  TO_PUBLISH: { icon: ClipboardCheck, text: "wait.publish" },
  TO_CORRECT: { icon: ClipboardCheck, text: "wait.correct" },
  ASSIGNMENT_DUE: { icon: NotebookPen, text: "wait.assignmentDue", tab: "assignments" },
  ASSIGNMENT_TO_MARK: { icon: NotebookPen, text: "wait.toMark", tab: "assignments" },
  EXAM_WATCH: { icon: DoorOpen, text: "wait.watch" },
  EXAM_WATCH_MOVED: { icon: DoorOpen, text: "wait.watchMoved" },
  EXAM_RECORD: { icon: DoorOpen, text: "wait.record" },
  APPEALS: { icon: MessageSquareWarning, text: "wait.appeals", href: "/classes" },
  APPEALS_ASSIGN: { icon: MessageSquareWarning, text: "wait.appealsAssign" },
  APPEALS_OFFICE: { icon: MessageSquareWarning, text: "wait.appealsOffice" },
  DEFERRALS: { icon: CalendarX2, text: "wait.deferrals", href: "/exams?tab=requests" },
  TEACHING_REQUESTS: { icon: CalendarClock, text: "wait.teachingRequests", href: "/teaching" },
};

const pill = (item: WaitingItem, t: Translate, share: (tenths: number) => string): { text: string; tone?: string } | null => {
  if (item.kind === "ABSENCE") return { text: t("att.share", { pct: share(item.percent_x10 ?? 0) }), tone: item.level === 3 ? "danger" : "warning" };
  if (item.kind === "ASSIGNMENT_DUE" && item.due_at) return { text: t("wait.untilTime", { time: vnClock(item.due_at), day: vnDayMonth(item.due_at) }), tone: "warning" };
  if (item.starts_at) return { text: vnDayMonth(item.starts_at) };
  if (item.kind !== "GRADES_DUE" || !item.due_on) return null;
  return (item.days_left ?? 0) < 0 ? { text: t("wait.late"), tone: "danger" } : { text: t("wait.until", { day: vnDayMonth(`${item.due_on}T00:00:00+07:00`) }) };
};

/** On "Hôm nay": what waits in one's classes. Nothing is drawn when nothing waits; while it loads its place is held, so the cards
 *  around it do not move twice. `onFound` hears of anything that waits. `own`: one's own classes and rooms only; the blue card
 *  already counts what waits for the office. `scheduled`: the timetable stands beside it and already has the rooms one watches, so only
 *  a change of them is said here. */
export function WaitingPanel({ onFound, own = false, scheduled = false }: { onFound: () => void; own?: boolean; scheduled?: boolean }) {
  const t = useT();
  const { share } = useNumbers();
  const [load, retry] = useLoaded(useCallback(() => classesApi.waiting(), []), true);
  const items = load.state === "ready" ? load.value.filter(item => item.kind in ROWS && (!own || item.section_id || item.exam_id) && !(scheduled && item.kind === "EXAM_WATCH")) : []; // a page left open while the server learns a new kind of thing passes over it
  const some = items.length > 0;
  useEffect(() => { if (some) onFound(); }, [some, onFound]);
  if (load.state === "loading") return <span className="campus-skeleton today-held" data-hold aria-hidden="true" />;
  if ((load.state === "ready" && !some) || (load.state === "error" && own)) return null;
  const mine = !items.length || items.some(item => item.section_id);
  return (
    <section className="campus-panel today-panel" aria-labelledby="today-classes-title">
      <header>
        <h2 id="today-classes-title">{t("wait.title")}</h2>
        {mine && <Link href="/classes" className="today-link">{t("nav.classes")}<ArrowRight size={16} aria-hidden="true" /></Link>}
      </header>
      {load.state === "error" && <LoadProblem text={t("wait.error")} onRetry={retry} />}
      {items.length > 0 && (
        <ul className="today-rows">
          {items.slice(0, SHOWN).map(item => {
            const row = ROWS[item.kind], tag = pill(item, t, share);
            const href = item.exam_id ? `/exams?id=${encodeURIComponent(item.exam_id)}` : item.section_id ? `/classes?id=${encodeURIComponent(item.section_id)}&tab=${row.tab}${item.assignment_id ? `&assignment=${encodeURIComponent(item.assignment_id)}` : ""}` : row.href ?? "/grades/approvals";
            const what = t(row.text, { n: item.count ?? 0, title: item.title ?? "", room: item.room_code ?? "" });
            return (
              <li key={`${item.kind}${item.assignment_id ?? item.exam_id ?? item.section_id ?? ""}`}>
                <Link plain href={href}>
                  <row.icon size={20} aria-hidden="true" />
                  <span><strong>{item.course_name ?? what}</strong>{item.course_name && <small>{what} · <Code>{item.section_code}</Code></small>}</span>
                  {tag && <span className="campus-pill" data-tone={tag.tone}>{tag.text}</span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {items.length > SHOWN && <footer><small>{t("wait.more", { n: items.length - SHOWN })}</small></footer>}
    </section>
  );
}
