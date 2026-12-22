import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { adminApi, type AdminRecord } from "@/lib/campus-ops-api";
import { ShellActorContext } from "@/lib/shell-actor";
import { RecordsPanel } from "./RecordsPanel";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, adminApi: { ...actual.adminApi, records: vi.fn(), deleteRecord: vi.fn(), restoreRecord: vi.fn() } };
});

const KINDS = [{ kind: "ticket", label: "Hồ sơ", deletable: true }, { kind: "room", label: "Phòng", deletable: true },
  { kind: "meeting", label: "Buổi học", deletable: false }];
const record = (over: Partial<AdminRecord> = {}): AdminRecord => ({ kind: "ticket", kind_label: "Hồ sơ", id: "t1", code: "HS-0001",
  title: "Xin giấy xác nhận", note: "Người gửi: Sinh viên A", deleted_at: null, ...over });
const page = (items: AdminRecord[], more = false) => ({ items, more, kinds: KINDS });
const show = () => render(<ConfirmProvider><RecordsPanel /></ConfirmProvider>);

describe("RecordsPanel", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("asks for nothing when a knowledge administrator opens the page", () => {
    render(<ShellActorContext.Provider value={{ loaded: true, roles: ["KNOWLEDGE_ADMIN"] }}><ConfirmProvider><RecordsPanel /></ConfirmProvider></ShellActorContext.Provider>);
    expect(adminApi.records).not.toHaveBeenCalled();
    expect(screen.queryByRole("group", { name: "Loại danh sách" })).toBeNull();
  });

  it("restores a deleted record only after the question is answered", async () => {
    const deleted = record({ kind: "meeting", kind_label: "Buổi học", id: "m1", code: "608825-1 · M1", title: "Lập trình", deleted_at: "2026-12-22T03:00:00+00:00",
      deleted_by: "Quản trị C", reason: "Nhập nhầm" });
    vi.mocked(adminApi.records).mockResolvedValue(page([deleted]));
    vi.mocked(adminApi.restoreRecord).mockResolvedValue({ restored: true, warnings: [{ code: "ROOM_KIND", message: "Phòng không đúng loại." }] });
    show();
    expect(await screen.findByText(/Xóa lúc .* bởi Quản trị C · Lý do: Nhập nhầm/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Khôi phục 608825-1/ }));
    expect(adminApi.restoreRecord).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Khôi phục" }));
    await waitFor(() => expect(adminApi.restoreRecord).toHaveBeenCalledWith("meeting", "m1"));
    expect(await screen.findByText(/Đã khôi phục 608825-1 · M1 · Lập trình\. Lưu ý: Phòng không đúng loại\./)).toBeTruthy();
  });

  it("deletes a record in use with a reason, and leaves the training office's kinds to its own pages", async () => {
    vi.mocked(adminApi.records).mockImplementation(async (state) => page(state === "live" ? [record()] : []));
    vi.mocked(adminApi.deleteRecord).mockResolvedValue({ deleted: true });
    show();
    expect(await screen.findByText("Không có bản ghi nào đã xóa.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Đang dùng" }));
    await waitFor(() => expect(adminApi.records).toHaveBeenLastCalledWith("live", "ticket", ""));
    expect(screen.queryByRole("option", { name: "Buổi học" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /Xóa HS-0001/ }));
    const confirm = screen.getByRole("button", { name: "Xóa bản ghi" });
    fireEvent.click(confirm);
    expect(screen.getByRole("alert").textContent).toBe("Ghi lý do xóa (ít nhất 5 ký tự).");
    expect(adminApi.deleteRecord).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: "Hồ sơ thử" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(adminApi.deleteRecord).toHaveBeenCalledWith("ticket", "t1", "Hồ sơ thử"));
    expect(await screen.findByText(/Đã xóa HS-0001/)).toBeTruthy();
  });

  it("says why a record cannot come back", async () => {
    vi.mocked(adminApi.records).mockResolvedValue(page([record({ deleted_at: "2026-12-22T03:00:00+00:00" })]));
    vi.mocked(adminApi.restoreRecord).mockRejectedValue(Object.assign(new Error("Khung giờ đã có lớp."), { status: 409, problem: { title: "Khung giờ đã có lớp." } }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: /Khôi phục HS-0001/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Khôi phục" }));
    expect((await screen.findByRole("alert")).textContent).toBeTruthy();
  });

  it("is not shown to someone who is not the system administrator", async () => {
    vi.mocked(adminApi.records).mockRejectedValue(Object.assign(new Error("x"), { status: 403 }));
    show();
    await waitFor(() => expect(screen.queryByTestId("records-panel")).toBeNull());
  });
});
