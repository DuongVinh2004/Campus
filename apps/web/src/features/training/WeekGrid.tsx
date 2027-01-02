"use client";

// The week timetable grid (plan section 7, item 4): rows are the periods of the term's period set, columns the days of
// the week. role="grid" with one focusable cell at a time: arrow keys move, Home/End jump within a row, Enter or Space
// picks the cell. A meeting is one block drawn over all its periods; two at the same time stand side by side. Every cell
// it covers still says its name to a screen reader. The colour of a block follows its worst finding (red BLOCK, amber
// WARN) and the rule is named in the block, so colour is never the only signal.
import React, { useCallback, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { AlertTriangle, Ban } from "lucide-react";
import { WEEKDAY_LABEL, findingLabel, hasBasis, type Period, type TrainingFinding } from "@/lib/training-api";

export interface GridEntry {
  id: string;
  weekday: number;
  period_from: number;
  period_to: number;
  title: string;
  /** One line under the title, or several. */
  subtitle?: string | string[];
  findings?: TrainingFinding[];
  /** Highlight (a section being tried in the registration preview). */
  candidate?: boolean;
}

export interface WeekGridProps {
  label: string;
  periods: Period[];
  entries: GridEntry[];
  /** Weekday -> note, for days off of the shown week. */
  daysOff?: Record<number, string>;
  /** ISO dates of the shown week, Monday first. */
  dates?: string[];
  days?: number;
  selected?: { weekday: number; period: number } | null;
  onSelect?: (weekday: number, period: number, entries: GridEntry[]) => void;
}

function level(entries: GridEntry[]): "BLOCK" | "WARN" | null {
  const all = entries.flatMap(e => e.findings ?? []);
  return all.some(f => f.level === "BLOCK") ? "BLOCK" : all.some(f => f.level === "WARN") ? "WARN" : null;
}

/** What a cell holds, for a screen reader: every class with its room and lecturer, then the rules it breaks. */
function spoken(entries: GridEntry[]): string {
  if (!entries.length) return "trống";
  const classes = entries.map(e => [e.title, ...[e.subtitle ?? []].flat()].join(", ")).join(entries.some(e => e.subtitle) ? "; " : ", ");
  const worst = level(entries);
  if (!worst) return classes;
  const rules = [...new Set(entries.flatMap(e => e.findings ?? []).map(f => findingLabel(f.code)))].join(", ");
  return `${classes}, ${worst === "BLOCK" ? "có lỗi phải sửa" : "có điều nên xem lại"}: ${rules}`;
}

const hm = (value: string) => value.slice(0, 5);
const minutes = (value: string) => Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5));

/** A teaching period lasts 40-50 minutes; a set whose every slot runs 90 minutes or more is a set of sessions ("ca"). */
export function periodUnit(periods: { starts?: string; ends?: string }[]): "Tiết" | "Ca" {
  const lengths = periods.filter(p => p.starts && p.ends).map(p => minutes(p.ends!) - minutes(p.starts!));
  return lengths.length > 0 && lengths.every(n => n >= 90) ? "Ca" : "Tiết";
}

/** Which of the side-by-side lanes a block stands in, and how many lanes its group of overlapping blocks needs. */
export function lanesOf(entries: GridEntry[]): Map<string, { lane: number; of: number }> {
  const lanes = new Map<string, { lane: number; of: number }>();
  for (const weekday of new Set(entries.map(e => e.weekday))) {
    let group: GridEntry[] = [];
    let ends: number[] = [];
    const close = () => { for (const entry of group) lanes.get(entry.id)!.of = ends.length; group = []; ends = []; };
    const day = entries.filter(e => e.weekday === weekday).sort((a, b) => a.period_from - b.period_from || b.period_to - a.period_to);
    for (const entry of day) {
      if (ends.length && ends.every(end => end < entry.period_from)) close();
      const free = ends.findIndex(end => end < entry.period_from);
      const lane = free === -1 ? ends.length : free;
      ends[lane] = entry.period_to;
      lanes.set(entry.id, { lane, of: 1 });
      group.push(entry);
    }
    close();
  }
  return lanes;
}

export function WeekGrid({ label, periods, entries, daysOff = {}, dates, days = 7, selected = null, onSelect }: WeekGridProps) {
  const [focus, setFocus] = useState<{ row: number; col: number }>({ row: 0, col: 0 });
  const cells = useRef<Map<string, HTMLTableCellElement>>(new Map());
  const rows = periods.length;
  const unit = periodUnit(periods);
  const lanes = useMemo(() => lanesOf(entries), [entries]);

  const at = useCallback((weekday: number, period: number) =>
    entries.filter(e => e.weekday === weekday && e.period_from <= period && period <= e.period_to), [entries]);

  const move = (row: number, col: number) => {
    const next = { row: Math.max(0, Math.min(rows - 1, row)), col: Math.max(0, Math.min(days - 1, col)) };
    setFocus(next);
    cells.current.get(`${next.row}:${next.col}`)?.focus();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTableCellElement>, row: number, col: number) => {
    const keys: Record<string, () => void> = {
      ArrowUp: () => move(row - 1, col), ArrowDown: () => move(row + 1, col),
      ArrowLeft: () => move(row, col - 1), ArrowRight: () => move(row, col + 1),
      Home: () => move(row, 0), End: () => move(row, days - 1),
      Enter: () => onSelect?.(col, periods[row].no, at(col, periods[row].no)),
      " ": () => onSelect?.(col, periods[row].no, at(col, periods[row].no)),
    };
    const action = keys[event.key];
    if (action) { event.preventDefault(); action(); }
  };

  if (!rows) return <p className="campus-note">Học kỳ chưa có bộ tiết nên chưa vẽ được thời khóa biểu.</p>;

  return (
    <div className="wg-scroll">
      <table role="grid" aria-label={label} className="wg" data-unit={unit === "Ca" ? "session" : "period"} data-pick={onSelect ? "" : undefined}
        style={{ "--days": days } as CSSProperties}>
        <thead>
          <tr role="row">
            <th role="columnheader" scope="col">{unit}</th>
            {Array.from({ length: days }, (_, col) => (
              <th role="columnheader" scope="col" key={col} data-off={daysOff[col] ? "" : undefined}>
                {WEEKDAY_LABEL[col]}{dates?.[col] && " "}{dates?.[col] && <small>{dates[col].slice(8, 10)}/{dates[col].slice(5, 7)}</small>}
                {daysOff[col] && <span>Nghỉ: {daysOff[col]}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {periods.map((period, row) => (
            <tr role="row" key={period.no}>
              <th role="rowheader" scope="row">
                <strong>{unit} {period.no}</strong>{period.starts && " "}{period.starts && <span>{hm(period.starts)} – {hm(period.ends)}</span>}
              </th>
              {Array.from({ length: days }, (_, col) => {
                const here = at(col, period.no);
                const worst = level(here);
                return (
                  <td key={col} role="gridcell" data-level={worst ?? undefined} data-testid={`cell-${col}-${period.no}`}
                    data-off={daysOff[col] ? "" : undefined} data-busy={here.length ? "" : undefined}
                    aria-selected={selected?.weekday === col && selected?.period === period.no}
                    aria-label={`${WEEKDAY_LABEL[col]}, ${unit.toLowerCase()} ${period.no}: ${spoken(here)}`}
                    tabIndex={focus.row === row && focus.col === col ? 0 : -1}
                    ref={node => { if (node) cells.current.set(`${row}:${col}`, node); else cells.current.delete(`${row}:${col}`); }}
                    onFocus={() => setFocus({ row, col })}
                    onClick={() => { setFocus({ row, col }); onSelect?.(col, period.no, here); }}
                    onKeyDown={event => onKeyDown(event, row, col)}>
                    {here.filter(entry => Math.max(entry.period_from, periods[0].no) === period.no).map(entry => {
                      const own = level([entry]);
                      const { lane, of } = lanes.get(entry.id) ?? { lane: 0, of: 1 };
                      return (
                        <span key={entry.id} className="wg-entry" data-level={own ?? undefined} data-candidate={entry.candidate || undefined}
                          style={{ "--span": Math.min(entry.period_to, periods[rows - 1].no) - period.no + 1, "--lane": lane, "--of": of } as CSSProperties}>
                          <strong>{entry.title}</strong>
                          {[entry.subtitle ?? []].flat().map(line => <span key={line}>{line}</span>)}
                          {(entry.findings ?? []).map((f, index) => {
                            const Mark = f.level === "BLOCK" ? Ban : AlertTriangle;
                            return <em key={`${f.code}-${index}`} data-level={f.level} title={`${f.message}${hasBasis(f.basis) ? ` Căn cứ: ${f.basis}` : ""}`}><Mark size={14} aria-hidden="true" />{findingLabel(f.code)}</em>;
                          })}
                        </span>
                      );
                    })}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
