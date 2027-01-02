import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AppShell } from "./AppShell";

vi.mock("../lib/features", async (original) => ({ ...(await original<typeof import("../lib/features")>()), useNavEnabled: () => () => true }));
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const actor = { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Lê Minh Châu", roles: ["LECTURER"] };
/** Answers of /v1/users/me in order; the last one stays. */
function account(...answers: (() => Promise<Response>)[]) {
  let asked = 0;
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/v1/users/me")
    ? answers[Math.min(asked++, answers.length - 1)]() : Promise.resolve(new Response("{}", { status: 404 }))));
  return () => asked;
}
const down = () => Promise.resolve(new Response("{}", { status: 503 }));
const offline = () => Promise.reject(new TypeError("Failed to fetch"));
const known = () => Promise.resolve(new Response(JSON.stringify(actor)));
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("asks again when one answer about the account is lost, without a word about it", async () => {
  const asked = account(down, known);
  render(<AppShell activeNav="schedule"><p>page</p></AppShell>);
  await wait(3000);
  expect(asked()).toBe(2);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("button", { name: /^Tài khoản: Lê Minh Châu/ })).toBeTruthy();
});

it("never takes a member for a visitor while the account cannot be read, and goes on once it can", async () => {
  const asked = account(offline, down, down, known);
  render(<AppShell activeNav="schedule"><p>page</p></AppShell>);
  await wait(3000);
  expect(asked()).toBe(3);
  expect(screen.getByRole("alert")).toHaveTextContent("Chưa tải được thông tin tài khoản của bạn");
  expect(screen.queryByText("Bạn chưa đăng nhập")).toBeNull();
  expect(screen.queryByText("Đăng nhập để xem trang này")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  await wait(100);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("button", { name: /^Tài khoản: Lê Minh Châu/ })).toBeTruthy();
});

it("asks by itself when the network is back", async () => {
  const asked = account(offline, offline, offline, known);
  render(<AppShell activeNav="schedule"><p>page</p></AppShell>);
  await wait(3000);
  await act(async () => { window.dispatchEvent(new Event("online")); await vi.advanceTimersByTimeAsync(100); });
  expect(asked()).toBe(4);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("says once that the account is locked, whatever page is open, and neither asks again nor calls it a visitor", async () => {
  const asked = account(() => Promise.resolve(new Response("{}", { status: 403 })));
  render(<AppShell activeNav="schedule"><p>page</p></AppShell>);
  await wait(3000);
  expect(asked()).toBe(1);
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(screen.getByRole("heading", { name: "Tài khoản đã bị khóa" })).toBeTruthy();
  expect(screen.queryByText("page")).toBeNull();
});
