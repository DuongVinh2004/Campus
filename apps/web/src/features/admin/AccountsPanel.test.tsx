import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AccountsPanel } from "./AccountsPanel";
import { adminApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, adminApi: { ...actual.adminApi, accounts: vi.fn(), setLock: vi.fn() } };
});

const account = (over = {}) => ({ subject_id: "s1", display_name: "Nguyễn Văn A", username: "sv-a", roles: ["STUDENT"], code: "SIM-1",
  source: "directory", locked: false, lock_reason: null, lockable: true, ...over });

describe("AccountsPanel", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("locks an account only after a reason is given and confirmed", async () => {
    vi.mocked(adminApi.accounts).mockResolvedValue({ items: [account(), account({ subject_id: "o1", display_name: "Chủ dự án", roles: ["KNOWLEDGE_ADMIN"], lockable: false })],
      total: 2, roles: ["KNOWLEDGE_ADMIN", "STUDENT"], note: "Tài khoản mô phỏng." });
    vi.mocked(adminApi.setLock).mockResolvedValue({ subject_id: "s1", locked: true });
    render(<AccountsPanel />);
    expect(await screen.findByRole("rowheader", { name: "Nguyễn Văn A" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Khóa/ })).toHaveLength(1); // the administrator row has no lock button
    fireEvent.click(screen.getByRole("button", { name: /Khóa Nguyễn Văn A/ }));
    const confirm = screen.getByRole("button", { name: "Khóa tài khoản" });
    fireEvent.click(confirm);
    expect((await screen.findByRole("alert")).textContent).toContain("lý do khóa");
    expect(adminApi.setLock).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: "Lộ mật khẩu" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(adminApi.setLock).toHaveBeenCalledWith("s1", true, "Lộ mật khẩu"));
    expect(await screen.findByText("Đã khóa tài khoản Nguyễn Văn A.")).toBeTruthy();
  });

  it("says the server has no account directory instead of leaving the tab empty", async () => {
    vi.mocked(adminApi.accounts).mockRejectedValue(Object.assign(new Error("x"), { status: 503, code: "ACCOUNTS_UNAVAILABLE" }));
    render(<AccountsPanel />);
    expect(await screen.findByText("Máy chủ này chưa nối với danh bạ tài khoản.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("does not call a directory that fails to answer missing: it offers to ask again", async () => {
    vi.mocked(adminApi.accounts).mockRejectedValue(Object.assign(new Error("x"), { status: 503 }));
    render(<AccountsPanel />);
    expect(await screen.findByRole("heading", { name: "Chưa tải được tài khoản" })).toBeTruthy();
    expect(screen.queryByText(/chưa nối với danh bạ/)).toBeNull();
    expect(screen.getByRole("button", { name: "Thử lại" })).toBeTruthy();
  });
});
