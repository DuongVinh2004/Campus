"use client";

import React from "react";
import Link from "@/components/shared/PageLink";
import { CalendarCheck2, LogIn, MapPin } from "lucide-react";
import type { ScheduleItem } from "../../lib/campus-ops-api";
import { vnDaysUntil, vnMondayEpoch } from "../../lib/exam-season";
import { useT, type MessageKey } from "../../lib/i18n";
import { weekdayName } from "../../lib/vn-date";
import { vnDayMonth, vnTimeRange } from "../../lib/schedule-time";
import type { Desk, DeskLoad } from "./desks";
import { Code } from "@/components/shared/Code";
import type { Loaded } from "./loaded";

const DAY_MS = 86_400_000;
const DAYS: MessageKey[] = ["week.mon", "week.tue", "week.wed", "week.thu", "week.fri", "week.sat", "week.sun"];

/** How far an entry is: under way, in minutes, in hours, or in days. */
function distance(item: ScheduleItem, now: number, t: ReturnType<typeof useT>): string {
  const minutes = Math.ceil((new Date(item.starts_at).getTime() - now) / 60_000);
  const days = vnDaysUntil(item.starts_at, now);
  if (minutes <= 0) return t("today.now");
  if (days <= 0) return minutes < 60 ? t("today.inMinutes", { n: minutes }) : t("today.inHours", { n: Math.floor(minutes / 60) });
  return days === 1 ? t("today.tomorrow") : t("today.inDays", { n: days });
}

/** The right half of the blue card for people with a timetable: the very next entry, and this week at a glance. */
export function HeroNext({ schedule, now }: { schedule: Loaded<ScheduleItem[]>; now: number }) {
  const t = useT();
  if (schedule.state === "error") return null; // the list below says so and offers another try
  const items = schedule.state === "ready" ? schedule.value : [];
  const next = items.find(item => new Date(item.ends_at).getTime() > now);
  const monday = vnMondayEpoch(now || 0);
  return (
    <aside className="today-side" data-kind="next" aria-label={t("today.sideNext")} aria-busy={schedule.state === "loading" || undefined}>
      <div className="today-side-next" data-entry={next?.kind}>
        <p><CalendarCheck2 size={18} aria-hidden="true" />{t("today.sideNext")}{next && now > 0 && <b>{distance(next, now, t)}</b>}</p>
        {next ? <>
          <strong>{next.course_name}</strong>
          <span>{weekdayName(next.starts_at, t)} {vnDayMonth(next.starts_at)}, {vnTimeRange(next.starts_at, next.ends_at)}</span>
          {next.location_label && <span><MapPin size={16} aria-hidden="true" /><Code>{next.location_label}</Code></span>}
        </> : <strong>{schedule.state === "loading" ? "\u00a0" : t("today.nextEmpty")}</strong>}
      </div>
      <ol className="today-week" aria-label={t("today.week")}>
        {now > 0 && DAYS.map((name, index) => {
          const start = monday + index * DAY_MS;
          const iso = new Date(start).toISOString();
          const events = items.filter(item => { const at = new Date(item.starts_at).getTime(); return at >= start && at < start + DAY_MS; });
          const today = vnDaysUntil(iso, now) === 0;
          return (
            <li key={name} data-today={today || undefined} aria-label={t("week.dayCount", { day: weekdayName(iso, t), date: vnDayMonth(iso), n: events.length })}>
              <small aria-hidden="true">{t(name)}</small>
              <strong aria-hidden="true">{Number(vnDayMonth(iso).slice(0, 2))}</strong>
              <span aria-hidden="true">{events.slice(0, 3).map(item => <i key={item.id} data-kind={item.kind} />)}</span>
            </li>
          );
        })}
      </ol>
    </aside>
  );
}

/** The same place for people who work on other people's requests: how much waits, before anything else. */
export function HeroFigures({ desk, load }: { desk: Desk; load: Loaded<DeskLoad> }) {
  const t = useT();
  if (load.state === "error") return null; // the panel below says so and offers another try
  return (
    <aside className="today-side" data-kind="figures" aria-label={t(desk.title)} aria-busy={load.state === "loading" || undefined}>
      {/* Which figures have something to say is known with the numbers: until then only their places are held. */}
      {load.state === "loading" && [0, 1, 2, 3].map(n => <i key={n} className="campus-skeleton" aria-hidden="true" />)}
      {load.state === "ready" && load.value.figures.map(figure => (
        <Link plain key={figure.label} href={figure.href ?? desk.href} data-late={(figure.late && !!figure.n) || undefined}>
          <strong>{figure.n}</strong><span>{t(figure.label)}</span>
        </Link>
      ))}
    </aside>
  );
}

export function HeroSignIn() {
  const t = useT();
  return (
    <section className="today-side" data-kind="signin" aria-labelledby="today-signin-title">
      <h2 id="today-signin-title">{t("today.signInTitle")}</h2>
      <p>{t("today.signInText")}</p>
      <Link href="/login"><LogIn size={18} aria-hidden="true" />{t("today.signIn")}</Link>
    </section>
  );
}
