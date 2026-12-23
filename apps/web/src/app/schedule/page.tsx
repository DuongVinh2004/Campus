"use client";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

import React, { useEffect, useState, useCallback, useRef } from "react";
import { AppShell } from "../../components/AppShell";
import { ScheduleView, type ScheduleEntry } from "../../features/schedule/ScheduleView";
import { AsyncState, type AsyncStatus } from "../../components/AsyncState";
import { RefreshCw, AlertTriangle } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { ApiClient } from "../../lib/api/client";
import { UnavailableStudentSurface } from "../../features/assistance/UnavailableStudentSurface";
import { WeekSchedule } from "../../features/schedule/WeekSchedule";
import { OPS_ENABLED } from "../../lib/campus-ops-api";
import { isExamTitle, vnTimeRange, vnWeekday } from "../../lib/schedule-time";

const API_BASE_URL = CAMPUS_API_BASE_URL;

interface ScheduleApiResponse {
  items: Array<{
    id: string;
    course_code: string;
    course_name: string;
    starts_at: string;
    ends_at: string;
    location_label: string;
    instructor_display_name: string;
    source_system?: string;
  }>;
  page?: {
    next_cursor?: string | null;
    has_more?: boolean;
    limit?: number;
  };
}

function OpsSchedulePage() {
  return (
    <AppShell activeNav="schedule">
      <div className="campus-page space-y-6">
        <WeekSchedule />
      </div>
    </AppShell>
  );
}

export default function SchedulePage() {
  if (OPS_ENABLED) return <OpsSchedulePage />;
  return process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" || process.env.NEXT_PUBLIC_UNIFIED_AI === "true" ? <UnavailableStudentSurface kind="schedule" /> : <LegacySchedulePage />;
}

function LegacySchedulePage() {
  const [entries, setEntries] = useState<ScheduleEntry[]>([]);
  const [status, setStatus] = useState<AsyncStatus>("loading");
  const [errorMessage, setErrorMessage] = useState<string>("");
  const [freshness, setFreshness] = useState<string>("");
  const [isStale, setIsStale] = useState<boolean>(false);
  const [lastSyncTime, setLastSyncTime] = useState<string | null>(null);
  const held = useRef(false);

  const fetchSchedule = useCallback(async () => {
    setStatus("loading");
    setErrorMessage("");

    try {
      const client = new ApiClient({ baseUrl: API_BASE_URL });
      const now = new Date();
      const from = new Date(now.getFullYear(), now.getMonth(), 1).toISOString();
      const to = new Date(now.getFullYear(), now.getMonth() + 1, 0, 23, 59, 59).toISOString();

      const response = await client.get<ScheduleApiResponse>(
        `/v1/students/me/schedule?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`
      );

      const items = response.items || [];
      const mappedEntries: ScheduleEntry[] = items.map((item) => ({
        id: item.id,
        courseCode: item.course_code,
        courseName: item.course_name,
        dayOfWeek: vnWeekday(item.starts_at),
        time: vnTimeRange(item.starts_at, item.ends_at),
        startsAt: item.starts_at,
        endsAt: item.ends_at,
        room: item.location_label,
        lecturer: item.instructor_display_name,
        type: isExamTitle(item.course_name) ? "exam" : "class",
      }));

      setEntries(mappedEntries);
      setFreshness(new Date().toISOString());
      setLastSyncTime(
        new Date().toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit" })
      );
      setIsStale(false);
      setStatus(mappedEntries.length ? "success" : "empty");
      held.current = mappedEntries.length > 0;
    } catch {
      // Entries of an earlier answer stay on screen under a warning; without any there is nothing to show but the failure.
      setIsStale(held.current);
      setStatus(held.current ? "success" : "error");
      if (!held.current) setErrorMessage("Chưa tải được lịch học. Hãy thử lại.");
    }
  }, []);

  useEffect(() => {
    fetchSchedule();
  }, [fetchSchedule]);

  return (
    <AppShell activeNav="schedule">
      <div className="campus-page">
        <header className="campus-page-heading">
          <div data-eyebrow="Thời khóa biểu">
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 dark:text-slate-100 sm:text-3xl">
              Lịch học & Lịch thi của bạn
            </h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Lịch học và lịch thi kết thúc học phần của bạn trong tháng này
            </p>
          </div>

          <IconButton
            label={status === "loading" ? "Đang đồng bộ…" : "Đồng bộ lại"}
            variant="outline"
            onClick={fetchSchedule}
            disabled={status === "loading"}
            icon={<RefreshCw size={18} className={status === "loading" ? "animate-spin" : ""} />}
          />
        </header>

        {/* Stale Data Alert with Retry Action */}
        {isStale && (
          <div
            role="alert"
            className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-300 shadow-xs"
          >
            <div className="flex items-center gap-2.5">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
              <span>
                <strong>Dữ liệu cũ:</strong> chưa tải lại được, đang hiển thị lịch học lúc {lastSyncTime || "trước đó"}.
              </span>
            </div>
            <button
              type="button"
              onClick={fetchSchedule}
              className="fluent-btn-secondary text-xs font-semibold"
            >
              Thử lại ngay
            </button>
          </div>
        )}

        <AsyncState
          status={status}
          loadingMessage="Đang đồng bộ thời khóa biểu của bạn…"
          emptyMessage="Bạn hiện không có lịch học hoặc lịch thi nào trong khoảng thời gian này."
          errorMessage={errorMessage}
          onRetry={fetchSchedule}
        >
          <ScheduleView
            entries={entries}
            freshnessTimestamp={freshness}
            isStale={isStale}
            isDegraded={status === "error"}
          />
        </AsyncState>
      </div>
    </AppShell>
  );
}
