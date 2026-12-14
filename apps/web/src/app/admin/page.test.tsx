import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import AdminDashboardPage from "./page";

// The page used to draw invented KPIs (1,248 cases, 98.5 % on time, CSAT 4.85/5 from 412 ratings) and a sample audit
// trail when the operations API was not built in. It must show only real data, or say there is none.
describe("AdminDashboardPage without the operations API", () => {
  afterEach(cleanup);

  it("says there is no data instead of showing sample figures", () => {
    const { container } = render(<AdminDashboardPage />);
    expect(screen.getByRole("status").textContent).toMatch(/chưa bật dịch vụ vận hành/);
    for (const invented of ["98.5%", "4.85", "1,248", "412", "staff-huce-01", "TCK-2026-0101"]) {
      expect(container.textContent).not.toContain(invented);
    }
  });
});
