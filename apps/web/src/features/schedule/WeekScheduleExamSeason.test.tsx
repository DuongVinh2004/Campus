// 2026-12-18 roadmap, phase 1: in exam season the timetable opens on the week of the nearest exam, "Hôm nay" goes back.
// Fixed dates of the demo semester (last lessons on Friday 18/12/2026, finals from 05/01/2027); never today's date.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { WeekSchedule } from "./WeekSchedule";
import { scheduleApi, type ScheduleItem } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, scheduleApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() } };
});

const row = (id: string, kind: ScheduleItem["kind"], name: string, starts: string, ends: string): ScheduleItem => ({
  id, kind, course_code: "IT3090", course_name: name, starts_at: starts, ends_at: ends, location_label: "H3-204",
  instructor_display_name: "TS. Lê Minh Châu", note: "", source_system: "LOCAL_SYNTHETIC", editable: false,
});
const TIMETABLE = [
  row("lesson-1216", "CLASS", "Cơ sở dữ liệu", "2026-12-16T07:00:00+07:00", "2026-12-16T09:25:00+07:00"),
  row("lesson-1218", "CLASS", "Cơ sở dữ liệu", "2026-12-18T07:00:00+07:00", "2026-12-18T09:25:00+07:00"),
  row("exam-0105", "EXAM", "Thi cuối kỳ — Cơ sở dữ liệu", "2027-01-05T07:30:00+07:00", "2027-01-05T09:00:00+07:00"),
  row("exam-0109", "EXAM", "Thi cuối kỳ — Mạng máy tính", "2027-01-09T13:30:00+07:00", "2027-01-09T15:00:00+07:00"),
];

// The server's answer: the rows overlapping the asked range, like GET /v1/students/me/schedule.
function serveTimetable(rows: ScheduleItem[]) {
  vi.mocked(scheduleApi.list).mockImplementation(async (from: string, to: string) => ({
    items: rows.filter((r) => new Date(r.starts_at) < new Date(to) && new Date(r.ends_at) > new Date(from)),
    page: { next_cursor: null, has_more: false, limit: 2000 }, sources: ["LOCAL_SYNTHETIC"], holidays: [], view: "STUDY",
  }));
}
const weekLabel = () => screen.getByTestId("week-schedule").querySelector(".campus-panel")!.textContent ?? "";

describe("WeekSchedule in exam season", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.clearAllMocks();
    serveTimetable(TIMETABLE);
  });
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("opens the week of the nearest exam when this week has no lesson, and Hôm nay returns to the real week", async () => {
    vi.setSystemTime(new Date("2026-12-21T03:00:00Z")); // Monday 21/12/2026, 10:00 in Hanoi: lessons are over
    render(<WeekSchedule />);

    expect(await screen.findByTestId("schedule-event-exam-0105")).toHaveTextContent("Thi cuối kỳ — Cơ sở dữ liệu");
    expect(screen.getByTestId("schedule-event-exam-0109")).toBeInTheDocument();
    expect(weekLabel()).toContain("04/01 – 10/01/2027");
    expect(screen.getByTestId("exam-season-note")).toHaveTextContent("Tuần này (từ 21/12) không có buổi học");
    expect(screen.getByTestId("upcoming-panel")).toHaveTextContent("còn 15 ngày");

    fireEvent.click(screen.getByTestId("week-today"));
    await waitFor(() => expect(weekLabel()).toContain("21/12 – 27/12/2026"));
    expect(await screen.findByText("Không có lịch học hoặc sự kiện trong tuần này.")).toBeInTheDocument();
    expect(screen.queryByTestId("exam-season-note")).toBeNull();
    expect(screen.queryByTestId("schedule-event-exam-0105")).toBeNull();
    // The empty week is the person's choice now: no second move.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(weekLabel()).toContain("21/12 – 27/12/2026");
  });

  it("stays on a week that still has lessons", async () => {
    vi.setSystemTime(new Date("2026-12-16T03:00:00Z")); // Wednesday 16/12/2026
    render(<WeekSchedule />);
    expect(await screen.findByTestId("schedule-event-lesson-1216")).toBeInTheDocument();
    expect(weekLabel()).toContain("14/12 – 20/12/2026");
    expect(screen.queryByTestId("exam-season-note")).toBeNull();
  });

  it("stays on a week that holds an exam, and on an empty week with no exam within 30 days", async () => {
    vi.setSystemTime(new Date("2027-01-07T03:00:00Z")); // Thursday 07/01/2027, between two exams of that week
    render(<WeekSchedule />);
    expect(await screen.findByTestId("schedule-event-exam-0105")).toBeInTheDocument();
    expect(screen.queryByTestId("exam-season-note")).toBeNull();
    cleanup();

    vi.setSystemTime(new Date("2027-01-18T03:00:00Z")); // after the last exam
    render(<WeekSchedule />);
    expect(await screen.findByText("Không có lịch học hoặc sự kiện trong tuần này.")).toBeInTheDocument();
    expect(weekLabel()).toContain("18/01 – 24/01/2027");
    expect(screen.queryByTestId("exam-season-note")).toBeNull();
  });

  it("does not move once the person has picked a week before the first answer", async () => {
    vi.setSystemTime(new Date("2026-12-21T03:00:00Z"));
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const answer = vi.mocked(scheduleApi.list).getMockImplementation()!;
    vi.mocked(scheduleApi.list).mockImplementation(async (from, to) => { await gate; return answer(from, to); });
    render(<WeekSchedule />);
    fireEvent.click(screen.getByTestId("week-next")); // 28/12 – 03/01: no lesson, no exam
    release();
    expect(await screen.findByText("Không có lịch học hoặc sự kiện trong tuần này.")).toBeInTheDocument();
    expect(weekLabel()).toContain("28/12 – 03/01/2027");
    expect(screen.queryByTestId("exam-season-note")).toBeNull();
  });
});
