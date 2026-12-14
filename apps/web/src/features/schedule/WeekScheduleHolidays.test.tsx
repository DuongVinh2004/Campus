// 2026-12-15: days off from the working calendar show on the week grid, marked when the calendar is not approved.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { WeekSchedule } from "./WeekSchedule";
import { scheduleApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, scheduleApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() } };
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const todayKey = () => {
  const vn = new Date(Date.now() + 7 * 3600000);
  return `${vn.getUTCFullYear()}-${String(vn.getUTCMonth() + 1).padStart(2, "0")}-${String(vn.getUTCDate()).padStart(2, "0")}`;
};

describe("WeekSchedule days off", () => {
  it("labels a day off in this week and explains an unapproved calendar", async () => {
    const day = todayKey();
    vi.mocked(scheduleApi.list).mockResolvedValue({ items: [], page: { next_cursor: null, has_more: false, limit: 100 }, sources: [],
      holidays: [{ date: day, name: "Nghỉ thử", approved: false }] } as never);
    render(<WeekSchedule />);
    expect(await screen.findByTestId(`schedule-holiday-${day}`)).toHaveTextContent("Nghỉ: Nghỉ thử *");
    expect(screen.getByTestId("schedule-holiday-note")).toHaveTextContent("chưa được trường xác nhận");
  });

  it("shows no note for an approved calendar", async () => {
    const day = todayKey();
    vi.mocked(scheduleApi.list).mockResolvedValue({ items: [], page: { next_cursor: null, has_more: false, limit: 100 }, sources: [],
      holidays: [{ date: day, name: "Quốc khánh", approved: true }] } as never);
    render(<WeekSchedule />);
    expect(await screen.findByTestId(`schedule-holiday-${day}`)).toHaveTextContent("Nghỉ: Quốc khánh");
    expect(screen.queryByTestId("schedule-holiday-note")).toBeNull();
  });
});
