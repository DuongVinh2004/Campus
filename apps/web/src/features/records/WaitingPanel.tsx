"use client";

import React, { useCallback, useEffect } from "react";
import Link from "next/link";
import { ArrowRight, Award, CalendarX2, ClipboardCheck, FileCheck2, TriangleAlert, UserRoundCheck, type LucideIcon } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import { classesApi, type WaitingItem, type WaitingKind } from "@/lib/records-api";
import { vnDayMonth } from "@/lib/schedule-time";
import type { Translate } from "@/lib/vn-date";
import { LoadProblem, useLoaded } from "../home/loaded";
import { useNumbers } from "./shared";

const SHOWN = 5;
const ROWS: Record<WaitingKind, { icon: LucideIcon; text: MessageKey; tab?: string }> = {
  GRADES_RETURNED: { icon: FileCheck2, text: "wait.returned", tab: "grades" },
  GRADES_DUE: { icon: FileCheck2, text: "wait.due", tab: "grades" },
  LEAVE: { icon: CalendarX2, text: "wait.leave", tab: "leave" },
  NOT_TAKEN: { icon: UserRoundCheck, text: "wait.notTaken", tab: "attendance" },
  PUBLISHED: { icon: Award, text: "wait.published", tab: "grades" },
  ABSENCE: { icon: TriangleAlert, text: "wait.absence", tab: "attendance" },
  TO_APPROVE: { icon: ClipboardCheck, text: "wait.approve" },
  TO_PUBLISH: { icon: ClipboardCheck, text: "wait.publish" },
};

const pill = (item: WaitingItem, t: Translate, share: (tenths: number) => string): { text: string; tone?: string } | null => {
  if (item.kind === "ABSENCE") return { text: t("att.share", { pct: share(item.percent_x10 ?? 0) }), tone: item.level === 3 ? "danger" : "warning" };
  if (item.kind !== "GRADES_DUE" || !item.due_on) return null;
  return (item.days_left ?? 0) < 0 ? { text: t("wait.late"), tone: "danger" } : { text: t("wait.until", { day: vnDayMonth(`${item.due_on}T00:00:00+07:00`) }) };
};

/** On "Hôm nay": what waits in one's classes. Nothing is drawn while it loads or when nothing waits; `onFound` hears of anything that does. */
export function WaitingPanel({ onFound }: { onFound: () => void }) {
  const t = useT();
  const { share } = useNumbers();
  const [load, retry] = useLoaded(useCallback(() => classesApi.waiting(), []), true);
  const some = load.state === "ready" && load.value.length > 0;
  useEffect(() => { if (some) onFound(); }, [some, onFound]);
  if (load.state === "loading" || (load.state === "ready" && !load.value.length)) return null;
  const items = load.state === "ready" ? load.value : [];
  const mine = !items.some(item => item.kind === "TO_APPROVE" || item.kind === "TO_PUBLISH") || items.some(item => item.section_id);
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
            const href = item.section_id ? `/classes?id=${encodeURIComponent(item.section_id)}&tab=${row.tab}` : "/grades/approvals";
            const what = t(row.text, { n: item.count ?? 0 });
            return (
              <li key={`${item.kind}${item.section_id ?? ""}`}>
                <Link href={href}>
                  <row.icon size={19} aria-hidden="true" />
                  <span><strong>{item.course_name ?? what}</strong>{item.course_name && <small>{what} · {item.section_code}</small>}</span>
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
