"use client";

// Tab 5 (plan item 4): one week of the term as a grid, by room, lecturer, class or course. Rows are the periods of the
// term's period set. Picking a cell opens the side panel: the meetings there with their findings, and (before the term
// is finalized) a form to add a meeting: section, periods, the weeks it runs, then a room among those of the right kind
// and size, free ones first. Findings show on the cells: red = BLOCK, amber = WARN, with the clause on hover.
import React, { useMemo, useState } from "react";
import {
  GRID_BY_LABEL, MEETING_KIND_LABEL, PERIOD_SETS, ROOM_KIND_LABEL, WEEKDAY_LABEL, hhmm, spanPeriods, termWeeks, trainingApi,
  type FreeRoom, type GridBy, type GridItem, type MeetingKind, type Period, type TrainingFinding, type TrainingGrid,
  type TrainingSection, type TrainingTerm,
} from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { FindingList, Loading, LoadError, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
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
    const found = [...(item.findings ?? []), ...loose.filter(f => f.ref && (f.ref === meeting || f.ref === item.section_id))];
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

export function TimetableTab({ term, year }: OfficeContext) {
  const weeks = term ? termWeeks(term, year?.week1_monday) : null;
  const [by, setBy] = useState<GridBy>("room");
  const [key, setKey] = useState("");
  const [week, setWeek] = useState<number | null>(null);
  const [picked, setPicked] = useState<{ weekday: number; period: number } | null>(null);
  const shown = week ?? weeks?.first ?? 1;
  const grid = useLoad(term ? `grid:${term.id}:${by}:${shown}` : null, () => trainingApi.grid(term!.id, by, shown));
  const sections = useLoad(term ? `sections:${term.id}:grid` : null, () => trainingApi.sections(term!.id));

  if (!term || !weeks) return <NeedTerm term={term} />;
  const data = grid.data;
  const periods = data?.periods?.length ? data.periods : PERIOD_SETS[term.period_set] ?? [];
  const keys = (data?.groups ?? []).map(g => g.key);
  const current = keys.includes(key) ? key : keys[0] ?? "";
  const placed = data ? placeItems(data, current, periods, sections.data ?? []) : [];
  const daysOff: Record<number, string> = {};
  (data?.days ?? []).forEach((day, weekday) => { const note = term.day_notes?.[day]; if (note) daysOff[weekday] = note; });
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
                {here.map((item, index) => <MeetingDetail key={`${item.section_id}-${index}`} item={item} term={term} onDone={() => { grid.reload(); sections.reload(); }} />)}
                {term.status === "FINALIZED" ? <p className="text-sm">Học kỳ đã chốt; đổi phòng, đổi giờ, hủy một buổi làm bằng lệnh điều chỉnh (giai đoạn 5 của kế hoạch).</p>
                  : examWeek ? <p className="text-sm">Tuần thi không xếp buổi học; xếp lịch thi ở thẻ Lịch thi.</p>
                  : <AddMeeting term={term} sections={sections.data ?? []} sectionsLoading={sections.loading} weekday={picked.weekday} period={picked.period}
                      periods={periods} teachingWeeks={weeks.teaching} presetRoom={by === "room" ? current : undefined}
                      onDone={() => { grid.reload(); sections.reload(); }} />}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

function MeetingDetail({ item, term, onDone }: { item: PlacedItem; term: TrainingTerm; onDone: () => void }) {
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
    </div>
  );
}

function AddMeeting({ term, sections, sectionsLoading, weekday, period, periods, teachingWeeks, presetRoom, onDone }: {
  term: TrainingTerm; sections: TrainingSection[]; sectionsLoading: boolean; weekday: number; period: number; periods: Period[];
  teachingWeeks: number[]; presetRoom?: string; onDone: () => void;
}) {
  const write = useTrainingWrite();
  const maxPeriod = periods.length ? periods[periods.length - 1].no : period;
  const [form, setForm] = useState({ section_id: "", code: "", period_to: Math.min(maxPeriod, period + 2), kind: "LT" as MeetingKind });
  const [weeks, setWeeks] = useState<number[]>(teachingWeeks);
  const [rooms, setRooms] = useState<FreeRoom[] | null>(null);
  const [room, setRoom] = useState(presetRoom ?? "");
  const [roomError, setRoomError] = useState<string | null>(null);
  const open = useMemo(() => sections.filter(s => s.status !== "CANCELLED"), [sections]);
  const section = open.find(s => s.id === form.section_id);
  const nextCode = (s: TrainingSection | undefined) => `B${(s?.meetings?.length ?? 0) + 1}`;

  const suggest = async () => {
    setRoomError(null); setRooms(null);
    try {
      setRooms(await trainingApi.freeRooms({ term: term.id, weekday, from: period, to: form.period_to, kind: form.kind === "TN" ? "lab" : undefined, capacity: section?.capacity }));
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
      {sectionsLoading ? <Loading label="Đang tải lớp…" /> : (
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
