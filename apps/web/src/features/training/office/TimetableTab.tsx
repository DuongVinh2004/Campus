"use client";

// Tab 5 (plan item 4): one week of the term as a grid, by room, lecturer, class or course. Rows are the periods of the
// term's period set. Picking a cell opens the side panel: the meetings there with their findings, and (before the term
// is finalized) a form to add a meeting: section, periods, the weeks it runs, then a room among those of the right kind
// and size, free ones first. After the term is finalized the same panel offers "Điều chỉnh buổi": pick the weeks, change
// room or time or cancel, with a reason. Findings show on the cells: red = BLOCK, amber = WARN, with the clause. The rows
// are the periods the API sends with the grid; days off come from GET /terms/{id}/days-off.
import React, { useEffect, useMemo, useState } from "react";
import {
  GRID_BY_LABEL, MEETING_KIND_LABEL, ROOM_KIND_LABEL, WEEKDAY_LABEL, hhmm, spanPeriods, termWeeks, trainingApi,
  type DayOff, type FreeRoom, type GridBy, type GridItem, type MeetingKind, type OutboxResult, type Period, type TrainingFinding, type TrainingGrid,
  type TrainingSection, type TrainingTerm,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { FindingList, Loading, LoadError, NOTE_MIN, OutboxNote, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { WeekGrid, type GridEntry } from "../WeekGrid";

export interface PlacedItem extends GridItem { from: number; to: number; meetingId?: string; found: TrainingFinding[] }

/** Puts the grid items of one group on the period rows and joins the findings the grid carries (by meeting or section). */
export function placeItems(grid: TrainingGrid, key: string, periods: Period[], sections: TrainingSection[]): PlacedItem[] {
  const group = grid.groups.find(g => g.key === key);
  const loose = grid.findings ?? [];
  return (group?.items ?? []).flatMap(item => {
    const span = item.period_from && item.period_to ? [item.period_from, item.period_to] as const
      : spanPeriods(periods, hhmm(item.starts_at), hhmm(item.ends_at));
    if (!span) return [];
    const meeting = item.meeting_id ?? (sections.find(s => s.id === item.section_id)?.meetings ?? [])
      .find(m => m.weekday === item.weekday && m.period_from <= span[1] && span[0] <= m.period_to)?.id;
    // The cell's own findings come with the grid; the term-level list adds what names the meeting or the section.
    const seen = new Set<string>();
    const found = [...(item.findings ?? []), ...loose.filter(f => f.ref && (f.ref === meeting || f.ref === item.meeting_key || f.ref === item.section_id))]
      .filter(f => { const k = `${f.code}|${f.ref ?? ""}|${f.message}`; if (seen.has(k)) return false; seen.add(k); return true; });
    return [{ ...item, from: span[0], to: span[1], meetingId: meeting, found }];
  });
}

export function toEntries(placed: PlacedItem[]): GridEntry[] {
  return placed.map((p, index) => ({
    id: `${p.meetingId ?? p.section_id}-${index}`, weekday: p.weekday, period_from: p.from, period_to: p.to,
    title: `${p.course_code} ${p.section_code}`, subtitle: [p.room_code, p.lecturer_name, MEETING_KIND_LABEL[p.kind]].filter(Boolean).join(" · "),
    findings: p.found,
  }));
}

/** The weeks of the term where `weekday` (0 = Thứ 2, as in the grid and the days-off API) is a day off, by week number. */
export function offWeeks(items: DayOff[] | undefined, weekday: number): Map<number, DayOff> {
  return new Map((items ?? []).filter(d => d.weekday === weekday).map(d => [d.week, d] as const));
}

/** The weeks a refused ON_DAY_OFF finding names ("bỏ tuần N khỏi danh sách tuần"). */
export function weeksOfDayOffFindings(findings: TrainingFinding[]): number[] {
  const weeks = findings.filter(f => f.code === "ON_DAY_OFF" && f.level === "BLOCK")
    .flatMap(f => { const m = /bỏ tuần (\d+)/i.exec(f.message); return m ? [Number(m[1])] : []; });
  return [...new Set(weeks)].sort((a, b) => a - b);
}

/** ON_DAY_OFF is a BLOCK: the form suggests leaving those weeks out (plan §4) instead of letting the user hit the refusal. */
function DayOffWeeks({ off, candidates, refused, onDrop }: { off: Map<number, DayOff>; candidates: number[]; refused: number[]; onDrop: (weeks: number[]) => void }) {
  const listed = candidates.filter(w => off.has(w));
  if (!listed.length && !refused.length) return null;
  return (
    <div className="text-xs text-amber-800 dark:text-amber-200" data-testid="off-weeks">
      <ul>{listed.map(w => { const d = off.get(w)!; return <li key={w}>Bỏ tuần {w} (ngày {d.date.slice(8, 10)}/{d.date.slice(5, 7)} – {d.name})</li>; })}</ul>
      {refused.length > 0 && <button type="button" className="fluent-btn-secondary" onClick={() => onDrop(refused)}>Bỏ các tuần nghỉ</button>}
    </div>
  );
}

export function TimetableTab({ term, year }: OfficeContext) {
  const weeks = term ? termWeeks(term, year?.week1_monday) : null;
  const [by, setBy] = useState<GridBy>("room");
  const [key, setKey] = useState("");
  const [week, setWeek] = useState<number | null>(null);
  const [picked, setPicked] = useState<{ weekday: number; period: number } | null>(null);
  // Kept here, not in the side panel: the grid reloads after a change and the panel unmounts while it loads.
  const [changed, setChanged] = useState<OutboxResult | null>(null);
  const termId = term?.id;
  useEffect(() => { setChanged(null); }, [termId]);
  const shown = week ?? weeks?.first ?? 1;
  const grid = useLoad(term ? `grid:${term.id}:${by}:${shown}` : null, () => trainingApi.grid(term!.id, by, shown));
  const sections = useLoad(term ? `sections:${term.id}:grid` : null, () => trainingApi.sections(term!.id));
  const off = useLoad(term ? `days-off:${term.id}` : null, () => trainingApi.daysOff(term!.id));

  if (!term || !weeks) return <NeedTerm term={term} />;
  const data = grid.data;
  const periods = data?.periods ?? [];
  const keys = (data?.groups ?? []).map(g => g.key);
  const current = keys.includes(key) ? key : keys[0] ?? "";
  const placed = data ? placeItems(data, current, periods, sections.data ?? []) : [];
  const daysOff: Record<number, string> = {};
  (data?.days ?? []).forEach((day, weekday) => { const note = term.day_notes?.[day]; if (note) daysOff[weekday] = note; });
  (off.data?.items ?? []).filter(d => d.week === shown).forEach(d => { daysOff[d.weekday] = d.name; });
  const here = picked ? placed.filter(p => p.weekday === picked.weekday && p.from <= picked.period && picked.period <= p.to) : [];
  const allWeeks = [...weeks.teaching, ...weeks.exam];
  const examWeek = weeks.exam.includes(shown);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-sm">Xem theo<select value={by} onChange={e => { setBy(e.target.value as GridBy); setKey(""); setPicked(null); }}>
          {(Object.keys(GRID_BY_LABEL) as GridBy[]).map(b => <option key={b} value={b}>{GRID_BY_LABEL[b]}</option>)}</select></label>
        <label className="text-sm">{GRID_BY_LABEL[by]}<select value={current} onChange={e => { setKey(e.target.value); setPicked(null); }} disabled={!keys.length}>
          {!keys.length && <option value="">—</option>}
          {keys.map(k => <option key={k} value={k}>{k}</option>)}</select></label>
        <label className="text-sm">Tuần<select value={shown} onChange={e => { setWeek(Number(e.target.value)); setPicked(null); }}>
          {allWeeks.map(w => <option key={w} value={w}>Tuần {w}{weeks.exam.includes(w) ? " (thi)" : ""}</option>)}</select></label>
        <span className="text-xs text-[var(--text-secondary)]">Số tuần đánh theo năm học; tuần học {weeks.teaching[0]}–{weeks.teaching[weeks.teaching.length - 1]}.
          {data?.days?.length ? ` Từ ${data.days[0].split("-").reverse().join("/")}.` : ""}</span>
      </div>
      {changed && <OutboxNote outbox={changed} what="Điều chỉnh" />}
      {grid.loading ? <Loading label="Đang tải thời khóa biểu…" /> : grid.error ? <LoadError message={grid.error} onRetry={grid.reload} /> : data && (
        <div className="grid gap-3 lg:grid-cols-[1fr_340px]">
          <div className="space-y-2">
            {placed.length === 0 && <p className="text-sm" data-testid="empty">{keys.length ? `Tuần ${shown} chưa có buổi nào của ${current}.` : `Tuần ${shown} chưa có buổi học nào.`} Chọn một ô để thêm buổi.</p>}
            <WeekGrid label={`Thời khóa biểu tuần ${shown} theo ${GRID_BY_LABEL[by].toLowerCase()}${current ? ` ${current}` : ""}`} periods={periods}
              entries={toEntries(placed)} daysOff={daysOff} selected={picked}
              onSelect={(weekday, period) => setPicked({ weekday, period })} />
            {term.period_set === "HUCE_15" && <p className="text-xs">Tiết 3 và tiết 9 dài 40 phút, tiết 11 dài 45 phút (Sổ tay sinh viên HUCE 2026–2027, tr. 30).</p>}
          </div>
          <aside className="campus-card space-y-2" aria-label="Chi tiết ô đã chọn">
            {!picked ? <p className="text-sm">Chọn một ô trên lưới (bấm chuột, hoặc phím mũi tên rồi Enter).</p> : (
              <>
                <h3 className="text-sm font-semibold">{WEEKDAY_LABEL[picked.weekday]}, tiết {picked.period}{daysOff[picked.weekday] ? ` (nghỉ: ${daysOff[picked.weekday]})` : ""}</h3>
                {here.map((item, index) => <MeetingDetail key={`${item.section_id}-${index}`} item={item} term={term} shownWeek={shown} periods={periods}
                  sections={sections.data ?? []} daysOff={off.data?.items} onDone={result => { if (result) setChanged(result); grid.reload(); sections.reload(); }} />)}
                {term.status === "FINALIZED" ? <p className="text-sm">Học kỳ đã chốt: sửa từng buổi bằng “Điều chỉnh buổi” ở mỗi buổi bên trên (Điều 6.6).</p>
                  : examWeek ? <p className="text-sm">Tuần thi không xếp buổi học; xếp lịch thi ở thẻ Lịch thi.</p>
                  : <AddMeeting term={term} sections={sections.data ?? []} sectionsLoading={sections.loading} weekday={picked.weekday} period={picked.period}
                      periods={periods} teachingWeeks={weeks.teaching} daysOff={off.data?.items} presetRoom={by === "room" ? current : undefined}
                      onDone={() => { grid.reload(); sections.reload(); }} />}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

function MeetingDetail({ item, term, shownWeek, periods, sections, daysOff, onDone }: {
  item: PlacedItem; term: TrainingTerm; shownWeek: number; periods: Period[]; sections: TrainingSection[]; daysOff?: DayOff[]; onDone: (outbox?: OutboxResult) => void;
}) {
  const write = useTrainingWrite();
  const remove = async () => {
    if (!item.meetingId) return;
    const done = await write.run(trainingApi.deleteMeeting(item.meetingId), {
      title: "Xóa buổi học?", confirmLabel: "Xóa", destructive: true,
      details: [{ label: "Lớp", value: `${item.course_code} ${item.section_code}` }, { label: "Giờ", value: `${WEEKDAY_LABEL[item.weekday]} tiết ${item.from}–${item.to}` }],
    });
    if (done) onDone();
  };
  return (
    <div className="space-y-1 border-t pt-2 text-sm" data-testid="cell-meeting">
      <p><strong>{item.course_code} {item.section_code}</strong> · {item.course_name}<br />
        {hhmm(item.starts_at)}–{hhmm(item.ends_at)} (tiết {item.from}–{item.to}) · phòng {item.room_code} · {item.lecturer_name ?? "chưa có giảng viên"} · {MEETING_KIND_LABEL[item.kind]}</p>
      <FindingList findings={item.found} title="Phát hiện của buổi này" />
      <WriteOutcome error={write.error} findings={write.findings} />
      {term.status !== "FINALIZED" && item.meetingId && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={remove}>Xóa buổi (mọi tuần)</button>}
      {term.status === "FINALIZED" && item.meetingId && (
        <ChangeMeeting item={item} term={term} shownWeek={shownWeek} periods={periods}
          plannedWeeks={sections.find(s => s.id === item.section_id)?.meetings?.find(m => m.id === item.meetingId)?.weeks ?? [shownWeek]} daysOff={daysOff} onDone={onDone} />
      )}
    </div>
  );
}

function AddMeeting({ term, sections, sectionsLoading, weekday, period, periods, teachingWeeks: termWeeks, daysOff, presetRoom, onDone }: {
  term: TrainingTerm; sections: TrainingSection[]; sectionsLoading: boolean; weekday: number; period: number; periods: Period[];
  teachingWeeks: number[]; daysOff?: DayOff[]; presetRoom?: string; onDone: () => void;
}) {
  const write = useTrainingWrite();
  const off = offWeeks(daysOff, weekday);
  const teachingWeeks = termWeeks.filter(w => !off.has(w));
  const maxPeriod = periods.length ? periods[periods.length - 1].no : period;
  const [form, setForm] = useState({ section_id: "", code: "", period_to: Math.min(maxPeriod, period + 2), kind: "LT" as MeetingKind });
  const [picked, setWeeks] = useState<number[]>(termWeeks);
  const weeks = picked.filter(w => !off.has(w));
  const [rooms, setRooms] = useState<FreeRoom[] | null>(null);
  const [room, setRoom] = useState(presetRoom ?? "");
  const [roomError, setRoomError] = useState<string | null>(null);
  const open = useMemo(() => sections.filter(s => s.status !== "CANCELLED"), [sections]);
  const section = open.find(s => s.id === form.section_id);
  const nextCode = (s: TrainingSection | undefined) => `B${(s?.meetings?.length ?? 0) + 1}`;

  const suggest = async () => {
    setRoomError(null); setRooms(null);
    try {
      setRooms(await trainingApi.freeRooms({ term: term.id, weekday, from: period, to: form.period_to, kind: form.kind === "TN" ? "lab" : undefined,
        capacity: section?.capacity, weeks }));
    } catch { setRoomError("Không tải được danh sách phòng."); }
  };
  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!section || !room) return;
    const body = { code: form.code.trim() || nextCode(section), weekday, period_from: period, period_to: form.period_to, room_code: room, weeks, kind: form.kind };
    const done = await write.run(trainingApi.createMeeting(section.id, body), {
      title: "Thêm buổi học?", confirmLabel: "Thêm buổi",
      details: [{ label: "Lớp", value: `${section.course_code} ${section.section_code}` }, { label: "Giờ", value: `${WEEKDAY_LABEL[weekday]} tiết ${period}–${form.period_to}` },
        { label: "Phòng", value: room }, { label: "Các tuần", value: weeks.join(", ") }],
    });
    if (done) onDone();
  };
  const toggle = (w: number) => setWeeks(list => list.includes(w) ? list.filter(x => x !== w) : [...list, w].sort((a, b) => a - b));

  return (
    <form className="space-y-2 border-t pt-2 text-sm" onSubmit={add} aria-label="Thêm buổi học">
      <h4 className="font-semibold">Thêm buổi từ tiết {period}</h4>
      <WriteOutcome error={write.error} findings={write.findings} />
      {sectionsLoading ? <Loading inline label="Đang tải lớp…" /> : (
        <label className="block">Lớp học phần<select required value={form.section_id} onChange={e => setForm({ ...form, section_id: e.target.value, code: "" })}>
          <option value="">Chọn lớp</option>
          {open.map(s => <option key={s.id} value={s.id}>{s.course_code} {s.section_code} ({s.capacity} chỗ)</option>)}
        </select></label>
      )}
      <div className="flex flex-wrap gap-2">
        <label>Mã buổi<input value={form.code} placeholder={nextCode(section)} className="w-16" onChange={e => setForm({ ...form, code: e.target.value })} /></label>
        <label>Đến tiết<input type="number" min={period} max={maxPeriod} value={form.period_to} className="w-16"
          onChange={e => setForm({ ...form, period_to: Math.max(period, Math.min(maxPeriod, Number(e.target.value) || period)) })} /></label>
        <label>Loại<select value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value as MeetingKind })}>
          {(Object.keys(MEETING_KIND_LABEL) as MeetingKind[]).map(k => <option key={k} value={k}>{MEETING_KIND_LABEL[k]}</option>)}</select></label>
      </div>
      <fieldset>
        <legend>Các tuần học (số tuần trong năm)</legend>
        <DayOffWeeks off={off} candidates={termWeeks} refused={weeksOfDayOffFindings(write.findings)}
          onDrop={drop => { setWeeks(list => list.filter(w => !drop.includes(w))); write.clear(); }} />
        <div className="mb-1 flex gap-1">
          <button type="button" className="fluent-btn-secondary" onClick={() => setWeeks(teachingWeeks)}>Tất cả</button>
          <button type="button" className="fluent-btn-secondary" onClick={() => setWeeks(teachingWeeks.filter((_, i) => i % 2 === 0))}>Tuần lẻ của kỳ</button>
          <button type="button" className="fluent-btn-secondary" onClick={() => setWeeks(teachingWeeks.filter((_, i) => i % 2 === 1))}>Tuần chẵn của kỳ</button>
        </div>
        <div className="flex flex-wrap gap-1">{teachingWeeks.map(w => (
          <label key={w} className="inline-flex items-center gap-0.5"><input type="checkbox" checked={weeks.includes(w)} onChange={() => toggle(w)} />{w}</label>
        ))}</div>
      </fieldset>
      <button type="button" className="fluent-btn-secondary" disabled={!section} onClick={suggest}>Gợi ý phòng</button>
      {roomError && <p role="alert">{roomError}</p>}
      {rooms && (rooms.length === 0 ? <p data-testid="empty">Không có phòng đúng loại và đủ chỗ.</p> : (
        <ul aria-label="Phòng gợi ý" className="max-h-56 space-y-1 overflow-y-auto">{rooms.map(r => (
          <li key={r.room_code}><label className="inline-flex items-center gap-1"><input type="radio" name="room" checked={room === r.room_code} onChange={() => setRoom(r.room_code)} />
            {r.room_code} · {r.capacity} chỗ · {ROOM_KIND_LABEL[r.kind] ?? r.kind} · {r.free ? <span className="text-green-700 dark:text-green-300">trống cả kỳ</span>
              : <span className="text-amber-700 dark:text-amber-300">bận tuần {r.busy_weeks.join(", ")}</span>}</label></li>
        ))}</ul>
      ))}
      <label className="block">Phòng<input required value={room} onChange={e => setRoom(e.target.value.toUpperCase())} className="w-28" /></label>
      <button type="submit" className="fluent-btn-primary" disabled={write.busy || !section || !room || !weeks.length}>Thêm buổi</button>
    </form>
  );
}

type ChangeMode = "MOVE" | "CANCEL" | "RESTORE";

/** "Điều chỉnh buổi" (action `meeting.change`, Điều 6.6): for the chosen weeks only, change room or time, cancel, or restore a cancelled session. */
function ChangeMeeting({ item, term, shownWeek, periods, plannedWeeks: planned, daysOff, onDone }: {
  item: PlacedItem; term: TrainingTerm; shownWeek: number; periods: Period[]; plannedWeeks: number[]; daysOff?: DayOff[]; onDone: (outbox?: OutboxResult) => void;
}) {
  const write = useTrainingWrite();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<ChangeMode>("MOVE");
  const [picked, setWeeks] = useState<number[]>(planned.includes(shownWeek) ? [shownWeek] : planned.slice(0, 1));
  const [weekday, setWeekday] = useState(item.weekday);
  const [from, setFrom] = useState(item.from);
  const [to, setTo] = useState(item.to);
  const [room, setRoom] = useState(item.room_code);
  const [reason, setReason] = useState("");
  const [rooms, setRooms] = useState<FreeRoom[] | null>(null);
  const [roomError, setRoomError] = useState<string | null>(null);
  const maxPeriod = periods.length ? periods[periods.length - 1].no : item.to;
  // Only a move puts the meeting on `weekday`; cancelling or restoring keeps the planned day.
  const off = mode === "MOVE" ? offWeeks(daysOff, weekday) : new Map<number, DayOff>();
  const plannedWeeks = planned.filter(w => !off.has(w));
  const weeks = picked.filter(w => !off.has(w));
  const toggle = (w: number) => setWeeks(list => list.includes(w) ? list.filter(x => x !== w) : [...list, w].sort((a, b) => a - b));

  const moved = { weekday: weekday !== item.weekday, time: from !== item.from || to !== item.to, room: room.trim() !== "" && room.trim() !== item.room_code };
  const changes = {
    ...(moved.weekday ? { weekday } : {}), ...(moved.time ? { period_from: from, period_to: to } : {}),
    ...(moved.room ? { room_code: room.trim() } : {}),
  };
  const valid = weeks.length > 0 && weeks.length <= 20 && reason.trim().length >= NOTE_MIN && (mode !== "MOVE" || Object.keys(changes).length > 0) && from <= to;

  const suggest = async () => {
    setRoomError(null); setRooms(null);
    try { setRooms(await trainingApi.freeRooms({ term: term.id, weekday, from, to, weeks: weeks.filter(w => plannedWeeks.includes(w)) })); }
    catch { setRoomError("Không tải được danh sách phòng."); }
  };
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid || !item.meetingId) return;
    const body = { weeks, reason: reason.trim(), ...(mode === "CANCEL" ? { cancel: true } : mode === "RESTORE" ? { cancel: false } : changes) };
    const label = mode === "CANCEL" ? "Hủy buổi" : mode === "RESTORE" ? "Khôi phục buổi" : "Điều chỉnh buổi";
    const done = await write.run(trainingApi.changeMeeting(item.meetingId, body), {
      title: `${label} của lớp ${item.course_code} ${item.section_code}?`, confirmLabel: label, destructive: mode === "CANCEL",
      description: "Sinh viên và giảng viên của lớp được báo về thay đổi này.",
      details: [{ label: "Các tuần", value: weeks.join(", ") }, { label: "Lý do", value: reason.trim() }],
    });
    if (done) { setOpen(false); setReason(""); onDone(done.outbox ?? { deferred: true }); }
  };

  return (
    <div className="space-y-1">
      {!open ? <button type="button" className="fluent-btn-secondary" onClick={() => setOpen(true)}>Điều chỉnh buổi</button> : (
        <form className="space-y-2 border-t pt-2" onSubmit={submit} aria-label="Điều chỉnh buổi">
          <h4 className="font-semibold">Điều chỉnh buổi {item.course_code} {item.section_code}</h4>
          <WriteOutcome error={write.error} findings={write.findings} />
          <fieldset className="flex flex-wrap gap-3"><legend>Việc cần làm</legend>
            {([["MOVE", "Đổi phòng hoặc giờ"], ["CANCEL", "Hủy buổi"], ["RESTORE", "Khôi phục buổi đã hủy"]] as const).map(([value, text]) => (
              <label key={value} className="inline-flex items-center gap-1"><input type="radio" name={`mode-${item.meetingId}`} checked={mode === value} onChange={() => setMode(value)} />{text}</label>
            ))}
          </fieldset>
          <fieldset><legend>Các tuần cần điều chỉnh (tối đa 20)</legend>
            <DayOffWeeks off={off} candidates={planned} refused={weeksOfDayOffFindings(write.findings)}
              onDrop={drop => { setWeeks(list => list.filter(w => !drop.includes(w))); write.clear(); }} />
            <div className="flex flex-wrap gap-1">{plannedWeeks.map(w => (
              <label key={w} className="inline-flex items-center gap-0.5"><input type="checkbox" checked={weeks.includes(w)} onChange={() => toggle(w)} />{w}</label>
            ))}</div>
          </fieldset>
          {mode === "MOVE" && (
            <div className="space-y-2">
              <div className="flex flex-wrap gap-2">
                <label>Thứ<select value={weekday} onChange={e => setWeekday(Number(e.target.value))}>
                  {WEEKDAY_LABEL.map((label, index) => <option key={label} value={index}>{label}</option>)}</select></label>
                <label>Từ tiết<input type="number" min={1} max={maxPeriod} value={from} className="w-16" onChange={e => setFrom(Math.max(1, Math.min(maxPeriod, Number(e.target.value) || 1)))} /></label>
                <label>Đến tiết<input type="number" min={1} max={maxPeriod} value={to} className="w-16" onChange={e => setTo(Math.max(1, Math.min(maxPeriod, Number(e.target.value) || 1)))} /></label>
              </div>
              <button type="button" className="fluent-btn-secondary" disabled={!weeks.length || from > to} onClick={suggest}>Gợi ý phòng</button>
              {roomError && <p role="alert">{roomError}</p>}
              {rooms && (rooms.length === 0 ? <p data-testid="empty">Không có phòng trống.</p> : (
                <ul aria-label="Phòng gợi ý" className="max-h-48 space-y-1 overflow-y-auto">{rooms.map(r => (
                  <li key={r.room_code}><label className="inline-flex items-center gap-1"><input type="radio" name={`room-${item.meetingId}`} checked={room === r.room_code} onChange={() => setRoom(r.room_code)} />
                    {r.room_code} · {r.capacity} chỗ · {ROOM_KIND_LABEL[r.kind] ?? r.kind} · {r.free ? "trống các tuần đã chọn" : `bận tuần ${r.busy_weeks.join(", ")}`}</label></li>
                ))}</ul>
              ))}
              <label className="block">Phòng<input value={room} onChange={e => setRoom(e.target.value.toUpperCase())} className="w-28" /></label>
            </div>
          )}
          <label className="block">Lý do (ít nhất {NOTE_MIN} ký tự)<textarea required value={reason} onChange={e => setReason(e.target.value)} rows={2} className="w-full" /></label>
          <div className="flex gap-2">
            <button type="submit" className="fluent-btn-primary" disabled={write.busy || !valid}>Xem trước và điều chỉnh</button>
            <button type="button" className="fluent-btn-secondary" onClick={() => setOpen(false)}>Đóng</button>
          </div>
        </form>
      )}
    </div>
  );
}
