import { describe, expect, it } from "vitest";
import { groupCitations } from "./citation-groups";

describe("groupCitations", () => {
  it("gives passages of one document one chip and keeps the order of first mention", () => {
    expect(groupCitations([
      { id: "a", index: 1, title: "Sổ tay sinh viên" },
      { id: "b", index: 2, title: "Quyết định 94/QĐ" },
      { id: "c", index: 3, title: "Quyết định 94/QĐ " },
    ])).toEqual([
      { id: "a", indexes: [1], title: "Sổ tay sinh viên" },
      { id: "b", indexes: [2, 3], title: "Quyết định 94/QĐ" },
    ]);
  });
});
