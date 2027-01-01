"use client";

// Tab 5 (plan item 4): one week of the term as a grid, by room, lecturer, class or course. Rows are the periods of the
// term's period set. Picking a cell opens the side panel: the meetings there with their findings, and (before the term
// is finalized) a form to add a meeting, or to correct one in every week: section, periods, the weeks it runs, then a room
// among those of the right kind and size, free ones first. After the term is finalized the same panel offers "Điều chỉnh buổi": pick the weeks, change
// room or time or cancel, with a reason. Findings show on the blocks: red = BLOCK, amber = WARN. The rows are the periods
// the API sends with the grid; days off come from GET /terms/{id}/days-off.
import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { ChevronLeft, ChevronRight, MousePointerClick, X } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import {
  GRID_BY_LABEL, MEETING_KIND_LABEL, ROOM_KIND_LABEL, WEEKDAY_LABEL, hhmm, spanPeriods, termWeeks, trainingApi, weekOfToday,
  type DayOff, type FreeRoom, type GridBy, type GridItem, type Meeting, type MeetingKind, type OutboxResult, type Period, type TrainingFinding, type TrainingGrid,
  type TrainingSection, type TrainingTerm,
} from "@/lib/training-api";
import { useFeature } from "@/lib/features";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { changedOnly, FindingList, Loading, LoadError, NOTE_MIN, OutboxNote, sectionName, useLoad, useTrainingWrite, weekRanges, WriteOutcome } from "../shared";
import { WeekGrid, periodUnit, type GridEntry } from "../WeekGrid";
import { Field, CheckedForm } from "@/components/shared/fields";
import { Code } from "@/components/shared/Code";
import { leaveBy } from "@/components/shared/unsaved";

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

/** A block says what the chosen view does not: seen by room it leaves the room out, seen by lecturer the lecturer. */
export function toEntries(placed: PlacedItem[], by: GridBy = "room"): GridEntry[] {
  return placed.map((p, index) => ({
    id: `${p.meetingId ?? p.section_id}-${index}`, weekday: p.weekday, period_from: p.from, period_to: p.to,
    title: sectionName(p),
    subtitle: [p.cancelled && "Nghỉ (đã hủy)", by !== "course" && p.course_name, by !== "room" && p.room_code, by !== "lecturer" && (p.lecturer_name || "chưa có giảng viên"), p.kind !== "LT" && MEETING_KIND_LABEL[p.kind]].filter((line): line is string => !!line),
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
    <div className="tr-off" data-testid="off-weeks">
      {listed.map(w => { const d = off.get(w)!; return <p key={w}>Bỏ tuần {w} (ngày {d.date.slice(8, 10)}/{d.date.slice(5, 7)} là {d.name}).</p>; })}
      {refused.length > 0 && <button type="button" className="fluent-btn-secondary" onClick={() => onDrop(refused)}>Bỏ các tuần nghỉ</button>}
    </div>
  );
}

function WeekPicker({ weeks, picked, onToggle }: { weeks: number[]; picked: number[]; onToggle: (week: number) => void }) {
  return (
    <div className="tr-weekpick">{weeks.map(w => (
      <label key={w}><input type="checkbox" checked={picked.includes(w)} onChange={() => onToggle(w)} />{w}</label>
    ))}</div>
  );
}

/** Free rooms first; picking one fills the room field. */
function RoomList({ rooms, room, name, empty, onPick }: { rooms: FreeRoom[]; room: string; name: string; empty: string; onPick: (room: string) => void }) {
  if (rooms.length === 0) return <p className="campus-note" data-testid="empty">{empty}</p>;
  return (
    <ul aria-label="Phòng gợi ý" className="tr-rooms">{[...rooms].sort((a, b) => Number(b.free) - Number(a.free)).map(r => (
      <li key={r.room_code}><label>
        <input type="radio" name={name} checked={room === r.room_code} onChange={() => onPick(r.room_code)} />
        <strong><Code>{r.room_code}</Code></strong><span>{r.capacity} chỗ, {(ROOM_KIND_LABEL[r.kind] ?? r.kind).toLowerCase()}</span>
        <em data-free={r.free || undefined}>{r.free ? "Trống mọi tuần đã chọn" : `Bận tuần ${weekRanges(r.busy_weeks)}`}</em>
      </label></li>
    ))}</ul>
  );
}

const shortDate = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
const span = (from: number, to: number) => (from === to ? `${from}` : `${from}–${to}`);

export function TimetableTab({ term, year, onOpenTab }: OfficeContext) {
  const weeks = term ? termWeeks(term, year?.week1_monday) : null;
  const [by, setBy] = useState<GridBy>("room");
  const [key, setKey] = useState("");
  const [week, setWeek] = useState<number | null>(null);
  const [picked, setPicked] = useState<{ weekday: number; period: number } | null>(null);
  // Kept here, not in the side panel: the part of the panel that made the change goes away with it.
  const [changed, setChanged] = useState<OutboxResult | null>(null);
  const panel = useRef<HTMLElement>(null);
  const board = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const keyed = useRef(false); // the cell was picked with the keyboard: the focus goes on to what it opened
  const termId = term?.id;
  useEffect(() => { setChanged(null); setWeek(null); setPicked(null); }, [termId]);
  const allWeeks = weeks ? [...weeks.teaching, ...weeks.exam] : [];
  const shown = week ?? weekOfToday(weeks?.teaching ?? [], year?.week1_monday);
  const grid = useLoad(term ? `grid:${term.id}:${by}:${shown}` : null, () => trainingApi.grid(term!.id, by, shown));
  const sections = useLoad(term ? `sections:${term.id}:grid` : null, () => trainingApi.sections(term!.id));
  const off = useLoad(term ? `days-off:${term.id}` : null, () => trainingApi.daysOff(term!.id));
  // Under 1100px the panel stands below the grid, out of sight: a pick brings it up.
  useEffect(() => {
    if (picked && window.matchMedia?.("(max-width: 1099px)").matches) panel.current?.scrollIntoView({ block: "start", behavior: "smooth" });
    if (picked && keyed.current) heading.current?.focus({ preventScroll: true });
  }, [picked]);

  if (!term || !weeks) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  const data = grid.data;
  const periods = data?.periods ?? [];
  const unit = periodUnit(periods).toLowerCase();
  const keys = (data?.groups ?? []).map(g => g.key);
  const current = keys.includes(key) ? key : keys[0] ?? "";
  const placed = data ? placeItems(data, current, periods, sections.data ?? []) : [];
  const daysOff: Record<number, string> = {};
  (data?.days ?? []).forEach((day, weekday) => { const note = term.day_notes?.[day]; if (note) daysOff[weekday] = note; });
  (off.data?.items ?? []).filter(d => d.week === shown).forEach(d => { daysOff[d.weekday] = d.name; });
  const here = picked ? placed.filter(p => p.weekday === picked.weekday && p.from <= picked.period && picked.period <= p.to) : [];
  const examWeek = weeks.exam.includes(shown);
  const move = (to: () => void) => void leaveBy(() => { to(); setPicked(null); }); // the open cell and what is typed in it go
  const go = (next: number) => move(() => setWeek(next));
  const unpick = () => { setPicked(null); board.current?.querySelector<HTMLElement>('td[tabindex="0"]')?.focus({ preventScroll: true }); };
  const index = allWeeks.indexOf(shown);
  const nameOf = (k: string) => by === "course" ? `${data?.groups.find(g => g.key === k)?.items[0]?.course_name ?? ""} (${k})` : k;

  return (
    <section className="campus-panel" aria-label="Thời khóa biểu">
      <div className="tr-toolbar">
        <div className="campus-segments" role="group" aria-label="Xem theo">
          {(Object.keys(GRID_BY_LABEL) as GridBy[]).map(b => <button key={b} type="button" aria-pressed={by === b} onClick={() => { if (b !== by) move(() => { setBy(b); setKey(""); }); }}>{GRID_BY_LABEL[b]}</button>)}
        </div>
        <div className="tr-weeknav">
          <IconButton label="Tuần trước" icon={<ChevronLeft size={20} />} variant="outline" disabled={index <= 0} onClick={() => go(allWeeks[index - 1])} />
          <select aria-label="Tuần" value={shown} onChange={e => go(Number(e.target.value))}>
            {allWeeks.map(w => <option key={w} value={w}>Tuần {w}{weeks.exam.includes(w) ? " (thi)" : ""}</option>)}</select>
          <IconButton label="Tuần sau" icon={<ChevronRight size={20} />} variant="outline" disabled={index === allWeeks.length - 1} onClick={() => go(allWeeks[index + 1])} />
        </div>
        {keys.length > 0 && <select className="tr-key" aria-label={GRID_BY_LABEL[by]} value={current} onChange={e => { const next = e.target.value; move(() => setKey(next)); }}>
          {keys.map(k => <option key={k} value={k}>{nameOf(k)}</option>)}</select>}
      </div>
      {changed && <OutboxNote outbox={changed} what="Đã điều chỉnh buổi học" />}
      {grid.loading && !data ? <Loading label="Đang tải thời khóa biểu…" /> : grid.error ? <LoadError message={grid.error} onRetry={grid.reload} /> : data && (
        <div className="tr-timetable" aria-busy={grid.loading || undefined}>
          <div ref={board} onKeyDownCapture={() => { keyed.current = true; }} onPointerDownCapture={() => { keyed.current = false; }}>
            {placed.length === 0 && <p className="campus-note" data-testid="empty">{keys.length ? `Tuần ${shown} chưa có buổi nào của ${nameOf(current)}.` : examWeek ? `Tuần ${shown} là tuần thi, không có buổi học.` : `Tuần ${shown} chưa có buổi học nào.`}</p>}
            <WeekGrid label={`Thời khóa biểu tuần ${shown} theo ${GRID_BY_LABEL[by].toLowerCase()}${current ? ` ${nameOf(current)}` : ""}`} periods={periods}
              entries={toEntries(placed, by)} daysOff={daysOff} dates={data.days} selected={picked}
              onSelect={(weekday, period) => { if (picked?.weekday !== weekday || picked.period !== period) void leaveBy(() => setPicked({ weekday, period })); }} />
            {term.period_set === "HUCE_15" && <p className="campus-note">Tiết 3 và tiết 9 dài 40 phút, tiết 11 dài 45 phút (Sổ tay sinh viên 2026–2027, tr. 30).</p>}
          </div>
          <aside ref={panel} className="tr-cellpanel" aria-label="Chi tiết ô đã chọn">
            {!picked ? <p className="tr-cellhint"><MousePointerClick size={24} aria-hidden="true" />{term.status === "FINALIZED" ? "Chọn một buổi trên lưới để xem chi tiết hoặc điều chỉnh." : "Chọn một ô trên lưới để xem buổi học hoặc thêm buổi mới."}</p> : (
              <>
                <div className="campus-panel-head">
                  <h3 ref={heading} tabIndex={-1}>{WEEKDAY_LABEL[picked.weekday]}{data.days[picked.weekday] ? ` ${shortDate(data.days[picked.weekday])}` : ""}, {unit} {picked.period}</h3>
                  <IconButton label="Bỏ chọn ô" icon={<X size={20} />} onClick={unpick} />
                </div>
                {daysOff[picked.weekday] && <p className="campus-warn">Ngày nghỉ: {daysOff[picked.weekday]}.</p>}
                {here.map((item, i) => <MeetingDetail key={`${item.section_id}-${i}`} item={item} term={term} shownWeek={shown} periods={periods}
                  sections={sections.data ?? []} teachingWeeks={weeks.teaching} daysOff={off.data?.items} onDone={result => { if (result) setChanged(result); heading.current?.focus({ preventScroll: true }); grid.reload(); sections.reload(); }} />)}
                {term.status === "FINALIZED" ? here.length === 0 && <p className="campus-note">Ô này trống. Học kỳ đã chốt nên chỉ điều chỉnh được các buổi đã có (Điều 6.6).</p>
                  : examWeek ? <p className="campus-note">Tuần thi không xếp buổi học. Xếp lịch thi ở thẻ <button type="button" className="campus-text-button" onClick={() => onOpenTab("exams")}>Lịch thi</button>.</p>
                  : <MeetingForm key={`${picked.weekday}:${picked.period}`} term={term} sections={sections.data ?? []} sectionsLoading={sections.loading && !sections.data} weekday={picked.weekday} period={picked.period}
                      periods={periods} teachingWeeks={weeks.teaching} daysOff={off.data?.items} presetRoom={by === "room" ? current : undefined} unit={unit}
                      onDone={() => { grid.reload(); sections.reload(); }} />}
              </>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}

function MeetingDetail({ item, term, shownWeek, periods, sections, teachingWeeks, daysOff, onDone }: {
  item: PlacedItem; term: TrainingTerm; shownWeek: number; periods: Period[]; sections: TrainingSection[]; teachingWeeks: number[]; daysOff?: DayOff[]; onDone: (outbox?: OutboxResult) => void;
}) {
  const own = useFeature("training.teaching_changes");
  const write = useTrainingWrite();
  const [editing, setEditing] = useState(false);
  const unit = periodUnit(periods).toLowerCase();
  const section = sections.find(s => s.id === item.section_id);
  const meeting = section?.meetings?.find(m => m.id === item.meetingId);
  const planned = meeting?.weeks;
  const remove = async () => {
    if (!item.meetingId) return;
    const done = await write.run(trainingApi.deleteMeeting(item.meetingId), {
      title: "Xóa buổi học?", confirmLabel: "Xóa", destructive: true, description: "Buổi này bị xóa ở mọi tuần.",
      details: [{ label: "Lớp", value: `${item.course_name}, ${sectionName(item)}` }, { label: "Giờ", value: `${WEEKDAY_LABEL[item.weekday]}, ${unit} ${span(item.from, item.to)}` }],
    });
    if (done) onDone();
  };
  return (
    <div className="tr-meeting" data-testid="cell-meeting">
      <h4>{item.course_name}</h4>
      <dl className="campus-facts">
        <div><dt>Lớp</dt><dd>{sectionName(item)}</dd></div>
        <div><dt>Giờ</dt><dd>{hhmm(item.starts_at)} – {hhmm(item.ends_at)} ({unit} {span(item.from, item.to)})</dd></div>
        <div><dt>Phòng</dt><dd><Code>{item.room_code}</Code></dd></div>
        <div><dt>Giảng viên</dt><dd>{item.lecturer_name || "Chưa phân công"}</dd></div>
        {item.kind !== "LT" && <div><dt>Loại buổi</dt><dd>{MEETING_KIND_LABEL[item.kind]}</dd></div>}
        {item.cancelled && <div><dt>Tuần {shownWeek}</dt><dd>Nghỉ, buổi đã hủy{item.cancel_reason ? `. Lý do: ${item.cancel_reason}` : ""}</dd></div>}
        {item.made_up && <div><dt>Dạy bù</dt><dd>Buổi này bù cho buổi nghỉ của tuần {item.planned_week}</dd></div>}
        {!item.made_up && planned && planned.length > 0 && <div><dt>Các tuần</dt><dd>{weekRanges(planned)}</dd></div>}
      </dl>
      <FindingList findings={item.found} title="Cần xem lại" />
      <WriteOutcome error={write.error} findings={write.findings} />
      {term.status !== "FINALIZED" && item.meetingId && !editing && <div className="tr-meeting-actions">
        {section && meeting && <button type="button" className="campus-text-button" disabled={write.busy} onClick={() => { write.clear(); setEditing(true); }}>Sửa buổi này</button>}
        <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={remove}>Xóa buổi này ở mọi tuần</button>
      </div>}
      {editing && section && meeting && <MeetingForm term={term} sections={[section]} editing={{ section, meeting }} weekday={meeting.weekday} period={meeting.period_from} periods={periods}
        teachingWeeks={teachingWeeks} daysOff={daysOff} unit={unit} onClose={() => setEditing(false)} onDone={() => { setEditing(false); onDone(); }} />}
      {item.made_up && own && <Link className="fluent-btn-secondary" href="/teaching">Đổi hoặc hủy buổi bù</Link>}
      {item.made_up && !own && item.planned_week && <ChangeMeeting item={item} term={term} shownWeek={item.planned_week} periods={periods} plannedWeeks={[item.planned_week]} onDone={onDone} cancelOnly />}
      {term.status === "FINALIZED" && item.meetingId && !item.made_up && (
        <ChangeMeeting item={item} term={term} shownWeek={shownWeek} periods={periods} plannedWeeks={planned ?? [shownWeek]} daysOff={daysOff} onDone={onDone} />
      )}
    </div>
  );
}

/** Adds a meeting in the cell that was picked, or, with `editing`, corrects one for every week: day, periods, weeks, room. */
function MeetingForm({ term, sections, sectionsLoading, editing, weekday: cellDay, period: cellPeriod, periods, teachingWeeks: termWeeks, daysOff, presetRoom, unit, onDone, onClose }: {
  term: TrainingTerm; sections: TrainingSection[]; sectionsLoading?: boolean; editing?: { section: TrainingSection; meeting: Meeting };
  weekday: number; period: number; periods: Period[];
  teachingWeeks: number[]; daysOff?: DayOff[]; presetRoom?: string; unit: string; onDone: () => void; onClose?: () => void;
}) {
  const write = useTrainingWrite();
  const old = editing?.meeting;
  const maxPeriod = periods.length ? periods[periods.length - 1].no : cellPeriod;
  const [form, setForm] = useState({ section_id: editing?.section.id ?? "", code: old?.code ?? "", weekday: cellDay, period_from: cellPeriod,
    period_to: old?.period_to ?? (unit === "ca" ? cellPeriod : Math.min(maxPeriod, cellPeriod + 2)), kind: old?.kind ?? "LT" as MeetingKind });
  const { weekday, period_from: period } = form;
  const off = offWeeks(daysOff, weekday);
  const teachingWeeks = termWeeks.filter(w => !off.has(w));
  const [picked, setWeeks] = useState<number[]>(old?.weeks ?? termWeeks);
  const weeks = picked.filter(w => !off.has(w));
  // A planned week that the term no longer has stays in the list, so that it can be taken out.
  const listed = [...new Set([...teachingWeeks, ...(old?.weeks ?? []).filter(w => !off.has(w))])].sort((a, b) => a - b);
  const [rooms, setRooms] = useState<FreeRoom[] | null>(null);
  const [room, setRoom] = useState(old?.room_code ?? presetRoom ?? "");
  const [problem, setProblem] = useState<string | null>(null);
  const open = useMemo(() => sections.filter(s => s.status !== "CANCELLED"), [sections]);
  const section = open.find(s => s.id === form.section_id);
  const nextCode = (s: TrainingSection | undefined) => {
    const used = new Set((s?.meetings ?? []).map(m => m.code));
    let no = 1;
    while (used.has(`B${no}`)) no += 1;
    return `B${no}`;
  };

  const suggest = async () => {
    setProblem(null); setRooms(null);
    if (!section) { setProblem("Chọn lớp học phần trước, để tìm phòng đủ chỗ."); return; }
    try {
      setRooms(await trainingApi.freeRooms({ term: term.id, weekday, from: period, to: form.period_to, kind: form.kind === "TN" ? "lab" : undefined,
        capacity: section.capacity, weeks, moving: old?.id }));
    } catch { setProblem("Không tải được danh sách phòng. Thử lại sau."); }
  };
  const save = async () => {
    setProblem(null);
    if (!section) return;
    if (!weeks.length) { setProblem("Chọn ít nhất một tuần học."); return; }
    if (form.period_to < period) { setProblem(`“Đến ${unit}” phải từ ${unit} bắt đầu trở đi.`); return; }
    const body = { code: form.code.trim() || old?.code || nextCode(section), weekday, period_from: period, period_to: form.period_to, room_code: room.trim(), weeks, kind: form.kind };
    const before = old && { code: old.code, weekday: old.weekday, period_from: old.period_from, period_to: old.period_to, room_code: old.room_code, weeks: old.weeks, kind: old.kind };
    const done = await write.run(old && before ? trainingApi.updateMeeting(old.id, changedOnly(before, body)) : trainingApi.createMeeting(section.id, body), {
      title: old ? "Lưu buổi học?" : "Thêm buổi học?", confirmLabel: old ? "Lưu buổi" : "Thêm buổi",
      details: [{ label: "Lớp", value: `${section.course_name}, ${sectionName(section)}` }, { label: "Giờ", value: `${WEEKDAY_LABEL[weekday]}, ${unit} ${span(period, form.period_to)}` },
        { label: "Phòng", value: room }, { label: "Các tuần", value: weekRanges(weeks) }],
    });
    if (!done) return;
    if (!old) setForm(now => ({ ...now, code: "" })); // the form stays for the next session, which has a code of its own
    onDone();
  };
  const toggle = (w: number) => setWeeks(list => list.includes(w) ? list.filter(x => x !== w) : [...list, w].sort((a, b) => a - b));
  const presets: [string, number[]][] = [["Mọi tuần", teachingWeeks], ["Tuần lẻ của kỳ", termWeeks.filter((w, i) => i % 2 === 0 && !off.has(w))], ["Tuần chẵn của kỳ", termWeeks.filter((w, i) => i % 2 === 1 && !off.has(w))]];

  if (sectionsLoading) return <Loading label="Đang tải lớp…" />;
  return (
    <div className="tr-add">
      <CheckedForm label={old ? "Sửa buổi học" : "Thêm buổi học"} title={old ? "Sửa buổi học ở mọi tuần" : `Thêm buổi từ ${unit} ${period}`} submit={old ? "Lưu buổi" : "Thêm buổi"} busy={write.busy} onSubmit={save} onClose={onClose}>
        {!old && <Field label="Lớp học phần" wide><select required value={form.section_id} onChange={e => setForm({ ...form, section_id: e.target.value, code: "" })}>
          <option value="">Chọn lớp</option>
          {open.map(s => <option key={s.id} value={s.id}>{sectionName(s)}, {s.course_name} ({s.capacity} chỗ)</option>)}
        </select></Field>}
        {old && <>
          <Field label="Thứ"><select value={weekday} onChange={e => setForm({ ...form, weekday: Number(e.target.value) })}>
            {WEEKDAY_LABEL.map((label, index) => <option key={label} value={index}>{label}</option>)}</select></Field>
          <Field label={`Từ ${unit}`}><select value={period} onChange={e => {
            const from = Number(e.target.value);  // the lesson keeps its length
            setForm({ ...form, period_from: from, period_to: Math.min(maxPeriod, from + form.period_to - period) });
          }}>{periods.map(p => <option key={p.no} value={p.no}>{p.no}{p.starts ? ` (${p.starts.slice(0, 5)})` : ""}</option>)}</select></Field>
        </>}
        <Field label={`Đến ${unit}`}><select value={form.period_to} onChange={e => setForm({ ...form, period_to: Number(e.target.value) })}>
          {periods.filter(p => p.no >= period).map(p => <option key={p.no} value={p.no}>{p.no}{p.ends ? ` (hết lúc ${p.ends.slice(0, 5)})` : ""}</option>)}</select></Field>
        <Field label="Loại buổi"><select value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value as MeetingKind })}>
          {(Object.keys(MEETING_KIND_LABEL) as MeetingKind[]).map(k => <option key={k} value={k}>{MEETING_KIND_LABEL[k]}</option>)}</select></Field>
        <fieldset className="campus-field" data-wide>
          <legend>Tuần học</legend>
          <DayOffWeeks off={off} candidates={termWeeks} refused={weeksOfDayOffFindings(write.findings)}
            onDrop={drop => { setWeeks(list => list.filter(w => !drop.includes(w))); write.clear(); }} />
          <div className="campus-quick">{presets.map(([text, list]) =>
            <button key={text} type="button" aria-pressed={weeks.join() === list.join()} onClick={() => setWeeks(list)}>{text}</button>)}</div>
          <WeekPicker weeks={listed} picked={weeks} onToggle={toggle} />
        </fieldset>
        <Field label="Phòng" wide><input required value={room} autoCapitalize="characters" onChange={e => setRoom(e.target.value.toUpperCase())} /></Field>
        <button type="button" className="campus-text-button" data-wide onClick={suggest}>Gợi ý phòng trống</button>
        {rooms && <div data-wide><RoomList rooms={rooms} room={room} name={`room-${old?.id ?? "new"}`} empty="Không có phòng đúng loại và đủ chỗ." onPick={setRoom} /></div>}
        <Field label={<>Mã buổi <small>(không bắt buộc)</small></>} hint={`Để trống thì mã là ${old?.code ?? nextCode(section)}.`} wide><input value={form.code} onChange={e => setForm({ ...form, code: e.target.value })} /></Field>
        {problem && <p role="alert" className="campus-field-error" data-wide>{problem}</p>}
      </CheckedForm>
      <WriteOutcome error={write.error} findings={write.findings} />
    </div>
  );
}

type ChangeMode = "MOVE" | "CANCEL" | "RESTORE";
const MODES = [["MOVE", "Đổi phòng hoặc giờ"], ["CANCEL", "Hủy buổi"], ["RESTORE", "Khôi phục buổi đã hủy"]] as const;
const MAX_CHANGE_WEEKS = 20;

/** "Điều chỉnh buổi" (action `meeting.change`, Điều 6.6): for the chosen weeks only, change room or time, cancel, or restore a cancelled session. */
function ChangeMeeting({ item, term, shownWeek, periods, plannedWeeks: planned, daysOff, onDone, cancelOnly }: {
  item: PlacedItem; term: TrainingTerm; shownWeek: number; periods: Period[]; plannedWeeks: number[]; daysOff?: DayOff[]; onDone: (outbox?: OutboxResult) => void;
  /** A make-up session whose own page is switched off: all that is left here is to call it off. */ cancelOnly?: boolean;
}) {
  const write = useTrainingWrite();
  const unit = periodUnit(periods).toLowerCase();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<ChangeMode>(cancelOnly ? "CANCEL" : item.cancelled ? "RESTORE" : "MOVE");
  const [picked, setWeeks] = useState<number[]>(planned.includes(shownWeek) ? [shownWeek] : planned.slice(0, 1));
  const [weekday, setWeekday] = useState(item.weekday);
  const [from, setFrom] = useState(item.from);
  const [to, setTo] = useState(item.to);
  const [room, setRoom] = useState(item.room_code);
  const [reason, setReason] = useState("");
  const [rooms, setRooms] = useState<FreeRoom[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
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
  const wrong = !weeks.length ? "Chọn ít nhất một tuần."
    : weeks.length > MAX_CHANGE_WEEKS ? `Mỗi lần chỉ điều chỉnh tối đa ${MAX_CHANGE_WEEKS} tuần.`
    : from > to ? `“Đến ${unit}” phải từ ${unit} bắt đầu trở đi.`
    : mode === "MOVE" && Object.keys(changes).length === 0 ? `Chưa có gì thay đổi. Đổi thứ, ${unit} hoặc phòng rồi tiếp tục.` : null;

  const suggest = async () => {
    setRooms(null);
    if (!weeks.length || from > to) { setProblem(wrong); return; }
    setProblem(null);
    try { setRooms(await trainingApi.freeRooms({ term: term.id, weekday, from, to, weeks: weeks.filter(w => plannedWeeks.includes(w)), moving: item.meetingId })); }
    catch { setProblem("Không tải được danh sách phòng. Thử lại sau."); }
  };
  const submit = async () => {
    setProblem(wrong);
    if (wrong || !item.meetingId) return;
    const body = { weeks, reason: reason.trim(), ...(mode === "CANCEL" ? { cancel: true } : mode === "RESTORE" ? { cancel: false } : changes) };
    const label = mode === "CANCEL" ? "Hủy buổi" : mode === "RESTORE" ? "Khôi phục buổi" : "Điều chỉnh buổi";
    const done = await write.run(trainingApi.changeMeeting(item.meetingId, body), {
      title: `${label} của lớp ${sectionName(item)}?`, confirmLabel: label, destructive: mode === "CANCEL",
      description: "Sinh viên và giảng viên của lớp được báo về thay đổi này.",
      details: [{ label: "Các tuần", value: weekRanges(weeks) }, { label: "Lý do", value: reason.trim() }],
    });
    if (done) { setOpen(false); setReason(""); onDone(done.outbox ?? { deferred: true }); }
  };

  if (!open) return <button type="button" className="fluent-btn-secondary" onClick={() => { write.clear(); setOpen(true); }}>{cancelOnly ? "Hủy buổi bù" : "Điều chỉnh buổi"}</button>;
  const periodOptions = periods.map(p => <option key={p.no} value={p.no}>{p.no}{p.starts ? ` (${p.starts.slice(0, 5)})` : ""}</option>);
  return (
    <div className="tr-add">
      <CheckedForm label="Điều chỉnh buổi" title="Điều chỉnh buổi" submit={mode === "CANCEL" ? "Hủy buổi" : mode === "RESTORE" ? "Khôi phục buổi" : "Điều chỉnh buổi"} danger={mode === "CANCEL"} busy={write.busy} onSubmit={submit} onClose={() => setOpen(false)}>
        <fieldset className="campus-field" data-wide><legend>Việc cần làm</legend>
          <div className="campus-options">{MODES.filter(([value]) => !cancelOnly || value === "CANCEL").map(([value, text]) => (
            <label key={value}><input type="radio" name={`mode-${item.meetingId}`} checked={mode === value} onChange={() => { setMode(value); setProblem(null); }} />{text}</label>
          ))}</div>
        </fieldset>
        <fieldset className="campus-field" data-wide><legend>Áp dụng cho tuần</legend>
          <DayOffWeeks off={off} candidates={planned} refused={weeksOfDayOffFindings(write.findings)}
            onDrop={drop => { setWeeks(list => list.filter(w => !drop.includes(w))); write.clear(); }} />
          <WeekPicker weeks={plannedWeeks} picked={weeks} onToggle={toggle} />
        </fieldset>
        {mode === "MOVE" && (
          <>
            <Field label="Thứ" wide><select value={weekday} onChange={e => setWeekday(Number(e.target.value))}>
              {WEEKDAY_LABEL.map((label, index) => <option key={label} value={index}>{label}</option>)}</select></Field>
            <Field label={`Từ ${unit}`}><select value={from} onChange={e => setFrom(Number(e.target.value))}>{periodOptions}</select></Field>
            <Field label={`Đến ${unit}`}><select value={to} onChange={e => setTo(Number(e.target.value))}>
              {periods.map(p => <option key={p.no} value={p.no}>{p.no}{p.ends ? ` (hết lúc ${p.ends.slice(0, 5)})` : ""}</option>)}</select></Field>
            <Field label="Phòng" wide><input value={room} autoCapitalize="characters" onChange={e => setRoom(e.target.value.toUpperCase())} /></Field>
            <button type="button" className="campus-text-button" data-wide onClick={suggest}>Gợi ý phòng trống</button>
            {rooms && <div data-wide><RoomList rooms={rooms} room={room} name={`room-${item.meetingId}`} empty="Không có phòng trống." onPick={setRoom} /></div>}
          </>
        )}
        <Field label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Sinh viên và giảng viên đọc được lý do này." wide><textarea required data-min={NOTE_MIN} value={reason} onChange={e => setReason(e.target.value)} rows={2} /></Field>
        {problem && <p role="alert" className="campus-field-error" data-wide>{problem}</p>}
      </CheckedForm>
      <WriteOutcome error={write.error} findings={write.findings} />
    </div>
  );
}
