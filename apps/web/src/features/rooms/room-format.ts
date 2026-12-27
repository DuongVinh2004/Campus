import type { BusyInterval, Room, RoomKind } from "@/lib/campus-ops-api";
import { say } from "@/lib/api/page-language";
import type { MessageKey } from "@/lib/i18n";
import { minutesOf, type Translate } from "@/lib/vn-date";

// Labels are message keys, translated where they are shown.
const FEATURE_KEYS: Record<string, MessageKey> = {
  MAY_CHIEU: "rooms.22", DIEU_HOA: "rooms.23", SAN_KHAU: "rooms.24", MAY_TINH: "rooms.25", MAN_HINH: "rooms.26", BANG_TRANG: "rooms.27",
};
const FEATURE_PLAIN: Record<string, string> = {
  WIFI: "Wi‑Fi", MICRO: "Micro", MAY_THI_NGHIEM: "Máy thí nghiệm", LOA: "Loa", TIVI: "Tivi", BAN_VE: "Bàn vẽ", MAY_CAT_LASER: "Máy cắt laser",
};
const FEATURE_ENGLISH: Record<string, string> = {
  MICRO: "Microphone", MAY_THI_NGHIEM: "Lab equipment", LOA: "Speakers", TIVI: "TV", BAN_VE: "Drawing desks", MAY_CAT_LASER: "Laser cutter",
};
/** A feature code with no label ("MAY_THI_NGHIEM" before it was added) is shown as words, never as the raw code. */
export function featureLabel(code: string): string {
  if (FEATURE_PLAIN[code]) return FEATURE_PLAIN[code];
  const words = code.toLowerCase().split("_").filter(Boolean).join(" ");
  return words ? words[0].toUpperCase() + words.slice(1) : code;
}
export const featureText = (code: string, t: Translate): string => (FEATURE_KEYS[code] ? t(FEATURE_KEYS[code]) : say(featureLabel(code), FEATURE_ENGLISH[code] ?? featureLabel(code)));

/** 2026-12-15 → 15/12/2026, the way a Vietnamese student reads a date. */
export function viDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

export const KIND_KEYS: Record<RoomKind, MessageKey> = {
  lecture: "rooms.7", lab: "rooms.8", meeting: "rooms.9", study: "rooms.10", hall: "rooms.11", studio: "rooms4.1",
};

/** "H1" is read as "Tòa H1"; a building that already carries its own name ("Nhà sinh viên") is left alone. */
export const buildingText = (building: string, t: Translate): string => (/^\S{1,4}$/.test(building) ? t("rooms3.2", { b: building }) : building);
/** Where the room is, without repeating the building its name already says. */
export function placeText(room: Room, t: Translate): string {
  const floor = t("rooms5.floor", { n: room.floor });
  return room.display_name.includes(room.building) ? floor : `${buildingText(room.building, t)}, ${floor.toLowerCase()}`;
}

/** What already takes the room during [start, end), both "HH:MM". */
export function busyDuring(busy: BusyInterval[] | undefined, start: string, end: string): BusyInterval[] {
  const from = minutesOf(start), to = minutesOf(end);
  return (busy ?? []).filter((b) => from < minutesOf(b.ends_at) && to > minutesOf(b.starts_at));
}
