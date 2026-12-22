"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import { IconButton } from "@/components/shared/IconButton";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError } from "@/lib/api/client";
import {
  AlertCircle,
  AlertTriangle,
  BookOpen,
  Calendar,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock,
  Edit2,
  GraduationCap,
  MapPin,
  Plus,
  RefreshCw,
  Trash2,
  User,
  X,
} from "lucide-react";
import {
  PersonalEventInput,
  problemMessage,
  scheduleApi,
  ScheduleItem,
  ScheduleKind,
} from "@/lib/campus-ops-api";
import { examSeasonWeek, vnDaysUntil, vnMondayEpoch } from "@/lib/exam-season";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { roleGate, useShellActor } from "@/lib/shell-actor";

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

// UAM schedule.view: other accounts have no timetable, so it is not asked for.
const SCHEDULE_ROLES = ["STUDENT", "LECTURER"];

export function WeekSchedule() {
  const t = useT();
  const gate = roleGate(useShellActor(), SCHEDULE_ROLES);
  const [refDate, setRefDate] = useState<Date>(() => new Date());
  const [scheduleItems, setScheduleItems] = useState<ScheduleItem[]>([]);
  const [holidays, setHolidays] = useState<{ date: string; name: string; approved: boolean }[]>([]);
  const [upcomingItems, setUpcomingItems] = useState<ScheduleItem[]>([]);
  const [sources, setSources] = useState<string[]>([]);
  const [teaching, setTeaching] = useState(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // 403: this account has no schedule (officer, admin). Retrying or adding events cannot help (audit 2026-12-17).
  const [forbidden, setForbidden] = useState(false);
  // Until the first answer, the data-source note keeps its place (every schedule is simulated today); it appearing after the
  // load pushed the whole timetable down (audit 2026-12-17, CLS 0.37).
  const [answered, setAnswered] = useState(false);
  // Exam season: the page opened on a week with no lesson and moved once to the week of the nearest exam. Holds the
  // Monday of the real week it left, for the note; "Hôm nay" or any week button clears it and never moves again.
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

  // Card inline deletion state
  const [isDeleting, setIsDeleting] = useState(false);
  const confirm = useConfirm();

  const dialogTriggerRef = useRef<HTMLElement | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);

  const mondayEpoch = vnMondayEpoch(refDate.getTime());
  const nextMondayEpoch = mondayEpoch + 7 * 86400000;

  // Tính số tuần ISO & nhãn tuần
  const thuEpoch = mondayEpoch + 3 * 86400000;
  const thuVn = new Date(thuEpoch + VN_OFFSET_MS);
  const thuYear = thuVn.getUTCFullYear();
  const jan4Utc = Date.UTC(thuYear, 0, 4);
  const jan4Day = new Date(jan4Utc).getUTCDay() || 7;
  const week1MonUtc = jan4Utc - (jan4Day - 1) * 86400000;
  const thuUtc = Date.UTC(thuYear, thuVn.getUTCMonth(), thuVn.getUTCDate());
  const weekNumber = Math.floor((thuUtc - week1MonUtc) / 86400000 / 7) + 1;

  const monVn = new Date(mondayEpoch + VN_OFFSET_MS);
  const sunVn = new Date(mondayEpoch + 6 * 86400000 + VN_OFFSET_MS);
  const weekLabel = `${t("weekx.1", { n: weekNumber })} · ${pad(monVn.getUTCDate())}/${pad(monVn.getUTCMonth() + 1)} – ${pad(sunVn.getUTCDate())}/${pad(sunVn.getUTCMonth() + 1)}/${sunVn.getUTCFullYear()}`;

  // Chuẩn bị 7 ngày
  const nowParts = getVnParts(new Date());
  const todayKey = `${nowParts.year}-${pad(nowParts.month + 1)}-${pad(nowParts.date)}`;

  const weekDays = DAY_KEYS.map((dayKey, idx) => {
    const dayEpoch = mondayEpoch + idx * 86400000;
    const vn = new Date(dayEpoch + VN_OFFSET_MS);
    const key = `${vn.getUTCFullYear()}-${pad(vn.getUTCMonth() + 1)}-${pad(vn.getUTCDate())}`;
    const dateFormatted = `${pad(vn.getUTCDate())}/${pad(vn.getUTCMonth() + 1)}`;
    const events = scheduleItems
      .filter((item) => getVnDateKey(item.starts_at) === key)
      .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());
    return {
      dayName: t(dayKey),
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
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return;
    leaveExamJump();
    // Noon in Vietnam on the chosen day, so the week is the one that contains that date.
    setRefDate(new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 5)));
  };
  const handleToday = () => {
    leaveExamJump();
    setRefDate(new Date());
  };

  // Quản lý Dialog
  const openCreateDialog = (e: React.MouseEvent<HTMLElement>) => {
    dialogTriggerRef.current = e.currentTarget;
    setEditingItem(null);
    setFormTitle("");
    const parts = getVnParts(new Date());
    setFormDate(`${parts.year}-${pad(parts.month + 1)}-${pad(parts.date)}`);
    setFormStartTime("08:00");
    setFormEndTime("09:30");
    setFormLocation("");
    setFormNote("");
    setTimeError(null);
    setFormError(null);
    setIsDialogOpen(true);
  };

  const openEditDialog = (item: ScheduleItem, e: React.MouseEvent<HTMLElement>) => {
    dialogTriggerRef.current = e.currentTarget;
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
    setTimeout(() => {
      dialogTriggerRef.current?.focus();
    }, 0);
  }, []);

  useEffect(() => {
    if (!isDialogOpen) return;
    // Move keyboard focus into the modal so screen-reader and keyboard users start inside it (WCAG 2.4.3).
    dialogRef.current?.querySelector<HTMLElement>("input, select, textarea")?.focus();
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        closeDialog();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isDialogOpen, closeDialog]);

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
      await loadData();
    } catch (err) {
      setFormError(problemMessage(err, t("week.39")));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteItem = async (id: string, title: string) => {
    if (!(await confirm({ title: t("week.19"), description: title, confirmLabel: t("week.22"), destructive: true }))) return;
    setIsDeleting(true);
    try {
      await scheduleApi.remove(id);
      window.dispatchEvent(new Event("campus:notifications-changed"));
      await loadData();
    } catch (err) {
      setErrorMessage(problemMessage(err, t("week.40")));
    } finally {
      setIsDeleting(false);
    }
  };

  const nextItems = upcomingItems.slice(0, 4);
  const examItems = upcomingItems.filter((i) => i.kind === "EXAM");

  return (
    <div className="campus-page min-w-0 space-y-6">
      {/* Tiêu đề trang */}
      <header className="campus-page-heading">
        <div data-eyebrow={t("weekx.2")}>
          <h1 className="text-2xl font-semibold">{t(teaching ? "rooms4.23" : "week.1")}</h1>
          <p>{t(teaching ? "rooms4.24" : "week.2")}</p>
        </div>
        {!forbidden && <nav>
          <button
            type="button"
            data-testid="add-event-button"
            onClick={openCreateDialog}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 py-2.5 text-sm font-medium text-[var(--color-on-primary)] transition-colors hover:bg-[var(--color-primary-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
          >
            <Plus className="h-4 w-4 shrink-0" aria-hidden="true" />
            {t("week.10")}
          </button>
        </nav>}
      </header>

      {/* Banner dữ liệu mô phỏng nếu có LOCAL_SYNTHETIC */}
      {(sources.includes("LOCAL_SYNTHETIC") || !answered) && (
        <div
          role={answered ? "note" : undefined}
          aria-hidden={answered ? undefined : true}
          className={"flex items-start gap-3 rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-4 text-sm text-[var(--text-secondary)]" + (answered ? "" : " invisible")}
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-500" aria-hidden="true" />
          <p className="min-w-0 break-words leading-relaxed">
            {t(teaching ? "rooms4.25" : "week.11")}
          </p>
        </div>
      )}

      {/* Bố cục chính: Lịch tuần + Panel Sắp tới */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-4">
        {/* Phân vùng Lịch tuần */}
        <section data-testid="week-schedule" className="space-y-4 lg:col-span-3 min-w-0">
          {/* Thanh điều hướng tuần */}
          <div className="campus-panel flex flex-wrap items-center justify-between gap-4 p-4">
            <div className="flex items-center gap-2">
              <IconButton label={t("week.12")} variant="outline" icon={<ChevronLeft size={18} />} data-testid="week-prev" disabled={forbidden} onClick={handlePrevWeek} />
              <button
                type="button"
                data-testid="week-today"
                disabled={forbidden}
                onClick={handleToday}
                className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-3.5 py-2 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
              >
                {t("week.4")}
              </button>
              <IconButton label={t("week.13")} variant="outline" icon={<ChevronRight size={18} />} data-testid="week-next" disabled={forbidden} onClick={handleNextWeek} />
              <label className="flex items-center gap-1.5 text-sm text-[var(--text-secondary)]">
                {t("week.58")}
                <input type="date" data-testid="week-jump" disabled={forbidden} onChange={(event) => handleJumpToDate(event.target.value)} />
              </label>
            </div>

            <div className="text-sm font-semibold text-[var(--text-primary)] sm:text-base">
              {weekLabel}
            </div>
          </div>

          {examJumpFrom !== null && (
            <p data-testid="exam-season-note" role="status"
              className="flex items-start gap-2 rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 text-sm text-[var(--text-secondary)]">
              <GraduationCap className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
              <span>{t("week.56", { from: formatVnDate(new Date(examJumpFrom).toISOString()) })}{skippedPersonal > 0 ? " " + t("week.57", { n: skippedPersonal }) : ""}</span>
            </p>
          )}

          {/* Trạng thái Đang tải */}
          {isLoading && (
            <div
              role="status"
              // Reserve about the height of the week grid so it does not push the page down when the data arrives (layout shift).
              className="campus-panel flex min-h-[32rem] flex-col items-center justify-center p-12 text-center text-sm text-[var(--text-secondary)]"
            >
              <RefreshCw className="mb-3 h-6 w-6 animate-spin text-[var(--color-primary)]" aria-hidden="true" />
              <span>{t("week.3")}</span>
            </div>
          )}

          {/* Trạng thái Lỗi */}
          {!isLoading && errorMessage && (
            <div
              role="alert"
              className="campus-panel flex flex-col items-center justify-center p-8 text-center space-y-3"
            >
              <AlertCircle className="h-8 w-8 text-red-500" aria-hidden="true" />
              <p className="max-w-md text-sm font-medium text-red-600">{errorMessage}</p>
              {!forbidden && <button
                type="button"
                onClick={() => void loadData()}
                className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[var(--color-primary)] px-5 py-2 text-sm font-medium text-[var(--color-on-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
              >
                {t("week.14")}
              </button>}
            </div>
          )}

          {/* Trạng thái Thành công & Rỗng */}
          {!isLoading && !errorMessage && (
            <>
              {scheduleItems.length === 0 && (
                <div className="campus-empty-state p-6 text-center" role="status">
                  <Calendar className="mx-auto h-10 w-10 text-[var(--color-primary)]" aria-hidden="true" />
                  <p className="mt-2 text-sm font-medium text-[var(--text-primary)]">
                    {t("week.15")}
                  </p>
                  <p className="mt-1 text-xs text-[var(--text-secondary)]">
                    {t("weekx.3")}
                  </p>
                </div>
              )}

              {weekDays.some((day) => day.holiday && !day.holiday.approved) && (
                <p data-testid="schedule-holiday-note" className="text-xs text-[var(--text-secondary)]">* {t("week.53")}</p>
              )}

              {/* Lưới 7 ngày: Desktop 7 cột, Mobile danh sách theo ngày (agenda) */}
              <div className="campus-timetable">
                {weekDays.map((day) => (
                  <div
                    key={day.key}
                    data-today={day.isToday ? "true" : undefined}
                    className="campus-timetable-day min-w-0"
                  >
                    {/* Tiêu đề ngày: h2, so each event title (h3) sits under its day instead of jumping h1 -> h4 (audit 2026-12-17) */}
                    <h2 className="campus-timetable-date">
                      <span className="campus-timetable-dow">{day.dayName}</span>
                      <span className="campus-timetable-dom">{day.dateFormatted}</span>
                      {day.isToday && <span className="campus-timetable-today">{t("week.4")}</span>}
                      {day.holiday && (
                        <span data-testid={`schedule-holiday-${day.key}`} className="block text-xs font-medium text-[var(--color-danger)]"
                          title={day.holiday.approved ? undefined : t("week.53")}>
                          {t("week.52", { name: day.holiday.name })}{day.holiday.approved ? "" : " *"}
                        </span>
                      )}
                    </h2>

                    {/* Danh sách thẻ sự kiện trong ngày */}
                    {day.events.length === 0 ? (
                      <p className="campus-timetable-empty">{t("week.5")}</p>
                    ) : (
                      <div className="campus-timetable-events">
                        {day.events.map((item) => {
                          // Another entry the same day that shares any minute with this one (an exam during a class, a personal plan over a lesson).
                          const clashes = day.events.filter((other) => other.id !== item.id
                            && new Date(other.starts_at).getTime() < new Date(item.ends_at).getTime()
                            && new Date(item.starts_at).getTime() < new Date(other.ends_at).getTime());
                          const isPersonal = item.kind === "PERSONAL";
                          const isExam = item.kind === "EXAM";
                          const isClass = item.kind === "CLASS";

                          return (
                            <div
                              key={item.id}
                              data-testid={`schedule-event-${item.id}`}
                              data-kind={item.kind}
                              className="campus-timetable-event text-xs space-y-1.5 min-w-0 break-words"
                            >
                              {/* Huy hiệu loại & Giờ */}
                              <div className="flex flex-wrap items-center justify-between gap-1">
                                {isClass && (
                                  <span className="inline-flex items-center gap-1 rounded bg-[var(--color-primary-light)] px-1.5 py-0.5 font-medium text-[var(--color-primary)]">
                                    <BookOpen className="h-3 w-3 shrink-0" aria-hidden="true" />
                                    {t("week.16")}
                                  </span>
                                )}
                                {isExam && (
                                  <span className="inline-flex items-center gap-1 rounded border border-[var(--border-color)] bg-[var(--surface-card)] px-1.5 py-0.5 font-medium text-[var(--text-primary)]">
                                    <GraduationCap className="h-3 w-3 shrink-0 text-amber-500" aria-hidden="true" />
                                    {t("week.17")}
                                  </span>
                                )}
                                {isPersonal && (
                                  <span className="inline-flex items-center gap-1 rounded border border-[var(--border-color)] bg-[var(--surface-card)] px-1.5 py-0.5 font-medium text-[var(--text-secondary)]">
                                    <User className="h-3 w-3 shrink-0" aria-hidden="true" />
                                    {t("week.18")}
                                  </span>
                                )}

                                <span className="font-semibold text-[var(--text-secondary)] whitespace-nowrap">
                                  {formatVnTime(item.starts_at)} – {formatVnTime(item.ends_at)}
                                </span>
                              </div>
                              {clashes.length > 0 && (
                                <p data-testid={`schedule-conflict-${item.id}`} className="font-medium text-[var(--color-danger)]"
                                  title={t("week.55", { names: clashes.map((c) => c.course_name).join(", ") })}>
                                  {t("week.54")}: {clashes.map((c) => c.course_name).join(", ")}
                                </p>
                              )}

                              {/* Tên môn / Sự kiện */}
                              <div className="min-w-0">
                                <h3 className="font-semibold text-[var(--text-primary)] leading-snug break-words">
                                  {item.course_name}
                                </h3>
                                {item.course_code && !isPersonal && item.course_code !== "CÁ NHÂN" && (
                                  <span className="font-mono text-xs text-[var(--text-secondary)]">
                                    {item.course_code}
                                  </span>
                                )}
                              </div>

                              {/* Địa điểm */}
                              {item.location_label && (
                                <div className="flex items-center gap-1 text-[var(--text-secondary)]">
                                  <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" />
                                  <span className="truncate">{item.location_label}</span>
                                </div>
                              )}

                              {/* Giảng viên / Ghi chú */}
                              {item.instructor_display_name && (
                                <div className="flex items-center gap-1 text-[var(--text-secondary)]">
                                  <User className="h-3 w-3 shrink-0" aria-hidden="true" />
                                  <span className="truncate">{item.instructor_display_name}</span>
                                </div>
                              )}
                              {item.note && (
                                <p className="italic text-[var(--text-secondary)] line-clamp-2">
                                  {item.note}
                                </p>
                              )}

                              {/* Hành động sửa / xóa cho sự kiện cá nhân */}
                              {isPersonal && item.editable && (
                                <>
                                  {(
                                    <div className="mt-2 flex items-center justify-end gap-1 border-t border-[var(--border-color)] pt-2">
                                      <IconButton label={t("week.21")} icon={<Edit2 size={16} />} onClick={(e) => openEditDialog(item, e)} />
                                      <IconButton label={t("week.22")} variant="danger" icon={<Trash2 size={16} />} disabled={isDeleting} onClick={() => void handleDeleteItem(item.id, item.course_name)} />
                                    </div>
                                  )}
                                </>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}
        </section>

        {/* Panel Sắp tới */}
        <aside
          data-testid="upcoming-panel"
          className="campus-panel space-y-6 lg:col-span-1 min-w-0"
        >
          <div>
            <h2 className="text-lg font-semibold text-[var(--text-primary)]">{t("week.6")}</h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">{t("week.7")}</p>
          </div>

          {/* 4 mục kế tiếp */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase text-[var(--text-secondary)]">
              {t("week.23")}
            </h3>
            {nextItems.length === 0 ? (
              <p className="text-xs italic text-[var(--text-secondary)]">
                {t("week.24")}
              </p>
            ) : (
              <ul className="space-y-2.5">
                {nextItems.map((item) => (
                  <li key={item.id} className="min-w-0">
                  <button
                    type="button"
                    onClick={() => { leaveExamJump(); setRefDate(new Date(item.starts_at)); }}
                    aria-label={`${item.course_name}, ${formatVnDate(item.starts_at)} ${formatVnTime(item.starts_at)}: mở tuần này`}
                    className="block w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-2.5 text-left text-xs space-y-1 min-w-0 break-words transition-colors hover:border-[var(--color-primary)] hover:bg-[var(--surface-card)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                  >
                    <div className="flex items-center justify-between gap-1 text-[var(--text-secondary)]">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {formatVnDate(item.starts_at)}
                      </span>
                      <span>
                        {formatVnTime(item.starts_at)} – {formatVnTime(item.ends_at)}
                      </span>
                    </div>
                    <p className="font-medium text-[var(--text-primary)] leading-tight">
                      {item.course_name}
                    </p>
                    {item.location_label && (
                      <div className="flex items-center gap-1 text-[var(--text-secondary)]">
                        <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" />
                        <span className="truncate">{item.location_label}</span>
                      </div>
                    )}
                  </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Lịch thi sắp tới — a lecturer's teaching view has no exams of their own */}
          {!teaching && (
          <div className="border-t border-[var(--border-color)] pt-4 space-y-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-[var(--text-secondary)]">
              <GraduationCap className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
              <span>{t("week.8")}</span>
            </div>

            {examItems.length === 0 ? (
              <p className="text-xs italic text-[var(--text-secondary)]">
                {t("week.25")}
              </p>
            ) : (
              <ul className="space-y-2.5">
                {examItems.map((exam) => {
                  const daysLeft = vnDaysUntil(exam.starts_at, Date.now());
                  const countdownText =
                    daysLeft <= 0 ? t("weekx.4") : t("weekx.5", { n: daysLeft });

                  return (
                    <li
                      key={exam.id}
                      className="rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-2.5 text-xs space-y-1.5 min-w-0 break-words"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold text-[var(--text-primary)]">
                          {exam.course_name}
                        </span>
                        <span className="shrink-0 rounded-full bg-[var(--color-primary-light)] px-2 py-0.5 text-xs font-semibold text-[var(--color-primary)]">
                          {countdownText}
                        </span>
                      </div>

                      <div className="text-[var(--text-secondary)]">
                        {exam.course_code && (
                          <span className="mr-2 font-mono">{exam.course_code}</span>
                        )}
                        <span>
                          {formatVnDate(exam.starts_at)} ({formatVnTime(exam.starts_at)} –{" "}
                          {formatVnTime(exam.ends_at)})
                        </span>
                      </div>

                      {exam.location_label && (
                        <div className="flex items-center gap-1 text-[var(--text-secondary)]">
                          <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" />
                          <span className="truncate">{exam.location_label}</span>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          )}
        </aside>
      </div>

      {/* Dialog Thêm / Sửa sự kiện cá nhân */}
      {isDialogOpen && (
        <div
          ref={dialogRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby="event-dialog-title"
          data-testid="event-dialog"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-lg rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 id="event-dialog-title" className="text-lg font-semibold text-[var(--text-primary)]">
                {editingItem ? t("week.43") : t("week.44")}
              </h2>
              <button
                type="button"
                onClick={closeDialog}
                aria-label={t("week.45")}
                className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--surface-subtle)] hover:text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>

            <form noValidate onSubmit={(e) => void handleSaveEvent(e)} className="space-y-4">
              {/* Tên sự kiện */}
              <div>
                <label
                  htmlFor="event-title"
                  className="block text-sm font-medium text-[var(--text-primary)]"
                >
                  {t("weekx.6")} <span className="text-red-500">*</span>
                </label>
                <input
                  id="event-title"
                  type="text"
                  maxLength={120}
                  required
                  value={formTitle}
                  onChange={(e) => setFormTitle(e.target.value)}
                  placeholder={t("week.46")}
                  className="mt-1 block min-h-[44px] w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                />
              </div>

              {/* Ngày */}
              <div>
                <label
                  htmlFor="event-date"
                  className="block text-sm font-medium text-[var(--text-primary)]"
                >
                  {t("weekx.7")} <span className="text-red-500">*</span>
                </label>
                <input
                  id="event-date"
                  type="date"
                  required
                  value={formDate}
                  onChange={(e) => setFormDate(e.target.value)}
                  className="mt-1 block min-h-[44px] w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                />
              </div>

              {/* Giờ bắt đầu & Giờ kết thúc */}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="event-start-time"
                    className="block text-sm font-medium text-[var(--text-primary)]"
                  >
                    {t("weekx.8")} <span className="text-red-500">*</span>
                  </label>
                  <input
                    id="event-start-time"
                    type="time"
                    required
                    value={formStartTime}
                    onChange={(e) => handleStartTimeChange(e.target.value)}
                    className="mt-1 block min-h-[44px] w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                  />
                </div>
                <div>
                  <label
                    htmlFor="event-end-time"
                    className="block text-sm font-medium text-[var(--text-primary)]"
                  >
                    {t("weekx.9")} <span className="text-red-500">*</span>
                  </label>
                  <input
                    id="event-end-time"
                    type="time"
                    required
                    value={formEndTime}
                    onChange={(e) => handleEndTimeChange(e.target.value)}
                    className="mt-1 block min-h-[44px] w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                  />
                  {timeError && (
                    <p className="mt-1 text-xs font-medium text-red-600">{timeError}</p>
                  )}
                </div>
              </div>

              {/* Địa điểm */}
              <div>
                <label
                  htmlFor="event-location"
                  className="block text-sm font-medium text-[var(--text-primary)]"
                >
                  {t("week.26")}
                </label>
                <input
                  id="event-location"
                  type="text"
                  value={formLocation}
                  onChange={(e) => setFormLocation(e.target.value)}
                  placeholder={t("week.47")}
                  className="mt-1 block min-h-[44px] w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                />
              </div>

              {/* Ghi chú */}
              <div>
                <label
                  htmlFor="event-note"
                  className="block text-sm font-medium text-[var(--text-primary)]"
                >
                  {t("week.27")}
                </label>
                <textarea
                  id="event-note"
                  value={formNote}
                  onChange={(e) => setFormNote(e.target.value)}
                  placeholder={t("week.48")}
                  rows={3}
                  className="mt-1 block w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                />
              </div>

              {formError && (
                <p role="alert" className="text-xs font-medium text-red-600">
                  {formError}
                </p>
              )}

              {/* Nút hành động */}
              <div className="flex items-center justify-end gap-3 border-t border-[var(--border-color)] pt-3">
                <button
                  type="button"
                  onClick={closeDialog}
                  className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-4 py-2 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                >
                  {t("week.20")}
                </button>
                <button
                  type="submit"
                  data-testid="event-save-button"
                  disabled={isSaving}
                  className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[var(--color-primary)] px-5 py-2 text-sm font-medium text-[var(--color-on-primary)] hover:bg-[var(--color-primary-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)] disabled:opacity-50"
                >
                  {isSaving ? t("week.49") : editingItem ? t("week.50") : t("week.51")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
