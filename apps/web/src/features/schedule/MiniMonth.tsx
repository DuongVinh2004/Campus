"use client";

import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { scheduleApi, type ScheduleItem } from "@/lib/campus-ops-api";
import { vnMondayEpoch } from "@/lib/exam-season";
import { useLanguage, type MessageKey } from "@/lib/i18n";

const VN_OFFSET_MS = 7 * 60 * 60 * 1000;
const DAY_MS = 86_400_000;
const DAYS: MessageKey[] = ["week.mon", "week.tue", "week.wed", "week.thu", "week.fri", "week.sat", "week.sun"];
const dayKey = (epoch: number) => new Date(epoch + VN_OFFSET_MS).toISOString().slice(0, 10);
const monthOf = (epoch: number) => { const at = new Date(epoch + VN_OFFSET_MS); return { year: at.getUTCFullYear(), month: at.getUTCMonth() }; };

/**
 * A month beside the week: which days hold something, which week is open, one press to go there. It is only drawn where there is
 * room (desktop.css), and asks for its month only when it is drawn.
 */
export function MiniMonth({ monday, today, version, onPick }: {
  /** 00:00 Monday (Vietnam) of the week on screen. */
  monday: number;
  today: string;
  /** Changes when an entry was added, changed or removed. */
  version: unknown;
  onPick: (day: string) => void;
}) {
  const { t } = useLanguage();
  const root = useRef<HTMLElement>(null);
  const [drawn, setDrawn] = useState(false);
  // The week belongs to the month that holds its Thursday.
  const [{ year, month }, setMonth] = useState(() => monthOf(monday + 3 * DAY_MS));
  const [kinds, setKinds] = useState<Record<string, ScheduleItem["kind"][]>>({});
  const [focus, setFocus] = useState<string | null>(null);
  const moved = useRef(false);

  useEffect(() => { setMonth(monthOf(monday + 3 * DAY_MS)); setFocus(null); }, [monday]);
  useEffect(() => {
    if (typeof ResizeObserver === "undefined" || !root.current) return;
    const watcher = new ResizeObserver(() => setDrawn(!!root.current?.offsetParent));
    watcher.observe(root.current);
    return () => watcher.disconnect();
  }, []);

  const first = vnMondayEpoch(Date.UTC(year, month, 1) - VN_OFFSET_MS);
  const weeks = Math.ceil((Date.UTC(year, month + 1, 1) - VN_OFFSET_MS - first) / (7 * DAY_MS));
  useEffect(() => {
    if (!drawn) return;
    let live = true;
    scheduleApi.list(new Date(first).toISOString(), new Date(first + weeks * 7 * DAY_MS).toISOString()).then(({ items }) => {
      if (!live) return;
      const found: Record<string, ScheduleItem["kind"][]> = {};
      for (const item of items ?? []) {
        const list = found[dayKey(new Date(item.starts_at).getTime())] ??= [];
        if (!list.includes(item.kind)) list.push(item.kind);
      }
      setKinds(found);
    }).catch(() => undefined); // without the dots it is still a calendar
    return () => { live = false; };
  }, [drawn, first, weeks, version]);

  const step = (by: number) => { setMonth(at => { const next = new Date(Date.UTC(at.year, at.month + by, 1)); return { year: next.getUTCFullYear(), month: next.getUTCMonth() }; }); setFocus(null); };
  const days = Array.from({ length: weeks * 7 }, (_, i) => first + i * DAY_MS);
  const inMonth = (epoch: number) => monthOf(epoch).month === month;
  // One tab stop: the day the arrows are on, else the week on screen, else the first of the month.
  const stop = focus ?? dayKey(days.find(day => day === monday) ?? days.find(inMonth)!);
  useEffect(() => { if (moved.current) { moved.current = false; root.current?.querySelector<HTMLElement>(`[data-day="${stop}"]`)?.focus(); } }, [stop]);

  const onKey = (event: React.KeyboardEvent, epoch: number) => {
    const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
    if (!by) return;
    event.preventDefault();
    const next = epoch + by * DAY_MS;
    if (next < days[0] || next > days[days.length - 1]) return;
    moved.current = true; setFocus(dayKey(next));
  };

  return (
    <section ref={root} className="campus-panel month" aria-label={t("month.title")}>
      <header>
        <h2 aria-live="polite">{t("month.name", { month: month + 1, year })}</h2>
        <IconButton label={t("month.back")} icon={<ChevronLeft size={19} />} onClick={() => step(-1)} />
        <IconButton label={t("month.next")} icon={<ChevronRight size={19} />} onClick={() => step(1)} />
      </header>
      <table role="grid" aria-label={t("month.name", { month: month + 1, year })}>
        <thead><tr>{DAYS.map(name => <th key={name} scope="col">{t(name)}</th>)}</tr></thead>
        <tbody>
          {Array.from({ length: weeks }, (_, week) => (
            <tr key={week} data-open={days[week * 7] === monday || undefined}>
              {days.slice(week * 7, week * 7 + 7).map(day => {
                const key = dayKey(day);
                const has = kinds[key] ?? [];
                return (
                  <td key={key}>
                    <button type="button" data-day={key} data-out={!inMonth(day) || undefined} tabIndex={key === stop ? 0 : -1} aria-current={key === today ? "date" : undefined}
                      aria-label={t(has.length ? "month.dayBusy" : "month.day", { date: `${key.slice(8)}/${key.slice(5, 7)}` })} onClick={() => onPick(key)} onKeyDown={event => onKey(event, day)}>
                      {Number(key.slice(8))}
                      <span aria-hidden="true">{has.map(kind => <i key={kind} data-kind={kind} />)}</span>
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
