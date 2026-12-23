import { expect, it, vi } from "vitest";
import { en } from "./en";

it("downloads the English text only when it is asked for, once", async () => {
  vi.resetModules(); // the test setup registers English; a browser starts without it
  const { MESSAGES, loadLanguage } = await import("./messages");
  expect(loadLanguage("vi")).toBeNull();
  expect(MESSAGES.en).toBeUndefined();
  const first = loadLanguage("en");
  expect(loadLanguage("en")).toBe(first);
  await first;
  expect(MESSAGES.en).toEqual(en);
  expect(loadLanguage("en")).toBeNull();
});
