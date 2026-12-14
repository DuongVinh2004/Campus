// 2026-12-15 audit: the week grid showed an exam over a lesson (and personal plans over classes) with no sign of the clash.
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
const entry = (id: string, kind: string, name: string, from: string, to: string) => ({
  id, kind, course_code: kind === "PERSONAL" ? "CÁ NHÂN" : "XD3040", course_name: name, location_label: "H1-301",
  starts_at: `${todayKey()}T${from}:00+07:00`, ends_at: `${todayKey()}T${to}:00+07:00`, source: "LOCAL_SYNTHETIC",
});

describe("WeekSchedule clashes", () => {
  it("marks both entries that share time, and leaves back-to-back entries alone", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue({ items: [
      entry("c1", "CLASS", "Kết cấu thép", "07:00", "09:25"),
      entry("e1", "EXAM", "Thi giữa kỳ — Cơ học đất", "07:30", "09:00"),
      entry("c2", "CLASS", "Thủy lực", "09:25", "11:00"),
    ], page: { next_cursor: null, has_more: false, limit: 100 }, sources: [], holidays: [] } as never);
    render(<WeekSchedule />);
    expect(await screen.findByTestId("schedule-conflict-c1")).toHaveTextContent("Trùng giờ: Thi giữa kỳ — Cơ học đất");
    expect(screen.getByTestId("schedule-conflict-e1")).toHaveTextContent("Trùng giờ: Kết cấu thép");
    expect(screen.queryByTestId("schedule-conflict-c2")).toBeNull();
  });
});
