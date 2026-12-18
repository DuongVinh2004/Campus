/** Exam season on the timetable, computed in Vietnam time (UTC+7, no daylight saving), never in the browser's zone. */
import type { ScheduleItem } from "./campus-ops-api";

const VN_OFFSET_MS = 7 * 60 * 60 * 1000;
const DAY_MS = 86_400_000;

const startOf = (item: ScheduleItem) => new Date(item.starts_at).getTime();
const byStart = (a: ScheduleItem, b: ScheduleItem) => startOf(a) - startOf(b);

/** 00:00 Monday, Vietnam time, of the week holding `epochMs` (as epoch milliseconds). */
export function vnMondayEpoch(epochMs: number): number {
  const vn = new Date(epochMs + VN_OFFSET_MS);
  const sinceMonday = (vn.getUTCDay() + 6) % 7;
  return Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate() - sinceMonday) - VN_OFFSET_MS;
}

/** Whole calendar days (Vietnam dates) from `nowMs` to the start of `targetIso`: 0 today, 1 tomorrow. */
export function vnDaysUntil(targetIso: string, nowMs: number): number {
  const day = (epochMs: number) => {
    const vn = new Date(epochMs + VN_OFFSET_MS);
    return Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate());
  };
  return Math.round((day(new Date(targetIso).getTime()) - day(nowMs)) / DAY_MS);
}

/**
 * The week the timetable should open on. A week with a lesson or an exam stays. A week with neither (the break after the
 * last lessons, the days before the exams) gives way to the week of the nearest exam in `upcoming`, so the student lands
 * on what they have to sit rather than on an empty grid. Returns that week's Monday, or null to stay.
 */
export function examSeasonWeek(weekItems: ScheduleItem[], upcoming: ScheduleItem[], mondayEpoch: number): number | null {
  if (weekItems.some((item) => item.kind === "CLASS" || item.kind === "EXAM")) return null;
  const next = upcoming.filter((item) => item.kind === "EXAM" && startOf(item) >= mondayEpoch).sort(byStart)[0];
  if (!next) return null;
  const target = vnMondayEpoch(startOf(next));
  return target === mondayEpoch ? null : target;
}

/**
 * The exams ahead when the student is in exam season: `upcoming` (their own timetable from now on) holds no lesson any
 * more but still holds exams. Empty in term time, so the home page only puts exams first once lessons are over.
 */
export function examSeasonExams(upcoming: ScheduleItem[], nowMs: number): ScheduleItem[] {
  const ahead = upcoming.filter((item) => new Date(item.ends_at).getTime() > nowMs);
  if (ahead.some((item) => item.kind === "CLASS")) return [];
  return ahead.filter((item) => item.kind === "EXAM").sort(byStart);
}
