import type { Language } from "@/lib/i18n";

const MINUTE_MS = 60_000;
const DAY_MS = 24 * 60 * MINUTE_MS;

export const CAMPUS_TIMEZONE = "Asia/Bangkok";

export function classTimeZone(value = CAMPUS_TIMEZONE): string {
  try { new Intl.DateTimeFormat("vi-VN", { timeZone: value }); return value; }
  catch { return CAMPUS_TIMEZONE; }
}

const VIETNAM_ZONES = ["Asia/Bangkok", "Asia/Ho_Chi_Minh", "Asia/Saigon"];
/** The class's zone in words. Every class at the university runs on Vietnam time, so its code is never shown. */
export const zoneName = (timeZone: string): string => VIETNAM_ZONES.includes(timeZone) ? "giờ Việt Nam" : `múi giờ ${timeZone}`;
/** " (múi giờ Europe/Paris)" after a field label, or nothing for Vietnam time. */
export const zoneNote = (timeZone: string, language: Language = "vi"): string => VIETNAM_ZONES.includes(timeZone) ? ""
  : language === "en" ? ` (time zone ${timeZone})` : ` (${zoneName(timeZone)})`;

/** "09:00, Thứ Ba 22/12/2026" of an instant, on the class's clock; "09:00, Tuesday 22/12/2026" for an English reader. */
export function classDateTimeText(instant: string | number, timeZone: string, language: Language = "vi"): string {
  const local = classDateTime(instant, timeZone);
  const weekday = new Intl.DateTimeFormat(language === "en" ? "en-GB" : "vi-VN", { timeZone, weekday: "long" }).format(new Date(instant)).replace("Chủ Nhật", "Chủ nhật");
  const [year, month, day] = local.slice(0, 10).split("-");
  return `${local.slice(11)}, ${weekday} ${day}/${month}/${year}`;
}

/** The same words for a time still being typed: its offset is told only outside Vietnam, where the clock can repeat an hour. */
export function wallTimeText(wall: { local: string; offset_minutes?: number }, timeZone: string): string {
  if (!wall.local) return "chưa chọn";
  const instant = classDateTimeCandidates(wall.local, timeZone);
  const chosen = instant.length > 1 ? instant.find(item => item.offsetMinutes === wall.offset_minutes) : instant[0];
  const text = chosen ? classDateTimeText(chosen.utc, timeZone) : wall.local.replace("T", " ");
  return zoneNote(timeZone) && wall.offset_minutes !== undefined ? `${text} (${utcOffsetLabel(wall.offset_minutes)})` : text;
}

export function classDateTime(instant: string | number, timeZone: string): string {
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  const parts = Object.fromEntries(formatter.formatToParts(new Date(instant)).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

export function classDateTimeCandidates(local: string, timeZone: string): { utc: string; offsetMinutes: number }[] {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local)) return [];
  const wallTime = Date.parse(`${local}Z`);
  if (!Number.isFinite(wallTime)) return [];
  const candidates = new Set<number>();
  for (const sample of [wallTime - DAY_MS, wallTime, wallTime + DAY_MS]) {
    const localSample = Date.parse(`${classDateTime(sample, timeZone)}Z`);
    const instant = wallTime - (localSample - sample);
    if (classDateTime(instant, timeZone) === local) candidates.add(instant);
  }
  return [...candidates].sort((a, b) => a - b).map(instant => ({
    utc: new Date(instant).toISOString(), offsetMinutes: (wallTime - instant) / MINUTE_MS,
  }));
}

export function classDateTimeToUtc(local: string, timeZone: string): string {
  if (!Number.isFinite(Date.parse(`${local}Z`))) throw new Error("Nhập ngày giờ theo múi giờ của lớp.");
  const candidates = classDateTimeCandidates(local, timeZone);
  if (candidates.length !== 1) throw new Error("Giờ này bị trùng hoặc không tồn tại trong múi giờ của lớp. Hãy chọn giờ khác.");
  return candidates[0].utc;
}

export function utcOffsetLabel(minutes: number): string {
  const absolute = Math.abs(minutes);
  return `UTC${minutes < 0 ? "−" : "+"}${String(Math.floor(absolute / 60)).padStart(2, "0")}:${String(absolute % 60).padStart(2, "0")}`;
}
