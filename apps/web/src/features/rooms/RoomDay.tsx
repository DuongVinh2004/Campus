import React from "react";
import type { BusyInterval } from "@/lib/campus-ops-api";
import { useT, type MessageKey } from "@/lib/i18n";
import { hhmm, minutesOf } from "@/lib/vn-date";

const OPEN_MIN = 7 * 60;
const SPAN = 14 * 60; // 07:00 – 21:00
const at = (time: string) => Math.max(0, Math.min(100, ((minutesOf(time) - OPEN_MIN) / SPAN) * 100));
const TYPE_KEYS: Record<BusyInterval["type"], MessageKey> = { CLASS: "rooms2.15", EXAM: "rooms2.16", BOOKING: "rooms2.14" };

/** The hours above the day bars, so a bar can be read without a tooltip. */
export function RoomDayScale() {
  return (
    <div className="room-scale" aria-hidden="true"><div>{[7, 9, 11, 13, 15, 17, 19, 21].map((h) => <span key={h} style={{ left: `${((h - 7) / 14) * 100}%` }}>{h}h</span>)}</div></div>
  );
}

/**
 * One room's day: what already takes it, with the wanted time drawn over it. Pressing a free hour asks for that hour instead:
 * a quicker way for the mouse, the "Từ" and "Đến" fields do the same for everyone.
 */
export function RoomDay({ busy, slot, onPick }: { busy: BusyInterval[] | undefined; slot: { start: string; end: string }; onPick?: (start: string) => void }) {
  const t = useT();
  const words = busy === undefined ? t("rooms5.dayUnknown") : busy.length === 0 ? t("rooms5.dayFree")
    : `${t("rooms.14")}: ${busy.map((b) => `${hhmm(minutesOf(b.starts_at))} – ${hhmm(minutesOf(b.ends_at))} ${t(TYPE_KEYS[b.type])}`).join(", ")}`;
  return (
    <div className="room-day" role="img" aria-label={words} title={onPick && t("rooms5.pickHour")} onClick={onPick && ((event) => {
      const box = event.currentTarget.getBoundingClientRect();
      onPick(hhmm(OPEN_MIN + Math.floor(((event.clientX - box.left) / box.width) * SPAN / 30) * 30));
    })}>
      {busy?.map((b, index) => {
        const left = at(b.starts_at), width = at(b.ends_at) - left;
        return width > 0 && <i key={index} data-type={b.type} title={`${hhmm(minutesOf(b.starts_at))} – ${hhmm(minutesOf(b.ends_at))} · ${b.label}`} style={{ left: `${left}%`, width: `${width}%` }} />;
      })}
      <b style={{ left: `${at(slot.start)}%`, width: `${at(slot.end) - at(slot.start)}%` }} />
    </div>
  );
}
