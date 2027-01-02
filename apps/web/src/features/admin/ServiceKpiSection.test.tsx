import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ServiceKpiSection, dayRange } from "./ServiceKpiSection";
import type { ServiceKpis } from "@/lib/campus-ops-api";

const base: ServiceKpis = {
  sla_on_time: { numerator: 3, denominator: 4, rate: 0.75 },
  csat: { count: 2, average: 4.5, distribution: { "1": 0, "2": 0, "3": 0, "4": 1, "5": 1 } },
  first_response_hours_median: { value: 2.5, cases: 4 },
  reopened_cases: 1,
  calendar: {
    calendar_id: "X", version: "v1", approval_status: "DEMO_UNAPPROVED", approved: false, resolution_working_days: 5,
    weekly_windows: [{ weekday: 0, label: "Thứ Hai", start: "07:30", end: "11:30" }],
    holidays: [{ date: "2027-01-01", name: "Tết Dương lịch" }],
    rooms: { closed_weekdays: [], closed_weekday_labels: [], closed_on_holidays: true }, notes: "",
  },
  note: "Tính trên toàn bộ hồ sơ.",
};

describe("ServiceKpiSection", () => {
  afterEach(cleanup);

  it("shows each figure with what it is computed from", () => {
    render(<ServiceKpiSection kpis={base} />);
    expect(screen.getByTestId("kpi-sla").textContent).toContain("75%");
    expect(screen.getByTestId("kpi-sla").textContent).toContain("3 trong 4 hồ sơ đã đóng");
    expect(screen.getByTestId("kpi-csat").textContent).toContain("4,5 / 5");
    expect(screen.getByTestId("kpi-csat").textContent).toContain("2 lượt");
    expect(screen.getByTestId("kpi-first-response").textContent).toContain("2,5 giờ");
    expect(screen.getByTestId("kpi-calendar").textContent).toMatch(/chưa được đơn vị nào duyệt/);
    expect(screen.getByTestId("kpi-calendar").textContent).toContain("01/01/2027Tết Dương lịch");
  });

  it("says how many open cases are already late next to the figure about closed ones", () => {
    render(<ServiceKpiSection kpis={{ ...base, open_past_due: 7 }} />);
    expect(screen.getByTestId("kpi-past-due").textContent).toContain("Đang quá hạn7");
    expect(screen.getByTestId("kpi-past-due").dataset.tone).toBe("danger");
  });

  it("says when there is nothing to measure yet", () => {
    render(<ServiceKpiSection kpis={{ ...base, sla_on_time: { numerator: 0, denominator: 0, rate: null },
      csat: { count: 0, average: null, distribution: {} }, first_response_hours_median: { value: null, cases: 0 }, calendar: null }} />);
    expect(screen.getByTestId("kpi-sla").textContent).toContain("Chưa có hồ sơ đã đóng");
    expect(screen.getByTestId("kpi-csat").textContent).toContain("Chưa có lượt đánh giá");
    expect(screen.getByTestId("kpi-calendar").textContent).toContain("7 ngày lịch");
  });
});

it("says a run of working days as one range", () => {
  expect(dayRange(["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu"])).toBe("từ Thứ Hai đến Thứ Sáu");
  expect(dayRange(["Thứ Hai", "Thứ Tư", "Thứ Sáu"])).toBe("trong Thứ Hai, Thứ Tư, Thứ Sáu");
  expect(dayRange(["Thứ Bảy"])).toBe("trong Thứ Bảy");
});
