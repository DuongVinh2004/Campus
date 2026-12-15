import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../../lib/i18n";
import { WeekSchedule } from "./WeekSchedule";
import { scheduleApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, scheduleApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() } };
});

afterEach(cleanup);

const empty = { items: [], page: { next_cursor: null, has_more: false, limit: 100 }, sources: [] };

describe("WeekSchedule title follows whose timetable it is", () => {
  it("reads Lịch dạy for a lecturer's teaching timetable", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue({ ...empty, view: "TEACHING" } as never);
    render(<LanguageProvider><WeekSchedule /></LanguageProvider>);
    expect(await screen.findByRole("heading", { name: "Lịch dạy" })).toBeInTheDocument();
    expect(screen.queryByText("Lịch thi sắp tới")).not.toBeInTheDocument();
  });

  it("keeps Lịch học for a student", async () => {
    vi.mocked(scheduleApi.list).mockResolvedValue({ ...empty, view: "STUDY" } as never);
    render(<LanguageProvider><WeekSchedule /></LanguageProvider>);
    expect(await screen.findByRole("heading", { name: "Lịch học" })).toBeInTheDocument();
    expect(screen.getByText("Lịch thi sắp tới")).toBeInTheDocument();
  });
});
