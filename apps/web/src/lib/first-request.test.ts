import { afterEach, expect, it, vi } from "vitest";
import { FIRST_REQUEST_SCRIPT, takeFirst } from "./first-request";

const run = () => new Function(FIRST_REQUEST_SCRIPT)();
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); delete window.__campusFirst; window.history.replaceState(null, "", "/"); });

it("asks for the account and the features at once, and gives each answer to one caller", async () => {
  const fetcher = vi.fn(async (url: string) => new Response(url));
  vi.stubGlobal("fetch", fetcher);
  run();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([expect.stringMatching(/\/v1\/users\/me$/), expect.stringMatching(/\/v1\/features$/)]);
  expect(fetcher).toHaveBeenCalledWith(expect.anything(), { credentials: "include", cache: "no-store" });
  expect(await (await takeFirst("me"))!.text()).toMatch(/users\/me$/);
  expect(takeFirst("me")).toBeNull();
  expect(takeFirst("features")).not.toBeNull();
});

it("does not use an old answer", () => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
  run();
  vi.advanceTimersByTime(30_000);
  expect(takeFirst("me")).toBeNull();
});

it.each(["/login", "/offline"])("asks nothing on %s", path => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  window.history.replaceState(null, "", path);
  run();
  expect(fetcher).not.toHaveBeenCalled();
});
