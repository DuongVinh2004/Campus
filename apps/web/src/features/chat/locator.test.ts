import { describe, expect, it } from "vitest";
import { readableLocator } from "./locator";

const handbook = "Sổ tay sinh viên HUCE năm học 2026–2027";

describe("readableLocator", () => {
  it("drops the repeated title and the character range, keeps the page", () => {
    expect(readableLocator({ section_path: `${handbook} · trang 111 · chars 0:2437`, page_start: 111, page_end: 111 }, handbook)).toBe("Trang 111");
  });

  it("keeps article and clause names and adds the page when the path has none", () => {
    expect(readableLocator({ section_path: "Quy chế đào tạo · Chương II · Điều 12", page_start: 7, page_end: 8 }, "Quy chế đào tạo"))
      .toBe("Chương II · Điều 12 · Trang 7–8");
  });

  it("falls back to the paragraph id, then to the page, and never prints a raw range", () => {
    expect(readableLocator({ section_path: "chars 10:20", paragraph_id: "p-4" }, "x")).toBe("p-4");
    expect(readableLocator({ section_path: "", page_start: 3 }, "x")).toBe("Trang 3");
    expect(readableLocator({ section_path: "Char 1:2 · page 5-6" }, "x")).toBe("Trang 5–6");
    expect(readableLocator({}, "x")).toBe("");
  });
});
