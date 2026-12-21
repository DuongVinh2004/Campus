"use client";

// The year plan as a strip of numbered weeks (like the year plan table in the student handbook): teaching weeks and exam
// weeks of each term, and the days off inside each week. Week 1 is the week of the year's first Monday.
import React, { useEffect, useState } from "react";
import { trainingApi, type TermDaysOff, type TrainingTerm, type TrainingYear } from "@/lib/training-api";

export interface DayOff { date: string; note: string }

export interface StripWeek { no: number; monday: string; term?: string; kind: "TEACHING" | "EXAM" | "GAP"; daysOff: DayOff[] }

const DAY = 86_400_000;
const utc = (iso: string) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);
const isoOf = (ms: number) => new Date(ms).toISOString().slice(0, 10);

export function termFirstWeek(term: Pick<TrainingTerm, "first_week" | "starts_on">, week1Monday: string): number {
  return term.first_week ?? Math.floor((utc(term.starts_on) - utc(week1Monday)) / (7 * DAY)) + 1;
}

/** Monday (ISO date) of a year week. */
export function weekMonday(week1Monday: string, week: number): string {
  return isoOf(utc(week1Monday) + (week - 1) * 7 * DAY);
}

/** Sunday (ISO date) of a year week. */
export function weekSunday(week1Monday: string, week: number): string {
  return isoOf(utc(week1Monday) + (week * 7 - 1) * DAY);
}

/** Every week from week 1 to the end of the last term, with what it holds. */
export function yearWeeks(year: Pick<TrainingYear, "week1_monday">, terms: TrainingTerm[], extraDaysOff: DayOff[] = []): StripWeek[] {
  const byWeek = new Map<number, Pick<StripWeek, "term" | "kind">>();
  let last = 0;
  for (const term of terms) {
    const first = termFirstWeek(term, year.week1_monday);
    for (let i = 0; i < term.teaching_weeks + term.exam_weeks; i++) {
      byWeek.set(first + i, { term: term.code, kind: i < term.teaching_weeks ? "TEACHING" : "EXAM" });
    }
    last = Math.max(last, first + term.teaching_weeks + term.exam_weeks - 1);
  }
  // The business calendar (GET /terms/{id}/days-off) is the source; the term's own day notes fill in what it does not list.
  const offs: DayOff[] = [...extraDaysOff];
  for (const t of terms) for (const [date, note] of Object.entries(t.day_notes ?? {})) if (!offs.some(d => d.date === date)) offs.push({ date, note });
  return Array.from({ length: last }, (_, index) => {
    const no = index + 1;
    const monday = weekMonday(year.week1_monday, no);
    const end = utc(monday) + 7 * DAY;
    const daysOff = offs.filter(d => utc(d.date) >= utc(monday) && utc(d.date) < end);
    return { no, monday, ...(byWeek.get(no) ?? { kind: "GAP" as const }), daysOff };
  });
}

const KIND = { TEACHING: "học", EXAM: "thi", GAP: "nghỉ giữa kỳ" } as const;

/** The days off of every term from the API (one read per term); a failed read leaves that term to its own day notes. */
export function useTermsDaysOff(terms: Pick<TrainingTerm, "id">[]): { days: DayOff[]; byTerm: Record<string, TermDaysOff> } {
  const key = terms.map(t => t.id).join("|");
  const [byTerm, setByTerm] = useState<Record<string, TermDaysOff>>({});
  useEffect(() => {
    let active = true;
    const ids = key ? key.split("|") : [];
    Promise.all(ids.map(termId => trainingApi.daysOff(termId).then(value => [termId, value] as const).catch(() => null)))
      .then(results => { if (active) setByTerm(Object.fromEntries(results.filter((r): r is [string, TermDaysOff] => r !== null))); });
    return () => { active = false; };
  }, [key]);
  const days = Object.values(byTerm).flatMap(t => t.items.map(i => ({ date: i.date, note: i.name })))
    .filter((d, index, all) => all.findIndex(x => x.date === d.date) === index);
  return { days, byTerm };
}

export function WeekStrip({ year, terms, label = "Dải tuần của năm học", daysOff = [] }: {
  year: Pick<TrainingYear, "week1_monday">; terms: TrainingTerm[]; label?: string; daysOff?: DayOff[];
}) {
  const weeks = yearWeeks(year, terms, daysOff);
  if (!weeks.length) return <p className="text-sm">Chưa có học kỳ nào nên chưa có dải tuần.</p>;
  return (
    <div>
      <ol aria-label={label} className="flex flex-wrap gap-1" data-testid="week-strip">
        {weeks.map(week => (
          <li key={week.no} data-kind={week.kind}
            title={`Tuần ${week.no} từ ${week.monday}${week.daysOff.length ? ` · Nghỉ: ${week.daysOff.map(d => `${d.date} ${d.note}`).join("; ")}` : ""}`}
            className={`w-14 rounded-md border px-1 py-0.5 text-center text-[11px] leading-tight ${week.kind === "TEACHING"
              ? "border-blue-300 bg-blue-50 dark:border-blue-800 dark:bg-blue-950/40"
              : week.kind === "EXAM" ? "border-violet-300 bg-violet-50 dark:border-violet-800 dark:bg-violet-950/40"
              : "border-[var(--border-color)]"}`}>
            <strong className="block">T{week.no}</strong>
            <span className="block">{week.term ? `${week.term} ${KIND[week.kind]}` : KIND.GAP}</span>
            {week.daysOff.length > 0 && <span className="block font-semibold text-red-700 dark:text-red-300">{week.daysOff.length} ngày nghỉ</span>}
          </li>
        ))}
      </ol>
      <p className="mt-1 text-xs text-[var(--text-secondary)]">Xanh: tuần học · Tím: tuần thi · Đỏ: có ngày nghỉ trong tuần (rê chuột để xem).</p>
    </div>
  );
}
