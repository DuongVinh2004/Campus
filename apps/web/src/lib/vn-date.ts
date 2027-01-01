/** Dates as people read them on the page. Always in Vietnam time (UTC+7, no daylight saving), never the browser's zone. */
import type { MessageKey } from "@/lib/i18n";

export type Translate = (key: MessageKey, vars?: Record<string, string | number>) => string;

const WEEKDAY_KEYS: MessageKey[] = ["week.34", "week.28", "week.29", "week.30", "week.31", "week.32", "week.33"];
const SHORT_KEYS: MessageKey[] = ["week.sun", "week.mon", "week.tue", "week.wed", "week.thu", "week.fri", "week.sat"];
const VN_OFFSET_MS = 7 * 3600000;
const pad = (n: number) => String(n).padStart(2, "0");
const vn = (iso: string | number) => new Date(new Date(iso).getTime() + VN_OFFSET_MS);
const valid = (iso: string) => !Number.isNaN(new Date(iso).getTime());

export const hhmm = (minutes: number): string => `${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`;
/** Minutes since midnight of "HH:MM" or of an instant. */
export function minutesOf(time: string): number {
  if (time.includes("T")) { const d = vn(time); return d.getUTCHours() * 60 + d.getUTCMinutes(); }
  const [h, m] = time.split(":").map(Number);
  return (h || 0) * 60 + (m || 0);
}
export const clock = (iso: string): string => (valid(iso) ? hhmm(minutesOf(new Date(iso).toISOString())) : "");
export const dayMonth = (iso: string): string => { const d = vn(iso); return `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)}`; };
/** "22/12/2026" for an instant or a plain date. */
export const fullDate = (iso: string): string => (valid(iso) ? `${dayMonth(iso)}/${vnDate(iso).slice(0, 4)}` : iso);
export const weekdayName = (iso: string, t: Translate): string => (valid(iso) ? t(WEEKDAY_KEYS[vn(iso).getUTCDay()]) : "");
export const shortWeekday = (iso: string, t: Translate): string => t(SHORT_KEYS[vn(iso).getUTCDay()]);
export const vnToday = (now: number = Date.now()): string => vn(now).toISOString().slice(0, 10);
/** The calendar date (2026-12-22) of an instant. */
export const vnDate = (iso: string): string => vn(iso).toISOString().slice(0, 10);

export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** "Thứ Ba 22/12" for a calendar date (2026-12-22) or an instant. */
export function dayName(date: string, t: Translate): string {
  const iso = date.length > 10 ? date : `${date}T12:00:00+07:00`;
  return valid(iso) ? `${t(WEEKDAY_KEYS[vn(iso).getUTCDay()])} ${dayMonth(iso)}` : date;
}

/** "Thứ Ba 22/12, 14:00" for one instant: a time something is due, or begins. */
export const momentText = (iso: string, t: Translate): string => `${dayName(iso, t)}, ${clock(iso)}`;

/** "14:00 – 16:00" on one line: a browser may break after the dash even before a no-break space, so a word joiner stands there. */
export const clockRange = (from: string, to: string): string => `${from}\u00a0–\u2060\u00a0${to}`;

/** "Thứ Ba 22/12, 14:00 – 16:00" for two instants of the same day. */
export const slotText = (from: string, to: string, t: Translate): string => `${dayName(from, t)}, ${clockRange(clock(from), clock(to))}`;

/** "Hôm nay, 14:30", "Hôm qua, 09:05", "Thứ Ba 15/12, 09:05", or with the year when it is another one. */
export function whenText(iso: string | null | undefined, t: Translate, now: number = Date.now()): string {
  if (!iso || !valid(iso)) return "";
  const day = vnDate(iso), today = vnToday(now);
  if (day === today) return `${t("date.today")}, ${clock(iso)}`;
  if (day === addDays(today, -1)) return `${t("date.yesterday")}, ${clock(iso)}`;
  if (day.slice(0, 4) !== today.slice(0, 4)) return `${dayMonth(iso)}/${day.slice(0, 4)}, ${clock(iso)}`;
  return `${dayName(iso, t)}, ${clock(iso)}`;
}

/** The same moment inside a sentence: "Gửi hôm nay, 15:53", "Gửi thứ Tư 16/12, 16:20". */
export const whenIn = (iso: string, t: Translate): string => whenText(iso, t).replace(/^(Hôm|Thứ|Chủ|Today|Yesterday|Tomorrow)/, (word) => word.toLowerCase());

/** How long ago, for today ("Vừa xong", "5 phút trước", "3 giờ trước"); an earlier day reads as whenText. */
export function agoText(iso: string, t: Translate, now: number = Date.now()): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60000);
  if (!(minutes >= 1)) return t("inbox.justNow");
  if (minutes < 60) return t("inbox.minutesAgo", { n: minutes });
  return vnDate(iso) === vnToday(now) ? t("inbox.hoursAgo", { n: Math.floor(minutes / 60) }) : whenText(iso, t, now);
}
