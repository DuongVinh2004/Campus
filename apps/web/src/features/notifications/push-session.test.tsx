import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AppShell } from "../../components/AppShell";

const ENDPOINT = "https://fcm.googleapis.com/fcm/send/shared";
const actor = { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic student", roles: ["STUDENT"] };

let calls: string[];
let assign: ReturnType<typeof vi.fn>;
let subscription: { endpoint: string; unsubscribe: ReturnType<typeof vi.fn> };

function server({ mine = true, remove = () => Promise.resolve(Response.json({ removed: 1 })) } = {}) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = String(input).replace(/^https?:\/\/[^/]+/, "");
    calls.push(path);
    if (path.endsWith("subscriptions:remove")) return remove();
    if (path.endsWith("subscriptions:check")) return Response.json({ mine });
    return Response.json(actor);
  });
}

beforeEach(() => {
  calls = [];
  assign = vi.fn();
  subscription = { endpoint: ENDPOINT, unsubscribe: vi.fn(async () => { calls.push("browser:unsubscribe"); return true; }) };
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("location", { ...window.location, assign });
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: {
    getRegistration: async () => ({ pushManager: { getSubscription: async () => subscription } }),
  } });
});
afterEach(() => {
  cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs();
  delete (navigator as unknown as Record<string, unknown>).serviceWorker;
});

const account = () => screen.findByRole("button", { name: /^Tài khoản: Synthetic student/ });
const signOut = async () => { fireEvent.click(await account()); fireEvent.click(await screen.findByRole("button", { name: "Đăng xuất" })); };
const logout = (path: string) => path.endsWith("/v1/auth/logout");

describe("push subscription of this browser", () => {
  it("is removed on the server and in the browser before the session ends", async () => {
    server();
    render(<AppShell activeNav="tickets"><p>Nội dung</p></AppShell>);
    await signOut();
    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith("/login"));
    expect(subscription.unsubscribe).toHaveBeenCalled();
    const removed = calls.findIndex((path) => path.endsWith("subscriptions:remove"));
    expect(removed).toBeGreaterThanOrEqual(0);
    expect(removed).toBeLessThan(calls.findIndex(logout));
  });

  it("is dropped in the browser when the server refuses the removal, and sign-out goes on", async () => {
    server({ remove: () => Promise.reject(new TypeError("offline")) });
    render(<AppShell activeNav="tickets"><p>Nội dung</p></AppShell>);
    await signOut();
    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith("/login"));
    expect(subscription.unsubscribe).toHaveBeenCalled();
    expect(calls.some(logout)).toBe(true);
  });

  it("does not hold sign-out for a server that never answers", async () => {
    server({ remove: () => new Promise<Response>(() => {}) });
    render(<AppShell activeNav="tickets"><p>Nội dung</p></AppShell>);
    await account();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await signOut();
    await vi.advanceTimersByTimeAsync(4000);
    expect(subscription.unsubscribe).toHaveBeenCalled();
    expect(calls.some(logout)).toBe(true);
    expect(assign).toHaveBeenCalledWith("/login");
  });

  it("is dropped when someone else is now signed in on this browser", async () => {
    server({ mine: false });
    render(<AppShell activeNav="tickets"><p>Nội dung</p></AppShell>);
    await vi.waitFor(() => expect(subscription.unsubscribe).toHaveBeenCalled());
  });

  it("stays when it belongs to the signed-in person", async () => {
    server({ mine: true });
    render(<AppShell activeNav="tickets"><p>Nội dung</p></AppShell>);
    await vi.waitFor(() => expect(calls.some((path) => path.endsWith("subscriptions:check"))).toBe(true));
    await account();
    expect(subscription.unsubscribe).not.toHaveBeenCalled();
  });
});
