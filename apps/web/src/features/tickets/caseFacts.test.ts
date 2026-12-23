import { describe, expect, it } from "vitest";
import { caseFacts } from "./TicketDetailView";

describe("caseFacts", () => {
  it("does not repeat a field that the summary already says over several lines, or that was stored cut short", () => {
    const reason = "Em cần hỗ trợ.\n\nDòng hai: có dấu hai chấm\n" + "chi tiết ".repeat(80).trim();
    const summary = `Nội dung: ${reason}`;
    const stored = reason.replace(/\s+/g, " ").slice(0, 500);
    expect(caseFacts({ title: "Hỗ trợ", summary, fields: { reason: stored } })).toEqual({ rows: [], text: summary });
  });

  it("still shows a field the summary does not say", () => {
    expect(caseFacts({ title: "Hỗ trợ", summary: "Em cần bảng điểm", fields: { "Số bản": "2" } }).rows).toEqual([["Số bản", "2"]]);
  });
});
