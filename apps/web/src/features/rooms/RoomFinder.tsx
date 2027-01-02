"use client";

import { tabKeys } from "@/components/shared/tab-keys";
import { PageMark } from "@/components/brand/page-mark";
import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { AsyncState } from "@/components/AsyncState";
import { AlertCircle, ChevronDown, DoorOpen, Info, Search, SlidersHorizontal } from "lucide-react";
import { defaultBookingSlot } from "./slots";
import {
  roomsApi,
  problemMessage,
  type BusyInterval,
  type Booking,
  type Room,
  type RoomKind,
  type RoomList,
  MAX_AVAILABILITY_BATCH,
} from "@/lib/campus-ops-api";
import { DateInput } from "@/components/shared/DateInput";
import { ResultCount } from "@/components/shared/ResultCount";
import { useT, type MessageKey } from "@/lib/i18n";
import { usePageHash } from "@/lib/use-page-hash";
import { addDays, clockRange, dayName, hhmm, minutesOf, vnToday } from "@/lib/vn-date";
import { RoomBookingDialog, type Slot } from "./RoomBookingDialog";
import { MyBookings } from "./MyBookings";
import { RoomDay, RoomDayScale } from "./RoomDay";
import { RoomStatusAction } from "./RoomStatusAction";
import { Code } from "@/components/shared/Code";
import { buildingText, busyDuring, featureText, KIND_KEYS, placeText } from "./room-format";

export { featureLabel, viDate } from "./room-format";

const MAX_SEATS = 1000;
const OPEN_MIN = 7 * 60;
const CLOSE_MIN = 21 * 60;
const STEP = 15;
const KINDS = Object.keys(KIND_KEYS) as RoomKind[];

type Tab = "find" | "mine" | "approve";
export interface Approvals { count: number | null; view: React.ReactNode }

/** What takes each room on one day. A room that is not in `busy` could not be read; `closed`: why nothing can be booked that day
 *  (a holiday or a closed weekday of the working calendar). */
interface Day { date: string; busy: Record<string, BusyInterval[]>; closed: string | null; failed: boolean }

async function readDay(rooms: Room[], date: string): Promise<Day> {
  const day: Day = { date, busy: {}, closed: null, failed: false };
  // One request per MAX_AVAILABILITY_BATCH rooms (a page load used to send one per room).
  for (let i = 0; i < rooms.length; i += MAX_AVAILABILITY_BATCH) {
    const res = await roomsApi.availabilityMany(rooms.slice(i, i + MAX_AVAILABILITY_BATCH).map((r) => r.id), date).catch(() => null);
    if (!res) day.failed = true;
    if (res?.closed) day.closed = res.closed;
    res?.items.forEach((item) => { day.busy[item.room.id] = item.busy; });
  }
  return day;
}

const never = () => () => {};

/** Find a room that is free, book it, and keep track of one's own bookings. Approvers get their queue as a tab too.
 *  The first slot offered depends on the time of day, so it is worked out in the browser: the page is built ahead of time
 *  and its own clock would offer the hour of the build. */
export function RoomFinder(props: { approvals?: Approvals }) {
  const t = useT();
  const inBrowser = useSyncExternalStore(never, () => true, () => false);
  return inBrowser ? <Finder {...props} /> : <AsyncState status="loading" loadingMessage={t("rooms.12")} />;
}

const TAB_OF: Record<string, Tab> = { "#my-bookings": "mine", "#approve": "approve" };
const askedTab = (hash: string): Tab | null => TAB_OF[hash] ?? null;

function Finder({ approvals }: { approvals?: Approvals }) {
  const t = useT();
  // Notifications link to /rooms#my-bookings or, for approvers, /rooms#approve: the page opens on that list, also when it is already open.
  const [picked, setPicked] = useState<Tab | null>(() => askedTab(window.location.hash));
  usePageHash((hash) => { const asked = askedTab(hash); if (asked) setPicked(asked); });
  const [roomList, setRoomList] = useState<RoomList | null>(null);
  const [roomsLoading, setRoomsLoading] = useState(true);
  const [roomsError, setRoomsError] = useState<string | null>(null);

  const [q, setQ] = useState("");
  // The list follows what is typed after a short pause, and only the newest answer is shown (an older, slower answer for
  // "H1-30" used to overwrite the one for "H1-301").
  const [query, setQuery] = useState(q);
  useEffect(() => { const timer = window.setTimeout(() => setQuery(q), 250); return () => window.clearTimeout(timer); }, [q]);
  const roomsRequest = useRef(0);
  const [building, setBuilding] = useState("");
  const [buildings, setBuildings] = useState<string[]>([]);
  const [kind, setKind] = useState<RoomKind | "">("");
  const [minCapacity, setMinCapacity] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [slot, setSlot] = useState<Slot>(() => defaultBookingSlot());

  const [day, setDay] = useState<Day | null>(null);

  const [booking, setBooking] = useState<Room | null>(null);
  const [mine, setMine] = useState<Booking[]>([]);
  const [mineLoading, setMineLoading] = useState(false);
  const [mineError, setMineError] = useState<string | null>(null);

  // The server takes 1 to MAX_SEATS; a number outside that is brought to the nearest one instead of failing the whole list.
  const seats = minCapacity && Number(minCapacity) ? Math.min(MAX_SEATS, Math.max(1, Math.trunc(Number(minCapacity)))) : undefined;
  const fetchRooms = useCallback(async () => {
    const request = ++roomsRequest.current;
    setRoomsLoading(true);
    setRoomsError(null);
    try {
      const res = await roomsApi.list({ building: building || undefined, kind: kind || undefined, min_capacity: seats, q: query.trim() || undefined });
      const next = await readDay(res.items, slot.date);
      if (request !== roomsRequest.current) return;
      setRoomList(res);
      setDay(next); // the list and what takes its rooms change together: a room without its day would pass for a free one
      // The choice of buildings is the campus, not what the current filters happen to leave.
      setBuildings((known) => (known.length >= res.buildings.length ? known : res.buildings));
    } catch (err) {
      if (request === roomsRequest.current) setRoomsError(problemMessage(err));
    } finally {
      if (request === roomsRequest.current) setRoomsLoading(false);
    }
  }, [building, kind, seats, query, slot.date]);

  const fetchMine = useCallback(async () => {
    setMineLoading(true);
    setMineError(null);
    try {
      setMine((await roomsApi.mine()).items || []);
    } catch (err) {
      setMineError(problemMessage(err));
    } finally {
      setMineLoading(false);
    }
  }, []);

  useEffect(() => { void fetchRooms(); }, [fetchRooms]);
  useEffect(() => { void fetchMine(); }, [fetchMine]);

  // The end always follows the start: moving the start keeps the length, and the end only offers times that can be booked.
  const limits = roomList?.limits;
  const shortest = Math.max(STEP, limits?.min_minutes ?? STEP);
  const longest = limits?.max_minutes ?? CLOSE_MIN - OPEN_MIN;
  const range = (from: number, to: number) => Array.from({ length: Math.max(0, Math.floor((to - from) / STEP) + 1) }, (_, i) => hhmm(from + i * STEP));
  const startTimes = range(OPEN_MIN, CLOSE_MIN - shortest);
  const endTimes = range(minutesOf(slot.start) + shortest, Math.min(CLOSE_MIN, minutesOf(slot.start) + longest));
  const changeStart = (start: string) => setSlot((s) => {
    const length = Math.min(longest, Math.max(shortest, minutesOf(s.end) - minutesOf(s.start)));
    return { ...s, start, end: hhmm(Math.min(CLOSE_MIN, minutesOf(start) + length)) };
  });

  const today = vnToday();
  const activeBookings = mine.filter((b) => (b.status === "CONFIRMED" || b.status === "PENDING") && new Date(b.ends_at).getTime() > Date.now());
  const mayApprove = approvals !== undefined && approvals.count !== null;
  const tab: Tab = picked === "approve" && !mayApprove ? "find" : picked ?? (mayApprove ? "approve" : "find");
  const extraFilters = [q.trim(), building, kind, minCapacity].filter(Boolean).length;
  const clearFilters = () => { setQ(""); setQuery(""); setBuilding(""); setKind(""); setMinCapacity(""); };

  const rooms = roomList?.items ?? [];
  const reasonFor = (room: Room): string | null => {
    if (room.status === "MAINTENANCE") return t("rooms2.11");
    if (!day?.busy[room.id] && !closedText) return t("rooms5.dayUnknown"); // not known is not free
    const taken = busyDuring(day?.busy[room.id], slot.start, slot.end);
    return taken.length > 0 ? t("rooms5.busyAt", { time: taken.map((b) => `${clockRange(hhmm(minutesOf(b.starts_at)), hhmm(minutesOf(b.ends_at)))}`).join(", ") }) : null;
  };
  // A room the person may not take at all (a student and a lecture hall) is shown apart, with who can take it said once.
  const allowed = rooms.filter((room) => room.booking_mode !== null);
  // A date can be typed past the limits of the calendar.
  const outside = slot.date < today || (!!limits && slot.date > addDays(today, limits.horizon_days));
  const waiting = !outside && day?.date !== slot.date; // what is on show is still the day chosen before
  const closedText = outside ? t("rooms6.outside", { n: limits?.horizon_days ?? 14 }) : day?.closed ?? null;
  const unread = !closedText && !!day?.failed;
  const free = closedText ? [] : allowed.filter((room) => reasonFor(room) === null);
  const taken = allowed.filter((room) => !free.includes(room));
  const others = rooms.filter((room) => room.booking_mode === null);
  const when = `${dayName(slot.date, t)}, ${clockRange(slot.start, slot.end)}`;

  const kindName = (room: Room) => (KIND_KEYS[room.kind] ? t(KIND_KEYS[room.kind]) : room.kind);
  const row = (room: Room, canBook: boolean) => {
    const reason = reasonFor(room);
    return (
      <li key={room.id} data-testid={`room-card-${room.room_code}`} data-state={room.status === "MAINTENANCE" ? "maintenance" : closedText ? "closed" : !day?.busy[room.id] ? "unknown" : reason ? "busy" : "free"} className="room-row">
        <div className="room-what">
          <h3>{room.display_name}</h3>
          <p className="room-meta">
            {!room.display_name.includes(room.room_code) && <span><Code>{room.room_code}</Code></span>}
            <span>{placeText(room, t)}</span>
            <span>{t("rooms3.5", { n: room.capacity })}</span>
            {!room.display_name.toLowerCase().startsWith(kindName(room).toLowerCase()) && <span>{kindName(room)}</span>}
          </p>
          {room.features.length > 0 && <p className="room-meta">{room.features.map((f) => <span key={f}>{featureText(f, t)}</span>)}</p>}
        </div>
        <RoomDay busy={day?.busy[room.id]} slot={slot} onPick={(start) => { if (startTimes.includes(start)) changeStart(start); }} />
        <div className="room-action">
          {canBook ? (
            <button type="button" data-testid={`room-book-${room.room_code}`} className="fluent-btn-secondary room-book" disabled={waiting} onClick={() => setBooking(room)}>
              {room.booking_mode === "REQUEST" ? t("rooms4.2") : t("rooms2.17")}
              {/* One name per room: a screen reader listed 50 identical "Gửi yêu cầu" (audit 2026-12-17). */}
              <span className="sr-only"> {room.room_code}</span>
            </button>
          ) : (
            <span className="room-reason" data-free={(reason === null && !closedText) || undefined}>{reason ?? t(closedText ? "rooms6.notToday" : "rooms5.empty")}</span>
          )}
          {mayApprove && <RoomStatusAction room={room} onChanged={() => void fetchRooms()} />}
        </div>
      </li>
    );
  };

  const tabs: [Tab, string, number][] = [...(mayApprove ? [["approve", t("rooms4.11"), approvals?.count ?? 0] as [Tab, string, number]] : []), ["find", t("rooms5.find"), 0], ["mine", t("rooms.20"), activeBookings.length]];

  return (
    <div data-testid="room-finder" className="rooms">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />{t("rooms.1")}</h1>
          {(roomList === null || roomList.source === "LOCAL_SYNTHETIC") && (
            // While the list loads the note keeps its place (hidden), so nothing below jumps when it appears.
            <p role={roomList === null ? undefined : "note"} aria-hidden={roomList === null ? true : undefined} className={"campus-data-note" + (roomList === null ? " invisible" : "")}>
              <Info size={16} aria-hidden="true" />{t("rooms.3")}
            </p>
          )}
        </div>
      </header>

      <div className="campus-segments tr-tabs" role="tablist" aria-label={t("rooms.1")} onKeyDown={tabKeys(tabs.map(([value]) => value), tab, setPicked)}>
        {tabs.map(([value, label, count]) => <button key={value} type="button" role="tab" id={`rooms-tab-${value}`} aria-selected={tab === value} tabIndex={tab === value ? 0 : -1}
          aria-controls={tab === value ? `rooms-part-${value}` : undefined} onClick={() => setPicked(value)}>{label} {count > 0 && <small>{count}</small>}</button>)}
      </div>

      {approvals && <div id="rooms-part-approve" role="tabpanel" aria-labelledby="rooms-tab-approve" hidden={tab !== "approve"}>{approvals.view}</div>}

      {tab === "mine" && <div id="rooms-part-mine" role="tabpanel" aria-labelledby="rooms-tab-mine">
        <MyBookings items={mine} loading={mineLoading} error={mineError} onReload={fetchMine} onFind={() => setPicked("find")}
          onCancelled={() => { void fetchMine(); void fetchRooms(); }} />
      </div>}

      {tab === "find" && <div className="rooms-find" id="rooms-part-find" role="tabpanel" aria-labelledby="rooms-tab-find">
        <section className="campus-panel rooms-filters" aria-label={t("rooms.4")}>
          <div className="campus-field" data-field="date">
            <label htmlFor="date-input">{t("rooms2.5")}</label>
            <DateInput id="date-input" min={today} max={limits ? addDays(today, limits.horizon_days) : undefined} value={slot.date}
              onChange={(e) => { if (e.target.value) setSlot((s) => ({ ...s, date: e.target.value })); }} />
          </div>
          <div className="campus-field">
            <label htmlFor="start-time-select">{t("rooms2.6")}</label>
            <select id="start-time-select" value={slot.start} onChange={(e) => changeStart(e.target.value)}>{startTimes.map((time) => <option key={time}>{time}</option>)}</select>
          </div>
          <div className="campus-field">
            <label htmlFor="end-time-select">{t("rooms2.7")}</label>
            <select id="end-time-select" value={slot.end} onChange={(e) => setSlot((s) => ({ ...s, end: e.target.value }))}>{endTimes.map((time) => <option key={time}>{time}</option>)}</select>
          </div>
          <button type="button" className="fluent-btn-secondary rooms-more" aria-expanded={filtersOpen} aria-controls="room-more-filters" onClick={() => setFiltersOpen(!filtersOpen)}>
            <SlidersHorizontal size={18} aria-hidden="true" />{t("rooms5.more")}{extraFilters > 0 && ` (${extraFilters})`}
          </button>
          <div id="room-more-filters" className="rooms-extra" data-open={filtersOpen || undefined}>
            <div className="campus-field">
              <label htmlFor="min-capacity-input">{t("rooms2.4")}</label>
              <input id="min-capacity-input" type="number" inputMode="numeric" min={1} max={MAX_SEATS} value={minCapacity} onChange={(e) => setMinCapacity(e.target.value)} placeholder={t("rooms5.capacityHint")} />
            </div>
            <div className="campus-field">
              <label htmlFor="building-select">{t("rooms2.2")}</label>
              <select id="building-select" value={building} onChange={(e) => setBuilding(e.target.value)}>
                <option value="">{t("rooms.5")}</option>
                {buildings.map((b) => <option key={b} value={b}>{buildingText(b, t)}</option>)}
              </select>
            </div>
            <div className="campus-field">
              <label htmlFor="kind-select">{t("rooms2.3")}</label>
              <select id="kind-select" value={kind} onChange={(e) => setKind(e.target.value as RoomKind | "")}>
                <option value="">{t("rooms.6")}</option>
                {KINDS.map((k) => <option key={k} value={k}>{t(KIND_KEYS[k] as MessageKey)}</option>)}
              </select>
            </div>
            <div className="campus-field rooms-search">
              <label htmlFor="search-input">{t("rooms2.1")}</label>
              <Search size={18} aria-hidden="true" />
              <input id="search-input" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("rooms.30")} />
            </div>
          </div>
        </section>

        {roomsError && !roomsLoading ? (
          <div role="alert" className="campus-panel campus-empty-state">
            <AlertCircle aria-hidden="true" />
            <p>{roomsError}</p>
            <button type="button" className="fluent-btn-secondary" onClick={() => void fetchRooms()}>{t("rooms2.9")}</button>
          </div>
        ) : roomList === null || day === null ? (
          <div role="status" className="campus-panel rooms-loading">
            <span className="sr-only">{t("rooms.12")}</span>
            {Array.from({ length: 6 }, (_, i) => <span key={i} className="campus-skeleton" aria-hidden="true" />)}
          </div>
        ) : rooms.length === 0 ? (
          <div className="campus-panel campus-empty-state" role="status">
            <DoorOpen aria-hidden="true" />
            <h2>{t("rooms.13")}</h2>
            <p>{t("rooms2.10")}</p>
            {extraFilters > 0 && <button type="button" className="fluent-btn-secondary" onClick={clearFilters}>{t("rooms5.clear")}</button>}
          </div>
        ) : (
          <div className="rooms-results" aria-busy={roomsLoading || undefined}>
            <ResultCount count={waiting || roomsLoading ? null : free.length} of={t("rooms5.freeTitle")} />
            {closedText && (
              <div role="status" data-testid="rooms-day-closed" className="campus-alert" data-tone="warning"><AlertCircle size={18} aria-hidden="true" /><span>{closedText}</span></div>
            )}
            {unread && !waiting && (
              <div role="alert" data-testid="rooms-day-unread" className="campus-alert" data-tone="warning"><AlertCircle size={18} aria-hidden="true" /><span>{t("rooms5.dayUnknown")}</span>
                <button type="button" className="fluent-btn-secondary" onClick={() => void fetchRooms()}>{t("rooms2.9")}</button></div>
            )}
            {(allowed.length > 0 || extraFilters === 0) && (
              <section className="campus-panel rooms-group">
                <header>
                  <div>
                    <h2>{t(free.some((room) => room.booking_mode === "REQUEST") ? "rooms5.freeAny" : "rooms5.freeTitle")} {!waiting && <small>{free.length}</small>}</h2>
                    <p>{waiting ? t("rooms.12") : when}</p>
                  </div>
                  <ul className="room-legend" aria-hidden="true">
                    <li data-slot>{t("rooms5.yourSlot")}</li>
                    <li data-type="CLASS">{t("rooms2.15")}</li>
                    <li data-type="EXAM">{t("rooms2.16")}</li>
                    <li data-type="BOOKING">{t("rooms2.14")}</li>
                  </ul>
                </header>
                {free.length > 0 ? <><RoomDayScale /><ul className="room-rows">{free.map((room) => row(room, true))}</ul></> : <p className="rooms-none">{t(closedText ? "rooms5.closedDay" : unread ? "rooms5.dayUnknown" : allowed.length ? "rooms5.noneFree" : "rooms5.noneYours")}</p>}
              </section>
            )}
            {taken.length > 0 && (
              <section className="campus-panel rooms-group">
                <header><div><h2>{t(closedText || unread ? "rooms6.all" : "rooms5.takenTitle")} <small>{taken.length}</small></h2></div></header>
                <ul className="room-rows">{taken.map((room) => row(room, false))}</ul>
              </section>
            )}
            {others.length > 0 && (
              // A search shows what it found; otherwise fifty rooms the person cannot book stay folded.
              <details key={extraFilters > 0 ? "found" : "all"} className="campus-panel rooms-group" open={extraFilters > 0 || allowed.length === 0}>
                <summary>
                  <span><strong>{t("rooms5.othersTitle")}{"\u00a0"}<small>{others.length}</small></strong><span>{t("rooms4.3")}</span></span>
                  <ChevronDown size={20} aria-hidden="true" />
                </summary>
                <RoomDayScale />
                <ul className="room-rows">{others.map((room) => row(room, false))}</ul>
              </details>
            )}
          </div>
        )}
      </div>}

      {booking && (
        <RoomBookingDialog room={booking} slot={slot} people={seats} onClose={() => setBooking(null)}
          onPick={(roomId, next) => { const other = rooms.find((r) => r.id === roomId); if (other) setBooking(other); setSlot(next); }}
          onBooked={() => { void fetchRooms(); void fetchMine(); }}
          onCheckMine={() => { void fetchMine(); setBooking(null); setPicked("mine"); }} />
      )}
    </div>
  );
}
