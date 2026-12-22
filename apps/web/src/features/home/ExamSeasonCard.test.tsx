// 2026-12-18 roadmap, phase 1: in exam season the home page puts the next exams and their countdown first.
// Fixed dates of the demo semester (last lessons on Friday 18/12/2026, finals from 05/01/2027); never today's date.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { ApiClientError } from "@/lib/api/client";
import { scheduleApi, type ScheduleItem } from "@/lib/campus-ops-api";
import { nudgesApi } from "@/lib/nudges-api";
import { ShellActorContext } from "@/lib/shell-actor";
import { ExamSeasonCard } from "./ExamSeasonCard";
import { ChatHomeCards } from "./ChatHomeCards";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, scheduleApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() } };
});
vi.mock("@/lib/nudges-api", () => ({ nudgesApi: { today: vi.fn(), done: vi.fn(), snooze: vi.fn(), preferences: vi.fn(), setPreferences: vi.fn() } }));
vi.mock("@/lib/announcements-api", () => ({ announcementsApi: { mine: vi.fn().mockRejectedValue(new Error("off")) } }));
// Every home card's feature on, as on the demo server.
vi.mock("../../lib/features", () => ({ FeatureGate: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock("next/link", () => ({ default: ({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) => <a href={href} className={className}>{children}</a> }));

const row = (id: string, kind: ScheduleItem["kind"], name: string, starts: string, ends: string, room = "H3-204"): ScheduleItem => ({
  id, kind, course_code: "IT3090", course_name: name, starts_at: starts, ends_at: ends, location_label: room,
  instructor_display_name: "", note: "", source_system: "LOCAL_SYNTHETIC", editable: false,
});
const EXAMS = [
  row("exam-0109", "EXAM", "Thi cuối kỳ — Mạng máy tính", "2027-01-09T13:30:00+07:00", "2027-01-09T15:00:00+07:00", "H3-301"),
  row("exam-0105", "EXAM", "Thi cuối kỳ — Cơ sở dữ liệu", "2027-01-05T07:30:00+07:00", "2027-01-05T09:00:00+07:00"),
  row("exam-0106", "EXAM", "Thi cuối kỳ — Xác suất thống kê", "2027-01-06T13:30:00+07:00", "2027-01-06T15:00:00+07:00"),
  row("exam-0112", "EXAM", "Thi cuối kỳ — Kỹ thuật phần mềm", "2027-01-12T07:30:00+07:00", "2027-01-12T09:00:00+07:00"),
];
const answer = (items: ScheduleItem[]) => ({ items, page: { next_cursor: null, has_more: false, limit: 2000 }, sources: ["LOCAL_SYNTHETIC"], view: "STUDY" as const });

describe("ExamSeasonCard", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-21T03:00:00Z")); // Monday 21/12/2026, 10:00 in Hanoi: lessons are over
    vi.clearAllMocks();
  });
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("lists the next exams, soonest first, with a countdown and a link to the timetable", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue(answer(EXAMS));
    render(<ExamSeasonCard />);
    const card = await screen.findByTestId("exam-season-card");
    expect(card).toHaveTextContent("Mùa thi");
    expect(card).toHaveTextContent("còn 4 lịch thi");
    const items = card.querySelectorAll("li");
    expect(Array.from(items, (li) => li.querySelector("strong")!.textContent)).toEqual([
      "Thi cuối kỳ — Cơ sở dữ liệu", "Thi cuối kỳ — Xác suất thống kê", "Thi cuối kỳ — Mạng máy tính",
    ]);
    expect(screen.getByTestId("exam-season-item-exam-0105")).toHaveTextContent("05/01 · 07:30 - 09:00");
    expect(screen.getByTestId("exam-season-item-exam-0105")).toHaveTextContent("còn 15 ngày");
    expect(screen.getByTestId("exam-season-item-exam-0109")).toHaveTextContent("H3-301");
    expect(screen.getByRole("link", { name: "Xem lịch thi" }).getAttribute("href")).toBe("/schedule");
    // It asked for the student's own timetable over the next 30 days.
    const [from, to] = vi.mocked(scheduleApi.list).mock.calls[0];
    expect(new Date(to).getTime() - new Date(from).getTime()).toBe(30 * 86_400_000);
    expect(from).toBe("2026-12-21T03:00:00.000Z");
  });

  it("shows nothing in term time, when a lesson is still ahead", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue(answer([
      row("lesson-1222", "CLASS", "Cơ sở dữ liệu", "2026-12-22T07:00:00+07:00", "2026-12-22T09:25:00+07:00"), ...EXAMS,
    ]));
    const { container } = render(<ExamSeasonCard />);
    await waitFor(() => expect(scheduleApi.list).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.innerHTML).toBe("");
  });

  it("shows nothing for an account without a timetable (403)", async () => {
    vi.mocked(scheduleApi.list).mockRejectedValue(new ApiClientError({ type: "x", title: "Từ chối", status: 403, detail: "Lịch dành cho tài khoản sinh viên và giảng viên.", code: "FORBIDDEN" }));
    const { container } = render(<ExamSeasonCard />);
    await waitFor(() => expect(scheduleApi.list).toHaveBeenCalled());
    await Promise.resolve();
    expect(container.innerHTML).toBe("");
  });

  it("does not ask for a timetable an account's role cannot have", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue(answer(EXAMS));
    const shell = (loaded: boolean, roles: string[]) => <ShellActorContext.Provider value={{ loaded, roles }}><ExamSeasonCard /></ShellActorContext.Provider>;
    const view = render(shell(false, []));
    view.rerender(shell(true, ["TRAINING_OFFICER"]));
    expect(scheduleApi.list).not.toHaveBeenCalled();
    view.rerender(shell(true, ["LECTURER", "DEPARTMENT_HEAD"]));
    await screen.findByTestId("exam-season-card");
    expect(scheduleApi.list).toHaveBeenCalledTimes(1);
  });

  it("comes first on the chat home page, above today's tasks", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue(answer(EXAMS));
    vi.mocked(nudgesApi.today).mockResolvedValue({ items: [{ key: "ticket:1", kind: "TICKET_NEED_INFO", title: "Bổ sung hồ sơ", reason: "Phòng cần thêm thông tin", due_at: null, urgency: "HIGH", link: "/tickets" }] });
    render(<ChatHomeCards />);
    const card = await screen.findByTestId("exam-season-card");
    const tasks = await screen.findByRole("heading", { name: "Việc cần làm" });
    expect(card.compareDocumentPosition(tasks) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
