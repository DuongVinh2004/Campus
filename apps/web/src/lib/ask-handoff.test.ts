import { afterEach, expect, it, vi } from "vitest";
import { keepUnsent, markAsk, takeAsk, takeUnsent } from "./ask-handoff";

afterEach(() => { vi.restoreAllMocks(); window.sessionStorage.clear(); });

it("hands a question over once, and only the very question that was asked", () => {
  markAsk("  Học phí bao nhiêu?  ");
  expect(takeAsk("Học phí bao nhiêu?")).toBe(true);
  expect(takeAsk("Học phí bao nhiêu?")).toBe(false);
});

it("does not send a question that merely came in the address", () => {
  expect(takeAsk("Câu hỏi trong đường dẫn")).toBe(false);
  markAsk("Câu khác");
  expect(takeAsk("Câu hỏi trong đường dẫn")).toBe(false);
  expect(takeAsk("Câu khác")).toBe(false); // the mark does not wait for a later page
});

it("falls back to filling the box when the browser refuses storage", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("refused"); });
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("refused"); });
  expect(() => markAsk("Học phí?")).not.toThrow();
  expect(takeAsk("Học phí?")).toBe(false);
});

it("gives an unsent question back to the one who wrote it, and a visitor's to whoever signs in", () => {
  keepUnsent("Học phí?", "sv-1");
  expect(takeUnsent("sv-2")).toBe("");
  expect(takeUnsent("sv-1")).toBe(""); // gone with the first reader
  keepUnsent("Học phí?", "sv-1");
  expect(takeUnsent("sv-1")).toBe("Học phí?");
  keepUnsent("Học phí?");
  expect(takeUnsent("sv-2")).toBe("Học phí?");
});

it("forgets an unsent question after half an hour", () => {
  vi.spyOn(Date, "now").mockReturnValue(1_000_000);
  keepUnsent("Học phí?", "sv-1");
  vi.spyOn(Date, "now").mockReturnValue(1_000_000 + 31 * 60_000);
  expect(takeUnsent("sv-1")).toBe("");
});
