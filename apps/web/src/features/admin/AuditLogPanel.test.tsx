import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditLogPanel } from "./AuditLogPanel";
import { auditDetail } from "./audit-details";
import { adminApi, auditActionLabel } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, adminApi: { ...actual.adminApi, audit: vi.fn() } };
});

const row = (id: number, action: string) => ({ id, at: "2026-12-15T02:00:00+00:00", actor: "Cán bộ B", actor_id: "sub-b",
  action, resource: "HS-2026-000001", resource_id: "t1", detail: { status: "IN_REVIEW" } });

describe("AuditLogPanel", () => {
  // A day is written without its year only in that year, so the clock stands in December 2026.
  beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-20T03:00:00Z")); });
  afterEach(() => { vi.useRealTimers(); cleanup(); vi.clearAllMocks(); });

  it("lists entries with readable actions, filters by action and loads older pages", async () => {
    const actions = ["ticket.transfer", "ticket.submit"];
    vi.mocked(adminApi.audit)
      .mockResolvedValueOnce({ items: [row(9, "ticket.transfer")], next_before_id: 9, actions })
      .mockResolvedValueOnce({ items: [row(3, "ticket.submit")], next_before_id: null, actions })
      .mockResolvedValue({ items: [], next_before_id: null, actions });
    render(<AuditLogPanel />);
    expect(await screen.findByText("Chuyển đơn vị", { selector: "strong" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Thứ Ba 15/12" })).toBeTruthy();
    expect(screen.getByText("Đang xử lý")).toBeTruthy(); // the detail says the state in words, not IN_REVIEW
    fireEvent.click(screen.getByRole("button", { name: "Xem thao tác cũ hơn" }));
    expect(await screen.findByText("Gửi hồ sơ", { selector: "strong" })).toBeTruthy();
    expect(vi.mocked(adminApi.audit).mock.calls[1]).toEqual([{}, 9]);
    fireEvent.change(screen.getByLabelText("Hành động"), { target: { value: "ticket.submit" } });
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-12-01" } });
    await waitFor(() => expect(vi.mocked(adminApi.audit).mock.calls.at(-1)?.[0]).toMatchObject({ action: "ticket.submit", from: "2026-12-01T00:00:00+07:00" }));
    expect(await screen.findByText("Không có thao tác nào khớp bộ lọc.")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Xuất CSV/ }).getAttribute("href")).toContain("/v1/admin/audit.csv");
  });

  it("narrows the log to one person from one of their entries, and back", async () => {
    vi.mocked(adminApi.audit).mockResolvedValue({ items: [row(9, "ticket.transfer")], next_before_id: null, actions: [] });
    render(<AuditLogPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Chỉ xem thao tác của Cán bộ B" }));
    await waitFor(() => expect(vi.mocked(adminApi.audit).mock.calls.at(-1)?.[0]).toEqual({ actor: "sub-b" }));
    fireEvent.click(screen.getByRole("button", { name: /Người thực hiện: Cán bộ B/ }));
    await waitFor(() => expect(vi.mocked(adminApi.audit).mock.calls.at(-1)?.[0]).toEqual({}));
  });
});

it("words the training office's actions instead of showing their codes", () => {
  expect(auditActionLabel("training.round.open")).toBe("Mở đợt đăng ký");
  expect(auditActionLabel("training.term.publish")).toBe("Công bố thời khóa biểu");
  expect(auditActionLabel("advising.export")).toBe("Tải danh sách chạm điều kiện cảnh báo");
  expect(auditActionLabel("advising.something_new")).toBe("Cố vấn học tập: something new");
});

it("reads what the server noted beside a write in words, and leaves its own numbers out", () => {
  expect(auditDetail({ preview_id: "01a2", warnings: ["CREDITS_BELOW_MIN"], sections: ["01a3", "01a4"], self_approval: false }))
    .toEqual({ "Cảnh báo": ["Dưới số tín chỉ tối thiểu"], "Số phần": 2, "Tự duyệt": false });
  expect(auditDetail({ trn_exams: { created: 138, existing: 0 }, type: "CORRECTION", reason: "Sai tên", warnings: [] }))
    .toEqual({ "Lịch thi": { "Thêm mới": 138, "Đã có": 0 }, "Loại": "Sửa dữ liệu", reason: "Sai tên" });
  expect(auditDetail(null)).toEqual({});
});
