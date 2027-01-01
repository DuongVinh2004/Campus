"use client";

import React, { useEffect, useState } from "react";
import Link from "@/components/shared/PageLink";
import { GraduationCap, MapPin } from "lucide-react";
import { useT } from "../../lib/i18n";
import { scheduleApi, type ScheduleItem } from "../../lib/campus-ops-api";
import { examSeasonExams, vnDaysUntil } from "../../lib/exam-season";
import { vnDayMonth, vnTimeRange } from "../../lib/schedule-time";
import { Code } from "@/components/shared/Code";
import { roleGate, useShellActor } from "../../lib/shell-actor";

const WINDOW_DAYS = 30; // the same window as the schedule page's "Sắp tới" panel
const SHOWN = 3;
const SCHEDULE_ROLES = ["STUDENT", "LECTURER"]; // UAM schedule.view: nobody else has a timetable to ask for

/** Home page in exam season: once the student's own timetable holds no lesson in the next 30 days but still holds exams,
 *  their next exams come first, each with its countdown. Nothing while loading, on failure, for an account without a
 *  timetable or in term time, so it never takes the place of today's tasks outside the season. */
export function ExamSeasonCard() {
  const t = useT();
  const [exams, setExams] = useState<ScheduleItem[]>([]);
  const [now, setNow] = useState(0);
  const gate = roleGate(useShellActor(), SCHEDULE_ROLES);

  useEffect(() => {
    if (gate !== "call") return;
    let live = true;
    const at = Date.now();
    scheduleApi
      .list(new Date(at).toISOString(), new Date(at + WINDOW_DAYS * 86_400_000).toISOString())
      .then((res) => {
        if (!live) return;
        setNow(at);
        setExams(examSeasonExams(res.items || [], at));
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [gate]);

  if (exams.length === 0) return null;
  return (
    <section aria-labelledby="exam-season-title" data-testid="exam-season-card" className="campus-card space-y-2 p-4 text-left">
      <h2 id="exam-season-title" className="flex items-center gap-2 font-semibold">
        <GraduationCap className="h-5 w-5 shrink-0 text-amber-500" aria-hidden="true" />
        {t("homex.47")}
      </h2>
      <p className="text-sm text-[var(--text-secondary)]">{t("homex.48", { n: exams.length })}</p>
      <ul className="space-y-2">
        {exams.slice(0, SHOWN).map((exam) => {
          const days = vnDaysUntil(exam.starts_at, now);
          return (
            <li key={exam.id} data-testid={`exam-season-item-${exam.id}`} className="text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong>{exam.course_name}</strong>
                <span className="rounded-full bg-[var(--color-primary-light)] px-2 py-0.5 text-xs font-semibold text-[var(--color-primary)]">
                  {days <= 0 ? t("weekx.4") : t("weekx.5", { n: days })}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-x-2 text-xs text-[var(--text-secondary)]">
                <span>{vnDayMonth(exam.starts_at)} · {vnTimeRange(exam.starts_at, exam.ends_at)}</span>
                {exam.location_label && (
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" />
                    <Code>{exam.location_label}</Code>
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <Link href="/schedule" className="inline-flex min-h-[44px] items-center text-sm font-medium text-[var(--color-primary)]">{t("homex.49")}</Link>
    </section>
  );
}
