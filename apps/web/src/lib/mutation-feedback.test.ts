import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installMutationObserver, isSilent, successMessage, type MutationOutcome } from "./mutation-feedback";

describe("successMessage", () => {
  it.each([
    ["POST", "/v1/staff/tickets/t1/claim", "Đã nhận xử lý hồ sơ."],
    ["POST", "/v1/staff/tickets/t1/status", "Đã cập nhật trạng thái hồ sơ."],
    ["POST", "/v1/rooms/requests/b1/decision", "Đã ghi quyết định cho yêu cầu phòng."],
    ["POST", "/v1/rooms/bookings/b1/cancel", "Đã hủy lượt đặt phòng."],
    ["POST", "/v1/rooms/book", "Đã đặt phòng."],
    ["POST", "/v1/announcements:withdraw-confirm", "Đã thu hồi thông báo."],
    ["POST", "/v1/learning/questions/q1/replies", "Đã gửi trả lời."],
    ["POST", "/v1/learning/versions/v1/questions", "Đã gửi câu hỏi."],
    ["POST", "/v1/learning/replies/r1/endorse", "Đã xác nhận câu trả lời."],
    ["POST", "/v1/learning/versions/v1/publish", "Đã công bố học liệu."],
    ["DELETE", "/v1/students/me/schedule/events/e1", "Đã cập nhật lịch cá nhân."],
    ["DELETE", "/v1/learning/me/something/1", "Đã xóa."],
    ["PATCH", "/v1/learning/unknown/1", "Đã lưu thay đổi."],
  ])("%s %s → %s", (method, url, message) => {
    expect(successMessage(method, url)).toBe(message);
  });

  it.each([
    ["POST", "/v1/rooms/book/preview"],
    ["POST", "/v1/announcements:audience-preview"],
    ["POST", "/v1/announcements/a1:publish-preview"],
    ["POST", "/v1/policy-simulator/evaluate"],
    ["POST", "/v1/staff/tickets/t1/agent-brief"],
    ["POST", "/v1/learning/action-previews"],
    ["PUT", "/v1/learning/me/reader-state/v1"],
    ["POST", "/v1/conversations"],
    ["POST", "/v1/notifications/n1/read"],
    ["POST", "/v1/knowledge/platform/search-preview"],
    ["POST", "/v1/input/image:ocr"],
    ["POST", "/v1/input/voice:transcribe"],
    ["POST", "/v1/conversations/c1/messages:stream"],
    ["POST", "/v1/assistant/surface:resolve"],
  ])("%s %s stays silent", (method, url) => {
    expect(isSilent(method, url)).toBe(true);
  });
});

describe("installMutationObserver", () => {
  const original = window.fetch;
  let outcomes: MutationOutcome[];
  let stop: () => void;

  beforeEach(() => {
    outcomes = [];
    window.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("fail")) return new Response(JSON.stringify({ detail: "Không đúng thời gian." }), { status: 422 });
      return new Response("{}", { status: 200 });
    }) as typeof fetch;
    stop = installMutationObserver(outcome => outcomes.push(outcome));
  });
  afterEach(() => { stop(); window.fetch = original; });

  it("reports a successful write", async () => {
    await window.fetch("/v1/staff/tickets/t1/claim", { method: "POST" });
    expect(outcomes).toEqual([{ kind: "success", message: "Đã nhận xử lý hồ sơ." }]);
  });

  it("reports the API's own words when a write fails", async () => {
    await window.fetch("/v1/rooms/requests/fail/decision", { method: "POST" });
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(outcomes).toEqual([{ kind: "error", message: "Không đúng thời gian." }]);
  });

  it("ignores reads, previews and other sites", async () => {
    await window.fetch("/v1/staff/tickets");
    await window.fetch("/v1/rooms/book/preview", { method: "POST" });
    await window.fetch("https://example.org/v1/tickets", { method: "POST" });
    expect(outcomes).toEqual([]);
  });
});
