import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { OwnerLogin } from "./OwnerLogin";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("cookie session login", () => {
  it.each([401, 403, 429, 404, 503])("distinguishes credential, rate limit and service failures (%s)", async status => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status }));
    render(<OwnerLogin />);
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(status === 401 || status === 403 ? "mật khẩu không đúng"
      : status === 429 ? "quá nhiều lần" : "hệ thống đang bận");
  });
  it("says when a refused password was copied with a space, and sends it as typed", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 401 }));
    render(<OwnerLogin />);
    fireEvent.change(screen.getByLabelText("Tài khoản"), { target: { value: " fixture-user " } });
    fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: "fixture-password " } });
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toContain("khoảng trắng ở đầu hoặc cuối");
    expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({ username: "fixture-user", password: "fixture-password " });
  });
  it.each([
    ["STUDENT", "", "/"],
    ["KNOWLEDGE_ADMIN", "", "/knowledge/sources"],
    ["TRAINING_OFFICER", "", "/training"],
    ["ACADEMIC_BOARD", "", "/training/approvals"],
    ["STUDENT", "/tickets?request=fixture", "/tickets?request=fixture"],
    ["STUDENT", "https://outside.invalid/", "/"],
    ["STUDENT", "//outside.invalid/", "/"],
    ["STUDENT", "/\\outside.invalid/", "/"],
    ["STUDENT", "/\noutside.invalid/", "/"],
    ["STUDENT", "javascript:alert(1)", "/"],
    ["SUPPORT_OFFICER", "/no-such-page", "/staff"],
  ])("uses an HttpOnly session and safe redirect (%s, %s)", async (role, redirect, expected) => {
    const assign = vi.fn();
    const realWindow = window;
    vi.stubGlobal("window", new Proxy(realWindow, { get: (target, key) => key === "location"
      ? { search: `?redirect=${encodeURIComponent(redirect)}`, assign } : Reflect.get(target, key) }));
    const write = vi.spyOn(Storage.prototype, "setItem");
    const read = vi.spyOn(Storage.prototype, "getItem");
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
      roles: [role], user_id: "019a0000-0000-7000-8000-000000000009",
    }), { headers: { "content-type": "application/json", "set-cookie": "session=fixture; HttpOnly; SameSite=Strict" } }));
    render(<OwnerLogin />);
    fireEvent.change(screen.getByLabelText("Tài khoản"), { target: { value: "fixture-user" } });
    fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: "fixture-password" } });
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    await waitFor(() => expect(assign).toHaveBeenCalledWith(expected));
    expect(fetcher).toHaveBeenCalledWith("/v1/knowledge/platform/session", expect.objectContaining({ credentials: "include", method: "POST" }));
    expect(write).not.toHaveBeenCalled();
    expect(read).not.toHaveBeenCalled();
  });

  it("asks for the code of the phone after the right password, and keeps both for the second request", async () => {
    const assign = vi.fn(), realWindow = window;
    vi.stubGlobal("window", new Proxy(realWindow, { get: (target, key) => key === "location" ? { search: "", assign } : Reflect.get(target, key) }));
    const answers = [
      new Response(JSON.stringify({ code: "SECOND_STEP_REQUIRED", detail: "Nhập mã" }), { status: 401 }),
      new Response(JSON.stringify({ code: "SECOND_STEP_WRONG", detail: "Mã này vừa được dùng. Chờ" }), { status: 401 }),
      new Response(JSON.stringify({ roles: ["TRAINING_OFFICER"] }), { status: 200 }),
    ];
    const fetcher = vi.spyOn(globalThis, "fetch").mockImplementation(async () => answers.shift()!);
    render(<OwnerLogin />);
    fireEvent.change(screen.getByLabelText("Tài khoản"), { target: { value: "qldt" } });
    fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: "mat-khau" } });
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    const box = await screen.findByLabelText("Mã xác thực");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByLabelText("Mật khẩu")).toBeNull();
    fireEvent.change(box, { target: { value: "123 456" } });
    fireEvent.submit(box.closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toContain("vừa được dùng");
    fireEvent.submit(box.closest("form")!);
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/training"));
    expect(fetcher.mock.calls.map(call => JSON.parse(String(call[1]?.body)))).toEqual([
      { username: "qldt", password: "mat-khau" }, { username: "qldt", password: "mat-khau", code: "123 456" }, { username: "qldt", password: "mat-khau", code: "123 456" }]);
  });

  it("says that an administrator locked the account, instead of blaming the password", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Tài khoản đã bị khóa. Hãy liên hệ quản trị viên." }), { status: 403 }));
    render(<OwnerLogin />);
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toContain("đã bị khóa");
  });

  it("keeps failed login on the form without reporting success", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 401 }));
    render(<OwnerLogin />);
    fireEvent.submit(screen.getByRole("button", { name: "Đăng nhập" }).closest("form")!);
    await screen.findByRole("alert");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
