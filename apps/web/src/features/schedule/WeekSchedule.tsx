"use client";

import { PageMark } from "@/components/brand/page-mark";
import { useT, type MessageKey } from "@/lib/i18n";
import { Forbidden } from "@/components/Forbidden";
import { IconButton } from "@/components/shared/IconButton";
import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ApiClientError } from "@/lib/api/client";
import { isSessionExpired } from "@/lib/api/session-message";
import { sessionLoginHref } from "@/features/chat/local-session";
import { AlertCircle, CalendarDays, CalendarRange, ChevronLeft, ChevronRight, Download, GraduationCap, Info, MapPin, Pencil, Plus, Trash2, X } from "lucide-react";
import {
  PersonalEventInput,
  problemMessage,
  scheduleApi,
  ScheduleItem,
  scheduleIcsHref,
} from "@/lib/campus-ops-api";
import { examSeasonWeek, vnDaysUntil, vnMondayEpoch } from "@/lib/exam-season";
import { DateInput } from "@/components/shared/DateInput";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { keepFocus, placeInUse } from "@/components/shared/focus";
import { roleGate, useErrorWords, useShellActor, useShellRole } from "@/lib/shell-actor";
import { useFeatureSwitch } from "@/lib/features";
import { useShortcuts } from "@/lib/shortcuts";
import { MiniMonth } from "./MiniMonth";
import { Code } from "@/components/shared/Code";
import { SlotPicker, clockOf } from "./SlotPicker";

// Múi giờ Việt Nam cố định UTC+7 (không DST)
const VN_OFFSET_MS = 7 * 60 * 60 * 1000;

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

function getVnParts(d: Date) {
  const vn = new Date(d.getTime() + VN_OFFSET_MS);
  return {
    year: vn.getUTCFullYear(),
    month: vn.getUTCMonth(),
    date: vn.getUTCDate(),
    day: vn.getUTCDay(),
    hours: vn.getUTCHours(),
    minutes: vn.getUTCMinutes(),
  };
}

function formatIsoWithVnOffset(epochMs: number): string {
  const vn = new Date(epochMs + VN_OFFSET_MS);
  const y = vn.getUTCFullYear();
  const m = pad(vn.getUTCMonth() + 1);
  const d = pad(vn.getUTCDate());
  const h = pad(vn.getUTCHours());
  const min = pad(vn.getUTCMinutes());
  const s = pad(vn.getUTCSeconds());
  return `${y}-${m}-${d}T${h}:${min}:${s}+07:00`;
}

function formatVnTime(isoString: string): string {
  const d = new Date(isoString);
  const vn = new Date(d.getTime() + VN_OFFSET_MS);
  return `${pad(vn.getUTCHours())}:${pad(vn.getUTCMinutes())}`;
}

function formatVnDate(isoString: string): string {
  const d = new Date(isoString);
  const vn = new Date(d.getTime() + VN_OFFSET_MS);
  return `${pad(vn.getUTCDate())}/${pad(vn.getUTCMonth() + 1)}`;
}

function getVnDateKey(isoString: string): string {
  const d = new Date(isoString);
  const vn = new Date(d.getTime() + VN_OFFSET_MS);
  return `${vn.getUTCFullYear()}-${pad(vn.getUTCMonth() + 1)}-${pad(vn.getUTCDate())}`;
}

const DAY_KEYS: MessageKey[] = ["week.28", "week.29", "week.30", "week.31", "week.32", "week.33", "week.34"];
const DAY_SHORT_KEYS: MessageKey[] = ["week.mon", "week.tue", "week.wed", "week.thu", "week.fri", "week.sat", "week.sun"];

const minutesOfDay = (iso: string) => {
  const parts = getVnParts(new Date(iso));
  return parts.hours * 60 + parts.minutes;
};
const overlaps = (a: ScheduleItem, b: ScheduleItem) =>
  new Date(a.starts_at).getTime() < new Date(b.ends_at).getTime() && new Date(b.starts_at).getTime() < new Date(a.ends_at).getTime();

/** Noon in Vietnam on the day "2027-02-18", so the week is the one that contains that date; null for anything else. */
const noonOf = (value: string): Date | null => {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const day = match && new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 5));
  return day && !Number.isNaN(day.getTime()) ? day : null;
};

/** Whole lines of the name that fit a block of the week grid (62 px an hour, styles/screens.css) once the time, the kind, the room and a clash have theirs. */
const nameLines = (hours: number, item: ScheduleItem, clash: boolean, beside: boolean) =>
  Math.max(1, Math.floor((hours * 62 - 35 - (hours >= 2 && item.kind !== "CLASS" ? 18 : 0) - ((item.location_label && !item.not_held) && !beside ? 20 : 0) - (item.not_held || item.planned_at ? 20 : 0) - (clash ? 20 : 0)) / 19));

/** "Thi cuối kỳ — ": an exam is named after its kind first. In a narrow column its colour says that already, so the subject gets the room. */
const leadOf = (item: ScheduleItem) => item.kind === "EXAM" ? item.course_name.match(/^[^—]{1,30}— (?=\S)/)?.[0] ?? "" : "";

/** Entries that share time stand side by side: which lane each one takes, out of how many. `events` is sorted by start. */
function lanesOf(events: ScheduleItem[]): Map<string, { lane: number; lanes: number }> {
  const placed = new Map<string, { lane: number; lanes: number }>();
  let group: ScheduleItem[] = [];
  let groupEnd = 0;
  const close = () => {
    const ends: number[] = [];
    const lanes = group.map((item) => {
      const start = new Date(item.starts_at).getTime();
      const free = ends.findIndex((end) => end <= start);
      const lane = free === -1 ? ends.length : free;
      ends[lane] = new Date(item.ends_at).getTime();
      return lane;
    });
    group.forEach((item, index) => placed.set(item.id, { lane: lanes[index], lanes: ends.length }));
    group = [];
  };
  for (const item of events) {
    const start = new Date(item.starts_at).getTime();
    if (group.length > 0 && start >= groupEnd) close();
    groupEnd = group.length === 0 ? new Date(item.ends_at).getTime() : Math.max(groupEnd, new Date(item.ends_at).getTime());
    group.push(item);
  }
  close();
  return placed;
}

/** What the calendar file holds, from the week on screen: a term and its exams, within the year the server allows. */
const DOWNLOAD_DAYS = 182;

// UAM schedule.view: other accounts have no timetable, so it is not asked for.
const SCHEDULE_ROLES = ["STUDENT", "LECTURER"];

/** The day the address names (a notice of a changed session): told once, and again when a notice is opened while the timetable is on screen.
 *  It leaves the address once the reader has gone on to another week, so the same notice opens its day again.
 *  A part of its own, so that the page is still drawn before the address is read. `week`: the Monday on screen. */
function AskedDay({ week, onDay }: { week: number; onDay: (day: string) => void }) {
  const asked = useSearchParams()?.get("date") ?? "";
  const tell = useRef(onDay);
  useEffect(() => { tell.current = onDay; });
  useEffect(() => { if (asked) tell.current(asked); }, [asked]);
  const shown = useRef("");
  useEffect(() => {
    const day = asked && noonOf(asked);
    if (day && vnMondayEpoch(day.getTime()) === week) { shown.current = asked; return; }
    if (!asked || shown.current !== asked) return;
    shown.current = "";
    const address = new URL(window.location.href);
    address.searchParams.delete("date");
    window.history.replaceState(null, "", address); // without the router's own mark, so that it reads the address again
  }, [asked, week]);
  return null;
}

export function WeekSchedule() {
  const t = useT();
  const gate = roleGate(useShellActor(), SCHEDULE_ROLES);
  const role = useShellRole();
  const canDownload = useFeatureSwitch()("schedule.ics");
  const [refDate, setRefDate] = useState<Date>(() => new Date());
  const [scheduleItems, setScheduleItems] = useState<ScheduleItem[]>([]);
  /** Sessions of these classes that are not held when the timetable said; shown in their place, never counted as something to go to. */
  const [notHeld, setNotHeld] = useState<ScheduleItem[]>([]);
  const [holidays, setHolidays] = useState<{ date: string; name: string; approved: boolean }[]>([]);
  const [upcomingItems, setUpcomingItems] = useState<ScheduleItem[]>([]);
  const [sources, setSources] = useState<string[]>([]);
  // Until the first answer says whose timetable it is, the title goes by the role in the menu.
  const [taught, setTeaching] = useState<boolean | null>(null);
  const teaching = taught ?? role === "lecturer";
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // 403: this account has no schedule (officer, admin). Retrying or adding events cannot help (audit 2026-12-17).
  const [forbidden, setForbidden] = useState(false);
  // Until the first answer, the data-source note keeps its place (every schedule is simulated today); it appearing after the
  // load pushed the whole timetable down (audit 2026-12-17, CLS 0.37).
  const [answered, setAnswered] = useState(false);
  // Exam season: the page opened on a week with no lesson and moved once to the week of the nearest exam. Holds the
  // Monday of the real week it left, for the note; "Hôm nay" or any week button clears it and never moves again.
  const said = useErrorWords(errorMessage);
  const [examJumpFrom, setExamJumpFrom] = useState<number | null>(null);
  const [skippedPersonal, setSkippedPersonal] = useState(0);
  const autoJumpRef = useRef(true);
  // Only the latest request may fill the grid: an answer for a week already left (a jump, quick clicks) is dropped.
  const requestSeq = useRef(0);

  // Dialog state
  const [isDialogOpen, setIsDialogOpen] = useState<boolean>(false);
  const [editingItem, setEditingItem] = useState<ScheduleItem | null>(null);
  const [formTitle, setFormTitle] = useState("");
  const [formDate, setFormDate] = useState("");
  const [formStartTime, setFormStartTime] = useState("");
  const [formEndTime, setFormEndTime] = useState("");
  const [formLocation, setFormLocation] = useState("");
  const [formNote, setFormNote] = useState("");
  const [timeError, setTimeError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(0); // counts changes, so the month beside the week reads itself again

  // The entry whose full details are open
  const [openItem, setOpenItem] = useState<ScheduleItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const confirm = useConfirm();

  const mondayEpoch = vnMondayEpoch(refDate.getTime());
  const nextMondayEpoch = mondayEpoch + 7 * 86400000;

  // The label is the dates only: an ISO week number ("Tuần 52") reads like the week of the semester, which it is not.
  const monVn = new Date(mondayEpoch + VN_OFFSET_MS);
  const sunVn = new Date(mondayEpoch + 6 * 86400000 + VN_OFFSET_MS);
  const weekLabel = `${pad(monVn.getUTCDate())}/${pad(monVn.getUTCMonth() + 1)} – ${pad(sunVn.getUTCDate())}/${pad(sunVn.getUTCMonth() + 1)}/${sunVn.getUTCFullYear()}`;

  // Chuẩn bị 7 ngày
  const nowParts = getVnParts(new Date());
  const todayKey = `${nowParts.year}-${pad(nowParts.month + 1)}-${pad(nowParts.date)}`;

  const weekDays = DAY_KEYS.map((dayKey, idx) => {
    const dayEpoch = mondayEpoch + idx * 86400000;
    const vn = new Date(dayEpoch + VN_OFFSET_MS);
    const key = `${vn.getUTCFullYear()}-${pad(vn.getUTCMonth() + 1)}-${pad(vn.getUTCDate())}`;
    const dateFormatted = `${pad(vn.getUTCDate())}/${pad(vn.getUTCMonth() + 1)}`;
    const events = [...scheduleItems, ...notHeld]
      .filter((item) => getVnDateKey(item.starts_at) === key)
      .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());
    return {
      dayName: t(dayKey),
      dayShort: t(DAY_SHORT_KEYS[idx]),
      key,
      dateFormatted,
      isToday: key === todayKey,
      events,
      holiday: holidays.find((h) => h.date === key),
    };
  });

  const loadData = useCallback(async () => {
    if (gate === "wait") return;
    if (gate === "deny") {
      setForbidden(true);
      setErrorMessage(t("week.59"));
      setIsLoading(false);
      setAnswered(true);
      return;
    }
    const request = ++requestSeq.current;
    // A superseded answer, or one that moves the page to another week, leaves the loading state to the next request.
    let handedOver = false;
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const fromIso = formatIsoWithVnOffset(mondayEpoch);
      const toIso = formatIsoWithVnOffset(nextMondayEpoch);

      const now = new Date();
      const in30DaysEpoch = now.getTime() + 30 * 86400000;
      const upcomingFromIso = formatIsoWithVnOffset(now.getTime());
      const upcomingToIso = formatIsoWithVnOffset(in30DaysEpoch);

      const [weekRes, upcomingRes] = await Promise.all([
        scheduleApi.list(fromIso, toIso),
        scheduleApi.list(upcomingFromIso, upcomingToIso),
      ]);
      if (request !== requestSeq.current) {
        handedOver = true;
        return;
      }

      const sortedUpcoming = (upcomingRes.items || []).slice().sort(
        (a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime()
      );
      if (autoJumpRef.current) {
        autoJumpRef.current = false;
        const examWeek = examSeasonWeek(weekRes.items || [], sortedUpcoming, mondayEpoch);
        if (examWeek !== null) {
          handedOver = true;
          setExamJumpFrom(mondayEpoch);
          setSkippedPersonal((weekRes.items || []).filter((item) => item.kind === "PERSONAL").length);
          setRefDate(new Date(examWeek));
          return;
        }
      }

      setScheduleItems(weekRes.items || []);
      setNotHeld(weekRes.not_held || []);
      setSources(weekRes.sources || []);
      setTeaching(weekRes.view === "TEACHING");
      setHolidays(weekRes.holidays || []);
      setUpcomingItems(sortedUpcoming);
    } catch (err) {
      if (request !== requestSeq.current) {
        handedOver = true;
        return;
      }
      setForbidden(err instanceof ApiClientError && err.problem.status === 403);
      setErrorMessage(problemMessage(err, t("week.35")));
    } finally {
      if (!handedOver) {
        setIsLoading(false);
        setAnswered(true);
      }
    }
  }, [mondayEpoch, nextMondayEpoch, gate]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Điều hướng tuần: the person chose a week, so exam season never moves the page again.
  const leaveExamJump = () => {
    autoJumpRef.current = false;
    setExamJumpFrom(null);
  };
  const handlePrevWeek = () => {
    leaveExamJump();
    setRefDate((prev) => new Date(prev.getTime() - 7 * 86400000));
  };
  const handleNextWeek = () => {
    leaveExamJump();
    setRefDate((prev) => new Date(prev.getTime() + 7 * 86400000));
  };
  const handleJumpToDate = (value: string) => {
    const day = noonOf(value);
    if (!day) return;
    leaveExamJump();
    setRefDate(day);
  };
  const handleToday = () => {
    leaveExamJump();
    setRefDate(new Date());
  };

  // Quản lý Dialog
  /** The words the form was opened with; what differs from them was typed here and is not saved yet. */
  const openedWith = useRef("");
  const openCreateDialog = (day?: string, minutes = 8 * 60) => {
    openedWith.current = JSON.stringify(["", "", ""]);
    setEditingItem(null);
    setFormTitle("");
    // The week on screen is the one being planned: today when it is this week, otherwise its Monday.
    setFormDate(day ?? (weekDays.some((item) => item.isToday) ? todayKey : weekDays[0].key));
    setFormStartTime(clockOf(minutes));
    setFormEndTime(clockOf(Math.min(minutes + 90, 23 * 60 + 59)));
    setFormLocation("");
    setFormNote("");
    setTimeError(null);
    setFormError(null);
    setIsDialogOpen(true);
  };

  const openEditDialog = (item: ScheduleItem) => {
    openedWith.current = JSON.stringify([item.course_name, item.location_label || "", item.note || ""]);
    setOpenItem(null);
    setEditingItem(item);
    setFormTitle(item.course_name);
    setFormDate(getVnDateKey(item.starts_at));
    setFormStartTime(formatVnTime(item.starts_at));
    setFormEndTime(formatVnTime(item.ends_at));
    setFormLocation(item.location_label || "");
    setFormNote(item.note || "");
    setTimeError(null);
    setFormError(null);
    setIsDialogOpen(true);
  };

  const closeDialog = useCallback(() => {
    setIsDialogOpen(false);
    setEditingItem(null);
    setTimeError(null);
    setFormError(null);
  }, []);
  /** Esc and the close buttons: typed words are not thrown away without a question. */
  const leaveDialog = async () => {
    if (JSON.stringify([formTitle, formLocation, formNote]) !== openedWith.current
      && !await confirm({ title: t("week.closeTitle"), description: t("rec.leaveText"), confirmLabel: t("week.closeYes"), cancelLabel: t("week.closeStay"), destructive: true })) return;
    closeDialog();
  };

  const handleStartTimeChange = (val: string) => {
    setFormStartTime(val);
    if (formEndTime && val && formEndTime <= val) {
      setTimeError(t("week.9"));
    } else {
      setTimeError(null);
    }
  };

  const handleEndTimeChange = (val: string) => {
    setFormEndTime(val);
    if (formStartTime && val && val <= formStartTime) {
      setTimeError(t("week.9"));
    } else {
      setTimeError(null);
    }
  };

  const handleSaveEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formTitle.trim()) {
      setFormError(t("week.36"));
      return;
    }
    if (formTitle.trim().length > 120) {
      setFormError(t("week.37"));
      return;
    }
    if (!formDate || !formStartTime || !formEndTime) {
      setFormError(t("week.38"));
      return;
    }
    if (formEndTime <= formStartTime) {
      setTimeError(t("week.9"));
      return;
    }

    setIsSaving(true);
    setFormError(null);
    try {
      const starts_at = `${formDate}T${formStartTime}:00+07:00`;
      const ends_at = `${formDate}T${formEndTime}:00+07:00`;
      const body: PersonalEventInput = {
        title: formTitle.trim(),
        starts_at,
        ends_at,
        location: formLocation.trim() || undefined,
        note: formNote.trim() || undefined,
      };

      if (editingItem) {
        await scheduleApi.update(editingItem.id, body);
      } else {
        await scheduleApi.create(body);
      }

      window.dispatchEvent(new Event("campus:notifications-changed"));
      closeDialog();
      setSaved((n) => n + 1);
      await loadData();
    } catch (err) {
      setFormError(problemMessage(err, t("week.39")));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteItem = async (id: string, title: string) => {
    setOpenItem(null);
    if (!(await confirm({ title: t("week.19"), description: title, confirmLabel: t("week.22"), destructive: true }))) return;
    setIsDeleting(true);
    const place = placeInUse();
    try {
      await scheduleApi.remove(id);
      keepFocus(place); // the card that opened the dialog goes with the event
      window.dispatchEvent(new Event("campus:notifications-changed"));
      setSaved((n) => n + 1);
      await loadData();
    } catch (err) {
      setErrorMessage(problemMessage(err, t("week.40")));
    } finally {
      setIsDeleting(false);
    }
  };

  useShortcuts({ ArrowLeft: handlePrevWeek, ArrowRight: handleNextWeek, t: handleToday }, !forbidden);
  // "/schedule?add=1" (the search panel's "Thêm sự kiện vào lịch") opens the form once the week is known.
  useEffect(() => {
    if (!answered || forbidden || new URLSearchParams(window.location.search).get("add") !== "1") return;
    window.history.replaceState(null, "", window.location.pathname);
    openCreateDialog(todayKey); // asked from elsewhere: today, whichever week the calendar opened on
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, with the week that was just answered
  }, [answered, forbidden]);

  const examItems = upcomingItems.filter((i) => i.kind === "EXAM");
  // A student's exams have their own list, so the other one never repeats them. A lecturer has one list, with the exams they watch.
  const nextItems = upcomingItems.filter((i) => teaching || i.kind !== "EXAM").slice(0, 4);
  const nearest = upcomingItems.find((item) => new Date(item.starts_at).getTime() >= nextMondayEpoch);
  const isCurrentWeek = weekDays.some((day) => day.isToday);
  const simulated = sources.includes("LOCAL_SYNTHETIC");

  // Hours the grid covers: the teaching day, stretched when an entry starts earlier or ends later.
  const firstHour = Math.min(7, ...[...scheduleItems, ...notHeld].map((item) => Math.floor(minutesOfDay(item.starts_at) / 60)));
  const lastHour = Math.min(24, Math.max(17, ...[...scheduleItems, ...notHeld].map((item) => Math.ceil(minutesOfDay(item.ends_at) / 60))));
  const hours = Array.from({ length: lastHour - firstHour }, (_, index) => firstHour + index);
  const nowHour = nowParts.hours + nowParts.minutes / 60;

  const kindLabel = (kind: ScheduleItem["kind"]) => t(kind === "EXAM" ? (teaching ? "week.duty" : "week.17") : kind === "PERSONAL" ? "week.18" : teaching ? "week.teachingSession" : "week.16");
  const courseCode = (item: ScheduleItem) => (item.kind !== "PERSONAL" && item.course_code !== "CÁ NHÂN" ? item.course_code : "");
  const clashesOf = (item: ScheduleItem, among: ScheduleItem[]) => item.not_held ? [] : among.filter((other) => other.id !== item.id && !other.not_held && overlaps(item, other));
  /** What became of a session: off, made up or moved, with the other day when there is one. */
  const changeOf = (item: ScheduleItem) => {
    const other = item.not_held ? item.held?.starts_at : item.planned_at;
    const words = other && { date: formatVnDate(other), time: formatVnTime(other) };
    if (item.not_held) return words ? t(item.made_up ? "week.offTo" : "week.movedTo", words) : t("week.off");
    return words ? t(item.made_up ? "week.insteadOf" : "week.movedFrom", words) : "";
  };
  const openWeekOf = (item: ScheduleItem) => { leaveExamJump(); setRefDate(new Date(item.starts_at)); };
  const showPicker = (event: React.MouseEvent<HTMLInputElement>) => {
    // Browsers without showPicker still open their own picker from the field.
    try { event.currentTarget.showPicker?.(); } catch { /* the picker is already open or not allowed here */ }
  };

  const upcomingRow = (item: ScheduleItem) => {
    const daysLeft = vnDaysUntil(item.starts_at, Date.now());
    const parts = getVnParts(new Date(item.starts_at));
    return (
      <li key={item.id}>
        <button type="button" className="week-next" data-kind={item.kind} onClick={() => openWeekOf(item)}
          aria-label={t("week.openWeek", { name: item.course_name, date: formatVnDate(item.starts_at), time: formatVnTime(item.starts_at) })} aria-describedby={`exam-what-${item.id} exam-when-${item.id}`}>
          <span className="campus-date-chip"><small>{t(DAY_KEYS[(parts.day + 6) % 7])}</small><strong>{formatVnDate(item.starts_at)}</strong></span>
          <span className="week-next-what">
            <strong>{item.course_name}</strong>
            <span id={`exam-what-${item.id}`}>{formatVnTime(item.starts_at)} – {formatVnTime(item.ends_at)}{item.location_label && <> · <Code>{item.location_label}</Code></>}</span>
          </span>
          <span className="week-next-when" id={`exam-when-${item.id}`}>{daysLeft <= 0 ? t("weekx.4") : t("weekx.5", { n: daysLeft })}</span>
        </button>
      </li>
    );
  };

  return (
    <div className="campus-page week min-w-0">
      <Suspense fallback={null}><AskedDay week={mondayEpoch} onDay={handleJumpToDate} /></Suspense>
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />{t(teaching ? "rooms4.23" : "week.1")}</h1>
          {(simulated || !answered) && (
            <p role={answered ? "note" : undefined} aria-hidden={answered ? undefined : true} className={"campus-data-note" + (answered ? "" : " invisible")}>
              <Info size={16} aria-hidden="true" />{t(teaching ? "rooms4.25" : "week.11")}
            </p>
          )}
        </div>
        {!forbidden && (
          <div className="week-actions">
            {canDownload && (
              <a className="fluent-btn-secondary" download title={t("week.downloadHelp")}
                href={scheduleIcsHref(formatIsoWithVnOffset(mondayEpoch), formatIsoWithVnOffset(mondayEpoch + DOWNLOAD_DAYS * 86400000))}>
                <Download size={18} aria-hidden="true" />{t("week.download")}
              </a>
            )}
            <button type="button" data-testid="add-event-button" onClick={() => openCreateDialog()} className="fluent-btn-primary">
              <Plus size={18} aria-hidden="true" />{t("week.10")}
            </button>
          </div>
        )}
      </header>

      {forbidden && <Forbidden title={errorMessage ?? t("week.59")} />}
      {!forbidden && <div className="week-layout">
        <section data-testid="week-schedule" className="week-section" aria-label={t(teaching ? "rooms4.23" : "week.1")}>
          <div className="campus-panel week-panel">
            <div className="week-bar">
              <div className="week-steps">
                <IconButton label={t("week.12")} variant="outline" icon={<ChevronLeft size={20} />} data-testid="week-prev" onClick={handlePrevWeek} />
                <button type="button" data-testid="week-today" className="fluent-btn-secondary" disabled={isCurrentWeek} onClick={handleToday}>{t("week.4")}</button>
                <IconButton label={t("week.13")} variant="outline" icon={<ChevronRight size={20} />} data-testid="week-next" onClick={handleNextWeek} />
              </div>
              {/* The dates are the control: the whole label opens the date picker. */}
              <label className="week-label">
                <span aria-live="polite">{weekLabel}</span>
                <CalendarDays size={18} aria-hidden="true" />
                <input type="date" aria-label={t("week.58")} data-testid="week-jump" onClick={showPicker} onChange={(event) => handleJumpToDate(event.target.value)} />
              </label>
              <ul className="week-legend" aria-hidden="true">
                <li data-kind="CLASS">{kindLabel("CLASS")}</li>
                {(!teaching || examItems.length > 0) && <li data-kind="EXAM">{kindLabel("EXAM")}</li>}
                <li data-kind="PERSONAL">{t("week.18")}</li>
              </ul>
            </div>

            {examJumpFrom !== null && answered && (
              <p data-testid="exam-season-note" role="status" className="week-note" data-kind="EXAM">
                <GraduationCap size={18} aria-hidden="true" />
                <span>{t(teaching ? "week.dutyWeek" : "week.56", { from: formatVnDate(new Date(examJumpFrom).toISOString()) })}{skippedPersonal > 0 ? " " + t("week.57", { n: skippedPersonal }) : ""}</span>
              </p>
            )}

            {isLoading && (
              // About the height of the week grid, so the page does not jump when the data arrives (layout shift).
              <div role="status" className="week-loading">
                <span className="sr-only">{t("week.3")}</span>
                <div aria-hidden="true">{DAY_KEYS.map((key) => <span key={key} className="campus-skeleton" />)}</div>
              </div>
            )}

            {!isLoading && errorMessage && (
              <div role="alert" className="week-message">
                <AlertCircle size={28} aria-hidden="true" />
                <p>{said}</p>
                {isSessionExpired(errorMessage)
                  ? <a className="fluent-btn-primary" href={sessionLoginHref()}>{t("asx.signIn")}</a>
                  : <button type="button" className="fluent-btn-secondary" onClick={() => void loadData()}>{t("week.14")}</button>}
              </div>
            )}

            {!isLoading && !errorMessage && (
              <>
                <nav className="week-strip" aria-label={t("week.days")}>
                  {weekDays.map((day) => (
                    <button key={day.key} type="button" aria-current={day.isToday ? "date" : undefined}
                      aria-label={t("week.dayCount", { day: day.dayName, date: day.dateFormatted, n: day.events.filter((item) => !item.not_held).length })}
                      onClick={() => document.getElementById(`week-day-${day.key}`)?.scrollIntoView({ block: "start", behavior: "smooth" })}>
                      <small>{day.dayShort}</small>
                      <strong>{Number(day.key.slice(8))}</strong>
                      <span className="week-dots">{day.events.filter((item) => !item.not_held).slice(0, 3).map((item) => <i key={item.id} data-kind={item.kind} />)}</span>
                    </button>
                  ))}
                </nav>

                {scheduleItems.length + notHeld.length === 0 && (
                  <div className="week-empty" role="status">
                    <CalendarRange size={28} aria-hidden="true" />
                    <p>{t("week.15")}</p>
                    {nearest && <button type="button" className="fluent-btn-secondary" onClick={() => openWeekOf(nearest)}>{t("week.nearest", { name: nearest.course_name, date: formatVnDate(nearest.starts_at) })}</button>}
                  </div>
                )}

                <div className="week-grid" data-empty={scheduleItems.length + notHeld.length === 0 || undefined} data-holiday={weekDays.some((day) => day.holiday) || undefined} style={{ "--hours": hours.length } as React.CSSProperties}>
                  <div className="week-hours" aria-hidden="true">{hours.map((hour) => <span key={hour}>{pad(hour)}:00</span>)}</div>
                  {weekDays.map((day) => {
                    const lanes = lanesOf(day.events);
                    return (
                      <div key={day.key} id={`week-day-${day.key}`} className="week-day" data-today={day.isToday || undefined} data-off={day.holiday ? true : undefined} data-free={day.events.length === 0 || undefined}>
                        {/* h2, so each event title (h3) sits under its day instead of jumping h1 -> h4 (audit 2026-12-17) */}
                        <h2>
                          <span>{day.dayName}</span>
                          <strong>{day.dateFormatted}</strong>
                          {day.isToday && <em>{t("week.4")}</em>}
                          {day.holiday && (
                            <span data-testid={`schedule-holiday-${day.key}`} className="week-holiday" title={day.holiday.approved ? undefined : t("week.53")}>
                              {t("week.52", { name: day.holiday.name })}{day.holiday.approved ? "" : " *"}
                            </span>
                          )}
                        </h2>
                        <div className="week-slots">
                          <SlotPicker firstHour={firstHour} hours={hours.length} onPick={(minutes) => openCreateDialog(day.key, minutes)} />
                          {day.isToday && nowHour >= firstHour && nowHour <= lastHour && <i className="week-now" aria-hidden="true" style={{ "--at": nowHour - firstHour } as React.CSSProperties} />}
                          {day.events.length === 0 && <p className="week-free">{t("week.5")}</p>}
                          {day.events.map((item) => {
                            // Another entry the same day that shares any minute with this one (an exam during a class, a personal plan over a lesson).
                            const clashes = clashesOf(item, day.events), lead = leadOf(item);
                            const from = minutesOfDay(item.starts_at) / 60 - firstHour;
                            const length = Math.max(0.5, (new Date(item.ends_at).getTime() - new Date(item.starts_at).getTime()) / 3600000);
                            const { lane, lanes: count } = lanes.get(item.id) ?? { lane: 0, lanes: 1 };
                            return (
                              <div key={item.id} data-testid={`schedule-event-${item.id}`} data-kind={item.kind} data-not-held={item.not_held} data-clash={clashes.length > 0 || undefined} data-short={length < 2 || undefined} data-beside={count > 1 || undefined} className="week-event"
                                style={{ "--from": from, "--length": Math.min(length, hours.length - from), "--lane": lane, "--lanes": count, "--lines": nameLines(length, item, clashes.length > 0, count > 1) } as React.CSSProperties}>
                                <p className="week-event-time"><b>{formatVnTime(item.starts_at)}</b><i> – </i><span>{formatVnTime(item.ends_at)}</span></p>
                                <div className="week-event-body">
                                  <p className={item.kind === "CLASS" ? "sr-only" : "week-event-kind"}>{kindLabel(item.kind)}</p>
                                  <h3><button type="button" onClick={() => setOpenItem(item)}><span className="week-event-name">{lead && <span className="week-event-lead" data-same={lead.startsWith(kindLabel(item.kind)) || undefined}>{lead}</span>}{item.course_name.slice(lead.length)}</span></button></h3>
                                  {changeOf(item) && <p className="week-event-change">{changeOf(item)}</p>}
                                  {item.location_label && !item.not_held && <p className="week-event-place"><MapPin size={14} aria-hidden="true" /><Code>{item.location_label}</Code></p>}
                                  {clashes.length > 0 && (
                                    <p data-testid={`schedule-conflict-${item.id}`} className="week-event-clash" title={t("week.55", { names: clashes.map((c) => c.course_name).join(", ") })}>
                                      {t("week.54")}: {clashes.map((c) => c.course_name).join(", ")}
                                    </p>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {weekDays.some((day) => day.holiday && !day.holiday.approved) && (
                  <p data-testid="schedule-holiday-note" className="campus-data-note week-foot">* {t("week.53")}</p>
                )}
              </>
            )}
          </div>
        </section>

        {answered && (
          <div data-testid="upcoming-panel" className="week-upcoming">
            <MiniMonth monday={mondayEpoch} today={todayKey} version={saved} onPick={handleJumpToDate} />
            {/* A lecturer's teaching view has no exams of their own. */}
            {!teaching && !(errorMessage && examItems.length === 0) && (
              <section className="campus-panel">
                <h2>{t("week.8")}</h2>
                {examItems.length === 0 ? <p className="week-none">{t("week.25")}</p> : <ul>{examItems.map(upcomingRow)}</ul>}
              </section>
            )}
            {(teaching || nextItems.length > 0 || examItems.length === 0) && !(errorMessage && nextItems.length === 0) && (
              <section className="campus-panel">
                <h2>{t("week.6")}</h2>
                {nextItems.length === 0 ? <p className="week-none">{t("week.24")}</p> : <ul>{nextItems.map(upcomingRow)}</ul>}
              </section>
            )}
          </div>
        )}
      </div>}

      {/* Everything about one entry, with edit and delete when it is the person's own */}
      <AccessibleDialog open={openItem !== null} onClose={() => setOpenItem(null)} labelledBy="week-detail-title" className="campus-sheet" testId="event-detail">
        {openItem && (
          <>
            <div className="campus-sheet-head">
              <div>
                <p className="campus-sheet-kind" data-kind={openItem.kind}>{kindLabel(openItem.kind)}</p>
                <h2 id="week-detail-title">{openItem.course_name}</h2>
              </div>
              <IconButton label={t("week.45")} icon={<X size={20} />} onClick={() => setOpenItem(null)} />
            </div>
            <dl className="campus-facts">
              {changeOf(openItem) && <div><dt>{t("week.change")}</dt><dd>{changeOf(openItem)}{openItem.held && <> · {formatVnTime(openItem.held.starts_at)} – {formatVnTime(openItem.held.ends_at)}, <Code>{openItem.held.location_label}</Code> <button type="button" className="campus-text-button" onClick={() => { const day = getVnDateKey(openItem.held!.starts_at); setOpenItem(null); handleJumpToDate(day); }}>{t("week.seeHeld")}</button></>}</dd></div>}
              <div><dt>{t(openItem.not_held ? "week.planned" : "week.when")}</dt><dd>{t(DAY_KEYS[(getVnParts(new Date(openItem.starts_at)).day + 6) % 7])}, {formatVnDate(openItem.starts_at)}, {formatVnTime(openItem.starts_at)} – {formatVnTime(openItem.ends_at)}</dd></div>
              {openItem.location_label && <div><dt>{t("week.26")}</dt><dd><Code>{openItem.location_label}</Code></dd></div>}
              {courseCode(openItem) && <div><dt>{t("week.code")}</dt><dd>{courseCode(openItem)}</dd></div>}
              {openItem.kind !== "PERSONAL" && openItem.instructor_display_name && <div><dt>{t("week.lecturer")}</dt><dd>{openItem.instructor_display_name}</dd></div>}
              {openItem.note && <div><dt>{t("week.27")}</dt><dd>{openItem.note}</dd></div>}
              {clashesOf(openItem, scheduleItems).length > 0 && <div data-tone="danger"><dt>{t("week.54")}</dt><dd>{clashesOf(openItem, scheduleItems).map((c) => c.course_name).join(", ")}</dd></div>}
            </dl>
            {openItem.kind === "PERSONAL" && openItem.editable && (
              <div className="campus-sheet-foot">
                <button type="button" className="campus-text-button" data-tone="danger" disabled={isDeleting} onClick={() => void handleDeleteItem(openItem.id, openItem.course_name)}><Trash2 size={18} aria-hidden="true" />{t("week.22")}</button>
                <button type="button" className="fluent-btn-primary" onClick={() => openEditDialog(openItem)}><Pencil size={18} aria-hidden="true" />{t("week.21")}</button>
              </div>
            )}
          </>
        )}
      </AccessibleDialog>

      <AccessibleDialog closeOnBackdrop={false} open={isDialogOpen} onClose={() => void leaveDialog()} labelledBy="event-dialog-title" className="campus-sheet" testId="event-dialog">
        <div className="campus-sheet-head">
          <h2 id="event-dialog-title">{editingItem ? t("week.43") : t("week.44")}</h2>
          <IconButton label={t("week.45")} icon={<X size={20} />} onClick={() => void leaveDialog()} />
        </div>
        <form noValidate onSubmit={(e) => void handleSaveEvent(e)} className="campus-form">
          <div className="campus-field">
            <label htmlFor="event-title">{t("weekx.6")}</label>
            <input id="event-title" data-autofocus type="text" maxLength={120} required value={formTitle} onChange={(e) => { setFormTitle(e.target.value); setFormError(null); }} placeholder={t("week.46")} />
          </div>
          <div className="campus-field">
            <label htmlFor="event-date">{t("weekx.7")}</label>
            <DateInput id="event-date" required value={formDate} onChange={(e) => setFormDate(e.target.value)} />
          </div>
          <div className="campus-form-row">
            <div className="campus-field">
              <label htmlFor="event-start-time">{t("weekx.8")}</label>
              <DateInput id="event-start-time" type="time" required value={formStartTime} onChange={(e) => handleStartTimeChange(e.target.value)} />
            </div>
            <div className="campus-field">
              <label htmlFor="event-end-time">{t("weekx.9")}</label>
              <DateInput id="event-end-time" type="time" required value={formEndTime} onChange={(e) => handleEndTimeChange(e.target.value)} aria-invalid={timeError ? true : undefined} aria-describedby={timeError ? "event-time-error" : undefined} />
            </div>
          </div>
          {timeError && <p id="event-time-error" role="alert" className="campus-field-error">{timeError}</p>}
          <div className="campus-field">
            <label htmlFor="event-location">{t("week.26")} <small>{t("week.optional")}</small></label>
            <input id="event-location" type="text" maxLength={120} value={formLocation} onChange={(e) => setFormLocation(e.target.value)} placeholder={t("week.47")} />
          </div>
          <div className="campus-field">
            <label htmlFor="event-note">{t("week.27")} <small>{t("week.optional")}</small></label>
            <textarea id="event-note" maxLength={500} value={formNote} onChange={(e) => setFormNote(e.target.value)} placeholder={t("week.48")} rows={3} />
          </div>
          {formError && <p role="alert" className="campus-field-error">{formError}</p>}
          <div className="campus-sheet-foot">
            <button type="button" onClick={() => void leaveDialog()} className="fluent-btn-secondary">{t("week.20")}</button>
            <button type="submit" data-testid="event-save-button" disabled={isSaving} className="fluent-btn-primary">{isSaving ? t("week.49") : editingItem ? t("week.50") : t("week.51")}</button>
          </div>
        </form>
      </AccessibleDialog>
    </div>
  );
}
