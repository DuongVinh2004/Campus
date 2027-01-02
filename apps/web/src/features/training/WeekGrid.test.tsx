import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { WeekGrid, lanesOf, periodUnit } from "./WeekGrid";
import { HUCE_15 } from "./test-api";
import { WeekStrip, daysOffRanges, yearWeeks } from "./WeekStrip";

afterEach(cleanup);

const periods = HUCE_15;

describe("WeekGrid", () => {
  it("is a grid with one row per period of the set and moves with the arrow keys", () => {
    const onSelect = vi.fn();
    render(<WeekGrid label="Lưới thử" periods={periods} entries={[]} onSelect={onSelect} />);
    const grid = screen.getByRole("grid", { name: "Lưới thử" });
    expect(within(grid).getAllByRole("rowheader")).toHaveLength(15);
    expect(within(grid).getByText("08:30 – 09:10")).toBeInTheDocument();
    const first = screen.getByTestId("cell-0-1");
    expect(first).toHaveAttribute("tabindex", "0");
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(document.activeElement).toBe(screen.getByTestId("cell-1-1"));
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(screen.getByTestId("cell-1-2"));
    expect(screen.getByTestId("cell-1-2")).toHaveAttribute("tabindex", "0");
    expect(screen.getByTestId("cell-0-1")).toHaveAttribute("tabindex", "-1");
    fireEvent.keyDown(document.activeElement!, { key: "End" });
    expect(document.activeElement).toBe(screen.getByTestId("cell-6-2"));
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(document.activeElement).toBe(screen.getByTestId("cell-6-2"));
    fireEvent.keyDown(document.activeElement!, { key: "Home" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" });
    expect(document.activeElement).toBe(screen.getByTestId("cell-0-1"));
    fireEvent.keyDown(document.activeElement!, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith(0, 1, []);
  });

  it("reads out the room, the lecturer and the broken rule of a cell, not only the class", () => {
    render(<WeekGrid label="Lưới" periods={periods} entries={[{ id: "a", weekday: 0, period_from: 1, period_to: 2, title: "IT3090-01", subtitle: ["H3-204", "Nguyễn An"],
      findings: [{ code: "ROOM_CLASH", level: "BLOCK", message: "Trùng", basis: "", ref: "" }] }]} />);
    expect(screen.getByTestId("cell-0-2")).toHaveAccessibleName(/IT3090-01, H3-204, Nguyễn An, có lỗi phải sửa: .+/);
    expect(screen.getByTestId("cell-1-2")).toHaveAccessibleName(/trống$/);
  });

  it("shows findings on the cells: red for BLOCK, amber for WARN, with the rule named and the clause on hover", () => {
    render(<WeekGrid label="Lưới" periods={periods} entries={[
      { id: "a", weekday: 0, period_from: 1, period_to: 2, title: "IT3090 01",
        findings: [{ code: "ROOM_CLASH", level: "BLOCK", message: "Phòng H3-204 bị trùng.", basis: "Không có căn cứ" }] },
      { id: "b", weekday: 2, period_from: 7, period_to: 8, title: "IT3080 02",
        findings: [{ code: "ON_DAY_OFF", level: "WARN", message: "Buổi rơi vào ngày nghỉ.", basis: "Kế hoạch năm học" }] },
      { id: "c", weekday: 4, period_from: 4, period_to: 4, title: "MI2020 03" },
    ]} daysOff={{ 1: "Quốc khánh" }} />);
    expect(screen.getByTestId("cell-0-1")).toHaveAttribute("data-level", "BLOCK");
    expect(screen.getByTestId("cell-0-2")).toHaveAttribute("data-level", "BLOCK");
    expect(screen.getByTestId("cell-2-7")).toHaveAttribute("data-level", "WARN");
    expect(screen.getByTestId("cell-4-4")).not.toHaveAttribute("data-level");
    expect(within(screen.getByTestId("cell-0-1")).getByText("Trùng phòng")).toHaveAttribute("title", "Phòng H3-204 bị trùng. Căn cứ: Không có căn cứ");
    expect(within(screen.getByTestId("cell-2-7")).getByText("Rơi vào ngày nghỉ")).toBeInTheDocument();
    expect(screen.getByTestId("cell-0-1").getAttribute("aria-label")).toContain("có lỗi phải sửa");
    expect(screen.getByText("Nghỉ: Quốc khánh")).toBeInTheDocument();
  });
});

describe("WeekGrid details", () => {
  it("draws a meeting once over its periods and puts two at the same time side by side", () => {
    const entries = [
      { id: "a", weekday: 0, period_from: 1, period_to: 3, title: "IT3090-01", subtitle: ["Cơ sở dữ liệu", "H3-204"] },
      { id: "b", weekday: 0, period_from: 3, period_to: 4, title: "MI2020-03" },
      { id: "c", weekday: 0, period_from: 5, period_to: 5, title: "EN2010-02" },
    ];
    expect(Object.fromEntries(lanesOf(entries))).toEqual({ a: { lane: 0, of: 2 }, b: { lane: 1, of: 2 }, c: { lane: 0, of: 1 } });
    render(<WeekGrid label="Lưới" periods={periods} entries={entries} />);
    expect(screen.getAllByText("IT3090-01")).toHaveLength(1);
    expect(screen.getByTestId("cell-0-3")).toHaveTextContent(/^MI2020-03$/);
    expect(screen.getByTestId("cell-0-3")).toHaveAccessibleName("Thứ Hai, tiết 3: IT3090-01, Cơ sở dữ liệu, H3-204; MI2020-03");
    expect(screen.getByTestId("cell-0-5")).toHaveTextContent("EN2010-02");
  });

  it("gives the clause of a finding on hover and leaves the clock times out when the periods carry none", () => {
    render(<WeekGrid label="Lưới" periods={[{ no: 1, starts: "", ends: "" }, { no: 2, starts: "", ends: "" }]} entries={[
      { id: "a", weekday: 0, period_from: 1, period_to: 1, title: "IT3090 01",
        findings: [{ code: "ROOM_CLASH", level: "BLOCK", message: "Trùng phòng.", basis: "QĐ 1486 Điều 6.6" }] }]} />);
    expect(within(screen.getByTestId("cell-0-1")).getByText("Trùng phòng")).toHaveAttribute("title", "Trùng phòng. Căn cứ: QĐ 1486 Điều 6.6");
    expect(screen.getAllByRole("rowheader")[0]).toHaveTextContent(/^Tiết 1$/);
  });
});

describe("WeekStrip", () => {
  it("numbers the weeks of the year and marks teaching weeks, exam weeks and days off", () => {
    const terms = [
      { id: "t1", year_id: "y", code: "HK1", name: "Học kỳ I", kind: "MAIN" as const, starts_on: "2026-08-03", teaching_weeks: 2, exam_weeks: 1, period_set: "HUCE_15",
        status: "PLANNING" as const, first_week: 1, day_notes: { "2026-08-05": "Nghỉ thử" } },
      { id: "t2", year_id: "y", code: "HK2", name: "Học kỳ II", kind: "MAIN" as const, starts_on: "2026-08-31", teaching_weeks: 1, exam_weeks: 1, period_set: "HUCE_15",
        status: "PLANNING" as const },
    ];
    const weeks = yearWeeks({ week1_monday: "2026-08-03" }, terms);
    expect(weeks.map(w => w.kind)).toEqual(["TEACHING", "TEACHING", "EXAM", "GAP", "TEACHING", "EXAM"]);
    expect(weeks[0].daysOff).toEqual([{ date: "2026-08-05", note: "Nghỉ thử" }]);
    expect(weeks[4]).toMatchObject({ no: 5, monday: "2026-08-31", term: "HK2" });
    render(<WeekStrip year={{ week1_monday: "2026-08-03" }} terms={terms} />);
    expect(within(screen.getByTestId("week-strip")).getAllByRole("listitem")).toHaveLength(6);
    // the weeks stand under their term, the gap between the terms on its own
    expect(within(screen.getByTestId("week-strip")).getAllByText(/^(Học kỳ I|Nghỉ giữa hai kỳ|Học kỳ II)$/).map(e => e.textContent)).toEqual(["Học kỳ I", "Nghỉ giữa hai kỳ", "Học kỳ II"]);
    expect(screen.getByText(", 1 ngày nghỉ")).toBeInTheDocument();
    expect(screen.queryByText(/Chưa có lịch nghỉ lễ/)).toBeNull();
    cleanup();
    render(<WeekStrip year={{ week1_monday: "2026-08-03" }} terms={terms} undeclared={[2028]} />);
    expect(screen.getByText(/Chưa có lịch nghỉ lễ, Tết năm 2028/)).toBeInTheDocument();
  });

  it("marks the days off the calendar API lists, once per date, next to the term's own notes", () => {
    const terms = [{ id: "t1", year_id: "y", code: "HK1", name: "Học kỳ I", kind: "MAIN" as const, starts_on: "2026-08-03", teaching_weeks: 2, exam_weeks: 0,
      period_set: "HUCE_15", status: "PLANNING" as const, first_week: 1, day_notes: { "2026-08-05": "Nghỉ thử" } }];
    const weeks = yearWeeks({ week1_monday: "2026-08-03" }, terms, [{ date: "2026-08-05", note: "Lịch nghiệp vụ" }, { date: "2026-08-12", note: "Nghỉ lễ" }]);
    expect(weeks[0].daysOff).toEqual([{ date: "2026-08-05", note: "Lịch nghiệp vụ" }]);
    expect(weeks[1].daysOff).toEqual([{ date: "2026-08-12", note: "Nghỉ lễ" }]);
  });
});

describe("daysOffRanges", () => {
  it("joins a run of days off with the same name", () => {
    expect(daysOffRanges([{ date: "2027-02-06", note: "Nghỉ Tết" }, { date: "2027-02-05", note: "Nghỉ Tết" }, { date: "2027-04-30", note: "Ngày Chiến thắng" }]))
      .toEqual([{ from: "2027-02-05", to: "2027-02-06", note: "Nghỉ Tết" }, { from: "2027-04-30", to: "2027-04-30", note: "Ngày Chiến thắng" }]);
  });
});

describe("periodUnit", () => {
  it("names 40-50 minute slots periods and long blocks sessions", () => {
    expect(periodUnit(HUCE_15)).toBe("Tiết");
    expect(periodUnit([{ starts: "07:00", ends: "09:25" }, { starts: "09:35", ends: "11:55" }])).toBe("Ca");
    expect(periodUnit([])).toBe("Tiết");
  });
});
