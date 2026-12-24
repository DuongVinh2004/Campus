import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SignInLog } from "./SignInLog";
import { adminApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, adminApi: { ...actual.adminApi, signIns: vi.fn() } };
});

const entry = (over = {}) => ({ at: "2026-12-24T01:02:03Z", cursor: 1, outcome: "OK" as const, subject_id: "s1", display_name: "Nguyễn Văn A", network: "203.0.113.0/24", admin: false, ...over });

function open() {
  (screen.getByTestId("sign-in-log") as HTMLDetailsElement).open = true; // jsdom fires "toggle" itself, as a browser does
}

describe("SignInLog", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("asks for nothing until it is opened, then names each result in words", async () => {
    vi.mocked(adminApi.signIns).mockResolvedValue({ items: [entry({ admin: true }), entry({ cursor: 0.5, outcome: "WRONG", subject_id: null, display_name: null, network: "" })], next: null });
    render(<SignInLog />);
    expect(adminApi.signIns).not.toHaveBeenCalled();
    open();
    expect(await screen.findByText("Đăng nhập được")).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: /Nguyễn Văn A/ }).textContent).toContain("Quản trị");
    expect(screen.getByText("Tên không có trong danh sách")).toBeTruthy();
    expect(screen.getByText("Sai tài khoản hoặc mật khẩu")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("adds the older page under the first one, and offers another try after an error", async () => {
    vi.mocked(adminApi.signIns).mockResolvedValueOnce({ items: [entry()], next: 1 }).mockRejectedValueOnce(new Error("x"))
      .mockResolvedValueOnce({ items: [entry()], next: null });
    render(<SignInLog />);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Xem các lần cũ hơn" }));
    await waitFor(() => expect(adminApi.signIns).toHaveBeenLastCalledWith(1));
    expect(await screen.findByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.getAllByRole("rowheader")).toHaveLength(1);
  });
});
