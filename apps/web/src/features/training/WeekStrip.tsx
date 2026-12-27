"use client";

// The year plan as a strip of numbered weeks (like the year plan table in the student handbook): teaching weeks and exam
// weeks of each term, and the days off inside each week. Week 1 is the week of the year's first Monday.
import React, { useEffect, useState } from "react";
import { shortTerm } from "./shared";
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

const KIND = { TEACHING: "tuần học", EXAM: "tuần thi" } as const;

/** The days off of every term from the API (one read per term); a failed read leaves that term to its own day notes. */
export function useTermsDaysOff(terms: Pick<TrainingTerm, "id">[]): { days: DayOff[]; undeclared: number[]; byTerm: Record<string, TermDaysOff> } {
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
  const undeclared = [...new Set(Object.values(byTerm).flatMap(t => t.undeclared_years ?? []))].sort();
  return { days, undeclared, byTerm };
}

const dayMonth = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

/** The days off in order, a run of days with the same name as one line ("13/02 – 21/02 Nghỉ Tết"). */
export function daysOffRanges(daysOff: DayOff[]): { from: string; to: string; note: string }[] {
  const out: { from: string; to: string; note: string }[] = [];
  for (const day of [...daysOff].sort((a, b) => a.date.localeCompare(b.date))) {
    const last = out[out.length - 1];
    if (last && last.note === day.note && utc(day.date) - utc(last.to) <= DAY) last.to = day.date;
    else out.push({ from: day.date, to: day.date, note: day.note });
  }
  return out;
}

export function WeekStrip({ year, terms, label = "Các tuần của năm học", daysOff = [], undeclared = [] }: {
  year: Pick<TrainingYear, "week1_monday">; terms: TrainingTerm[]; label?: string; daysOff?: DayOff[]; undeclared?: number[];
}) {
  const weeks = yearWeeks(year, terms, daysOff);
  if (!weeks.length) return <p className="campus-note">Chưa có học kỳ nào nên chưa có lịch tuần.</p>;
  const groups: { term?: string; weeks: StripWeek[] }[] = [];
  for (const week of weeks) {
    const last = groups[groups.length - 1];
    if (last && last.term === week.term) last.weeks.push(week); else groups.push({ term: week.term, weeks: [week] });
  }
  // Weeks before the first term are not a break between two terms.
  const firstTeaching = weeks.find(w => w.term)?.no ?? 1;
  const gapName = (no: number) => (no < firstTeaching ? "Trước học kỳ" : "Nghỉ giữa kỳ");
  const kindOf = (week: StripWeek) => (week.kind === "GAP" ? gapName(week.no).toLowerCase() : KIND[week.kind]);
  const off = daysOffRanges(weeks.flatMap(w => w.daysOff));
  return (
    <div className="tr-weeks">
      <div role="group" aria-label={label} data-testid="week-strip">
        {groups.map(({ term, weeks: list }) => {
          const name = terms.find(t => t.code === term)?.name;
          const span = `${dayMonth(list[0].monday)} – ${dayMonth(isoOf(utc(list[list.length - 1].monday) + 6 * DAY))}`;
          return (
            <div key={list[0].no} className="tr-weeks-term" data-gap={term ? undefined : ""}>
              <p><strong>{name ? shortTerm(name) : term ?? gapName(list[0].no)}</strong><span>{span}</span></p>
              <ol>
                {list.map(week => (
                  <li key={week.no} data-kind={week.kind} data-off={week.daysOff.length ? "" : undefined}
                    title={`Tuần ${week.no}, từ ${dayMonth(week.monday)}: ${kindOf(week)}`}>
                    <span className="sr-only">Tuần </span>{week.no}<span className="sr-only">, {kindOf(week)}</span>
                    {week.daysOff.length > 0 && <span className="sr-only">, {week.daysOff.length} ngày nghỉ</span>}
                  </li>
                ))}
              </ol>
            </div>
          );
        })}
      </div>
      <ul className="tr-weeks-key" aria-label="Chú thích">
        <li data-kind="TEACHING">Tuần học</li><li data-kind="EXAM">Tuần thi</li>{off.length > 0 && <li data-kind="OFF">Có ngày nghỉ</li>}
      </ul>
      {off.length > 0 && (
        <ul className="tr-weeks-off" aria-label="Ngày nghỉ">
          {off.map(d => <li key={d.from}><strong>{d.from === d.to ? dayMonth(d.from) : `${dayMonth(d.from)} – ${dayMonth(d.to)}`}</strong> {d.note}</li>)}
        </ul>
      )}
      {undeclared.length > 0 && <p className="campus-warn">Chưa có lịch nghỉ lễ, Tết năm {undeclared.join(", ")} nên các ngày nghỉ của năm đó chưa được đánh dấu.</p>}
    </div>
  );
}
