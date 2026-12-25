import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "./client";
import { isSessionExpired, sessionExpiredMessage } from "./session-message";
import { ANSWER_WITHIN_MS, SLOW_ANSWER_WITHIN_MS, answerWithin } from "./timeout";
import { vietnameseValidity } from "@/components/FormValidationVi";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); document.documentElement.lang = "vi"; });

const failWith = async (error: unknown, method: "get" | "post" = "get") => {
  vi.stubGlobal("fetch", vi.fn(async () => { throw error; }));
  return new ApiClient()[method]("/v1/rooms").then(() => null, (caught: ApiClientError) => caught);
};

describe("an unanswered request", () => {
  it("ends by itself, sooner for ordinary calls than for the ones that wait for a model or a build", () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    answerWithin("/v1/rooms/book");
    answerWithin("/v1/registration/previews/p1:confirm");
    answerWithin("/v1/staff/tickets/t1/agent-brief");
    answerWithin("/v1/training/previews/p1:confirm");
    expect(timeout.mock.calls.map(([limit]) => limit)).toEqual([ANSWER_WITHIN_MS, ANSWER_WITHIN_MS, SLOW_ANSWER_WITHIN_MS, SLOW_ANSWER_WITHIN_MS]);
  });

  it("is a network problem, and after a write it says that the result is not known", async () => {
    const late = new DOMException("signal timed out", "TimeoutError");
    expect(await failWith(late)).toMatchObject({ status: 0, code: "NETWORK_ERROR", message: "Máy chủ chưa trả lời. Hãy thử lại sau ít phút." });
    expect((await failWith(late, "post"))!.message).toContain("chưa rõ đã ghi hay chưa");
    expect((await failWith(new TypeError("Failed to fetch"), "post"))!.message).toBe("Chưa kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại.");
  });
});

describe("the fixed messages", () => {
  const status = (code: number) => new ApiClientError({ type: "", title: "", status: code, detail: "", code: "X" }).message;

  it("follow the language of the page, and the pages still recognise an ended session", async () => {
    expect(status(401)).toContain("Phiên đăng nhập");
    expect(isSessionExpired(status(401))).toBe(true);
    document.documentElement.lang = "en";
    expect(status(401)).toBe(sessionExpiredMessage());
    expect(status(401)).toContain("sign in again");
    expect(isSessionExpired(status(401))).toBe(true);
    expect(status(429)).toContain("too fast");
    expect(status(503)).toContain("try again");
    expect((await failWith(new TypeError("Failed to fetch")))!.message).toContain("Cannot reach the server");
  });

  it("include the browser's own check of a form field", () => {
    const field = Object.assign(document.createElement("input"), { required: true });
    expect(vietnameseValidity(field)).toBe("Hãy nhập thông tin này.");
    document.documentElement.lang = "en";
    expect(vietnameseValidity(field)).toBe("Please fill in this box.");
  });
});
