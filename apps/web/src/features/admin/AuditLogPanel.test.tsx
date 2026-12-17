import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditLogPanel } from "./AuditLogPanel";
import { adminApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, adminApi: { ...actual.adminApi, audit: vi.fn() } };
});

const row = (id: number, action: string) => ({ id, at: "2026-12-15T02:00:00+00:00", actor: "Cán bộ B", actor_id: "sub-b",
  action, resource: "HS-2026-000001", resource_id: "t1", detail: { status: "IN_REVIEW" } });

describe("AuditLogPanel", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("lists entries with readable actions, filters by action and loads older pages", async () => {
    vi.mocked(adminApi.audit)
      .mockResolvedValueOnce({ items: [row(9, "ticket.transfer")], next_before_id: 9, actions: ["ticket.transfer", "ticket.submit"] })
      .mockResolvedValueOnce({ items: [row(3, "ticket.submit")], next_before_id: null, actions: ["ticket.transfer", "ticket.submit"] })
      .mockResolvedValueOnce({ items: [], next_before_id: null, actions: ["ticket.transfer", "ticket.submit"] });
    render(<AuditLogPanel />);
    expect(await screen.findByRole("cell", { name: "Chuyển đơn vị" })).toBeTruthy();
    const details = screen.getAllByRole("button", { name: /^Chi tiết / }).map((b) => b.textContent);
    expect(new Set(details).size).toBe(details.length);
    fireEvent.click(screen.getByRole("button", { name: "Tải thêm" }));
    expect(await screen.findByRole("cell", { name: "Gửi hồ sơ" })).toBeTruthy();
    expect(vi.mocked(adminApi.audit).mock.calls[1]).toEqual([{}, 9]);
    fireEvent.change(screen.getByLabelText("Hành động"), { target: { value: "ticket.submit" } });
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-12-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Lọc" }));
    await waitFor(() => expect(vi.mocked(adminApi.audit).mock.calls[2][0]).toMatchObject({ action: "ticket.submit", from: "2026-12-01T00:00:00+07:00" }));
    expect(await screen.findByText("Không có thao tác nào khớp bộ lọc.")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Xuất CSV/ }).getAttribute("href")).toContain("/v1/admin/audit.csv");
  });
});
