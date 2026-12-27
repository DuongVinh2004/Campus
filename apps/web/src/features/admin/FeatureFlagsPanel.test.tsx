import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FeatureFlagsPanel } from "./FeatureFlagsPanel";
import { featuresApi, type FeatureItem } from "../../lib/features-api";

vi.mock("../../lib/features-api", () => ({ featuresApi: { adminList: vi.fn(), audit: vi.fn(), preview: vi.fn(), confirm: vi.fn() } }));
const api = vi.mocked(featuresApi);

const item = (over: Partial<FeatureItem>): FeatureItem => ({
  key: "rooms.booking", title: "Đặt phòng", area: "rooms", kind: "module", locked: false, startup_wired: false, variants: [], depends_on: [], dependents: [],
  configured: { value: true, source: "default" }, effective_for_all: true, off_reasons: [],
  entry_points: { api: [], pages: ["rooms"], jobs: [], tools: [] }, cost: "none", ...over,
});

describe("FeatureFlagsPanel", () => {
  beforeEach(() => { Object.values(api).forEach(m => m.mockReset()); });
  afterEach(() => cleanup());

  it("lists features, hides the change button for locked ones, and filters", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [item({}), item({ key: "core.auth", title: "Đăng nhập", locked: true }), item({ key: "learning.tutor", title: "Gia sư", effective_for_all: false, off_reasons: ["CONFIGURED_OFF"] })] });
    render(<FeatureFlagsPanel />);
    await screen.findByText("Đặt phòng");
    expect(screen.getAllByText("Đổi")).toHaveLength(2);
    expect(screen.getByText("Luôn bật, không đổi được (1)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Đang tắt/ }));
    expect(screen.queryByText("Đặt phòng")).toBeNull();
    expect(screen.getByText("Gia sư")).toBeTruthy();
  });

  it("requires a reason, shows the preview impact, and confirms with an idempotency key", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [item({})] });
    api.preview.mockResolvedValue({ preview_id: "p1", confirmation_token: "t1", expires_at: "x", change: { key: "rooms.booking", from: true, to: false, remove: false },
      impact: { also_off: ["proactive.nudges"], api_prefixes: [], pages: [], jobs: [], restart_required: false, data_kept: true } });
    api.confirm.mockResolvedValue({ receipt_id: "1", key: "rooms.booking", version: 2 });
    render(<FeatureFlagsPanel />);
    fireEvent.click(await screen.findByText("Đổi"));
    fireEvent.click(screen.getByRole("button", { name: "Xem ảnh hưởng" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Ghi lý do");
    expect(api.preview).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: "Bảo trì phòng tầng 3" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem ảnh hưởng" }));
    await screen.findByText(/Cũng bị tắt theo: proactive.nudges/);
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận đổi" }));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith("p1", "t1", "ff-p1"));
    expect(api.preview).toHaveBeenCalledWith("rooms.booking", expect.objectContaining({ value: false, expected_version: 1 }));
    await screen.findByText(/Đã đổi “Đặt phòng”/);
  });

  it("shows a change that is for some people only, and says that a new one replaces it", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [
      item({ limited: { value: false, audience: { roles: ["STUDENT"] }, reason: "Kiểm kê phòng", expires_at: null } }), item({ key: "schedule.ics", title: "Tải lịch" })] });
    render(<FeatureFlagsPanel />);
    expect(await screen.findByText("Đặt riêng cho Sinh viên: tắt")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Quản trị đã đổi/ }));
    expect(screen.queryByText("Tải lịch")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Đổi Đặt phòng" }));
    expect(screen.getByText(/Lưu thay đổi mới sẽ thay cho cài đặt này, với mọi người\. Lý do lần trước: Kiểm kê phòng/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Trả về mặc định" })).toBeTruthy();
  });

  it("sets a change for a while, and says what taking one back leads to", async () => {
    api.adminList.mockResolvedValue({ version: 4, profile: "local", store_error: false, items: [item({ configured: { value: true, source: "override", reason: "Mở thử cho cả trường" } })] });
    const impact = { also_off: [], api_prefixes: [], pages: [], jobs: [], restart_required: false, data_kept: true };
    api.preview.mockResolvedValueOnce({ preview_id: "p1", confirmation_token: "t1", expires_at: "x", change: { key: "rooms.booking", from: true, to: false, becomes: false, remove: false }, impact })
      .mockResolvedValueOnce({ preview_id: "p2", confirmation_token: "t2", expires_at: "x", change: { key: "rooms.booking", from: true, to: null, becomes: false, remove: true }, impact });
    render(<FeatureFlagsPanel />);
    fireEvent.click(await screen.findByText("Đổi"));
    fireEvent.change(screen.getByLabelText("Áp dụng"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: "Bảo trì phòng tầng 3" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem ảnh hưởng" }));
    expect(await screen.findByText(/trong 7 ngày rồi tự trở về như đã cấu hình/)).toBeTruthy();
    const until = new Date((api.preview.mock.calls[0][1] as { expires_at: string }).expires_at).getTime();
    expect(Math.abs(until - Date.now() - 7 * 86_400_000)).toBeLessThan(60_000);
    fireEvent.click(screen.getByRole("button", { name: "Sửa lại" }));
    fireEvent.click(screen.getByRole("button", { name: "Trả về mặc định" }));
    expect((await screen.findByText(/trở về giá trị đã cấu hình/)).textContent).toContain("tắt");
    expect(api.preview.mock.calls[1][1]).toMatchObject({ remove: true });
    expect(api.preview.mock.calls[1][1]).not.toHaveProperty("expires_at");
  });

  it("names who changed a switch and goes back page by page", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [item({})] });
    const row = (id: number, by_name: string | null) => ({ id, at: "2026-12-20T02:00:00Z", by: "019a0000-0000-7000-8000-000000000001", by_name, key: "rooms.booking", before: null, after: { value: false }, reason: `Lần ${id}` });
    api.audit.mockResolvedValueOnce({ items: [row(9, "Trần Quản Trị")], next_cursor: 9 }).mockResolvedValueOnce({ items: [row(3, null)], next_cursor: null });
    render(<FeatureFlagsPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Lịch sử thay đổi" }));
    expect(await screen.findByText(/Trần Quản Trị/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Xem thay đổi cũ hơn" }));
    expect(await screen.findByText(/Lần 3/)).toBeTruthy();
    expect(api.audit).toHaveBeenLastCalledWith(9);
    expect(screen.getByText(/Lần 9/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem thay đổi cũ hơn" })).toBeNull();
    expect(screen.queryByText(/019a0000/)).toBeNull();
  });

  it("says in words that a switch was changed on the server", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [item({})] });
    api.audit.mockResolvedValueOnce({ items: [{ id: 1, at: "2026-12-20T02:00:00Z", by: "system:server-console", by_name: null, key: "rooms.booking", before: null, after: { value: true }, reason: "Bật" }], next_cursor: null });
    render(<FeatureFlagsPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Lịch sử thay đổi" }));
    expect(await screen.findByText(/Lệnh chạy trên máy chủ/)).toBeTruthy();
    expect(screen.queryByText(/server-console/)).toBeNull();
  });

  it("shows an error state when the list cannot be loaded", async () => {
    api.adminList.mockRejectedValue(new Error("Chỉ quản trị viên"));
    render(<FeatureFlagsPanel />);
    expect(await screen.findByText("Chỉ quản trị viên")).toBeTruthy();
  });

  it("explains off reasons and missing parts in words, and the dialog closes with Escape", async () => {
    api.adminList.mockResolvedValue({ version: 1, profile: "local", store_error: false, items: [
      item({ key: "chat.assistant", title: "Trợ lý", effective_for_all: false, off_reasons: ["CONFIGURED_OFF"] }),
      item({ key: "policy.graph_v2", title: "Đồ thị v2", effective_for_all: false, off_reasons: ["DEPENDENCY_OFF:chat.assistant", "NOT_WIRED_RESTART_REQUIRED"],
             limitation: "Đồ thị quy chế trên chỉ mục v2 chưa làm.", configured: { value: false, source: "override" } }),
    ] });
    render(<FeatureFlagsPanel />);
    await screen.findByText("Đồ thị v2");
    expect(screen.getByText(/^Cần “Trợ lý”, đang tắt; cần khởi động lại$/)).toBeTruthy();
    expect(screen.queryByText(/DEPENDENCY_OFF|NOT_WIRED|CONFIGURED_OFF/)).toBeNull();
    expect(screen.getByText(/Chưa có cài đặt đầy đủ: Đồ thị quy chế/)).toBeTruthy();
    expect(screen.getByText("Quản trị đặt")).toBeTruthy();
    const open = screen.getByRole("button", { name: "Đổi Đồ thị v2" });
    open.focus();
    fireEvent.click(open);
    const dialog = screen.getByRole("dialog");
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(open);
  });
});
