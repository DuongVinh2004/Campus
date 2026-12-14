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
    expect(await screen.findByRole("cell", { name: "Nguyễn Văn A" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Khóa/ })).toHaveLength(1); // the administrator row has no lock button
    fireEvent.click(screen.getByRole("button", { name: /Khóa Nguyễn Văn A/ }));
    const confirm = screen.getByRole("button", { name: "Khóa tài khoản" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Lý do/), { target: { value: "Lộ mật khẩu" } });
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    await waitFor(() => expect(adminApi.setLock).toHaveBeenCalledWith("s1", true, "Lộ mật khẩu"));
    expect(await screen.findByText("Đã khóa tài khoản Nguyễn Văn A.")).toBeTruthy();
  });

  it("stays out of the way when the server has no account directory", async () => {
    vi.mocked(adminApi.accounts).mockRejectedValue(Object.assign(new Error("x"), { status: 503 }));
    const { container } = render(<AccountsPanel />);
    await waitFor(() => expect(container.textContent).toBe(""));
  });
});
