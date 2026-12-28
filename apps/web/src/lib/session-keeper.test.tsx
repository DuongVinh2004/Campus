import { act, cleanup, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSessionKept } from "./session-keeper";

let answers: { status?: number; renewed?: boolean; seconds_left?: number }[];
let asked: number[];
beforeEach(() => {
  vi.useFakeTimers({ now: 0 });
  asked = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    expect([url, init?.method]).toEqual(["/v1/auth/renew", "POST"]);
    asked.push(Date.now() / 60_000);
    const { status = 200, ...body } = answers.shift() ?? { renewed: true, seconds_left: 3600 };
    return new Response(JSON.stringify(body), { status });
  });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });
const pass = async (minutes: number, busy: boolean) => {
  for (let i = 0; i < minutes; i++) { if (busy) fireEvent.keyDown(window, { key: "a" }); await act(async () => { await vi.advanceTimersByTimeAsync(60_000); }); }
};

it("renews while somebody types, about once in half an hour, and not when nobody is there", async () => {
  answers = [];
  const { result } = renderHook(() => useSessionKept("me", 3600));
  await pass(34, true);
  expect(asked).toEqual([]);
  await pass(56, true);
  expect(asked).toEqual([36, 72]);
  await pass(60, false);
  expect(asked).toEqual([36, 72, 108]); // still within twenty minutes of the last key; then nothing
  await pass(120, false);
  expect(asked).toHaveLength(3);
  expect(result.current).toBeNull();
});

it("says when the session ends once it cannot be moved any more", async () => {
  answers = [{ renewed: false, seconds_left: 24 * 60 }];
  const { result } = renderHook(() => useSessionKept("me", 3600));
  await pass(45, true);
  expect(asked).toEqual([36]);
  expect(result.current).toBeNull();
  await pass(7, true);
  expect(result.current?.getTime()).toBe(60 * 60_000);
  await pass(12, true);
  expect(result.current).toBeNull(); // over: the shell says the session has ended
});

it("tries again after a lost connection, and stops when the session is somebody else's", async () => {
  answers = [{ status: 503 }, { status: 409 }];
  renderHook(() => useSessionKept("me", 3600));
  await pass(50, true);
  expect(asked).toEqual([36, 37]);
});

it("does nothing for a visitor", async () => {
  answers = [];
  renderHook(() => useSessionKept(undefined, 60));
  await pass(5, true);
  expect(asked).toEqual([]);
});
