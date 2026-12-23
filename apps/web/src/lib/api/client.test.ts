import { describe, it, expect, vi, beforeEach } from "vitest";
import { ApiClient, ApiClientError, type ProblemDetails } from "./client";

describe("Typed API Client & Problem Mapping (TASK-WEB-API-001)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("handles successful JSON response", async () => {
    const mockData = { id: "ticket-123", status: "open" };
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => mockData,
    });

    const client = new ApiClient({ baseUrl: "https://api.example.com" });
    const result = await client.get<{ id: string; status: string }>("/v1/tickets/ticket-123");

    expect(result).toEqual(mockData);
    expect(global.fetch).toHaveBeenCalledWith(
      "https://api.example.com/v1/tickets/ticket-123",
      expect.objectContaining({ method: "GET" })
    );
  });

  it("says what a status means when the problem body has no sentence, and blames the form only for a refused form", async () => {
    const said = async (status: number, body: unknown) => {
      global.fetch = vi.fn().mockResolvedValue({ ok: false, status, headers: new Headers(), json: async () => body });
      return (await new ApiClient().get("/v1/rooms").catch((error: ApiClientError) => error) as ApiClientError).message;
    };
    expect(await said(500, { title: "Internal Server Error", status: 500 })).toBe("Máy chủ gặp lỗi. Hãy thử lại sau ít phút.");
    expect(await said(503, { detail: "" })).toBe("Máy chủ đang tạm nghỉ. Hãy thử lại sau ít phút.");
    expect(await said(422, { detail: [{ loc: ["body", "title"], msg: "too short" }] })).toBe("Hãy kiểm tra lại các ô trong biểu mẫu.");
    expect(await said(409, { detail: "Phòng đã có người đặt." })).toBe("Phòng đã có người đặt.");
  });

  it("safely maps RFC 9457 Problem Details error response", async () => {
    const problem: ProblemDetails = {
      type: "https://campus247.example/problems/validation-failed",
      title: "Dữ liệu không hợp lệ",
      status: 422,
      detail: "Một hoặc nhiều trường cần được sửa.",
      code: "VALIDATION_FAILED",
      request_id: "req-abc-123",
      retryable: false,
      errors: [{ code: "REQUIRED", pointer: "/subject", detail: "Bắt buộc nhập tiêu đề" }],
    };

    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 422,
      headers: new Headers({
        "content-type": "application/problem+json",
        "x-request-id": "req-abc-123",
      }),
      json: async () => problem,
    });

    const client = new ApiClient();

    await expect(client.post("/v1/tickets", {})).rejects.toThrowError(ApiClientError);

    try {
      await client.post("/v1/tickets", {});
    } catch (err) {
      const apiErr = err as ApiClientError;
      expect(apiErr.problem.code).toBe("VALIDATION_FAILED");
      expect(apiErr.problem.status).toBe(422);
      expect(apiErr.problem.request_id).toBe("req-abc-123");
      expect(apiErr.problem.errors?.length).toBe(1);
    }
  });

  it("negative path: handles unexpected network failure safely without exposing internal stack traces", async () => {
    global.fetch = vi.fn().mockRejectedValue(new Error("Network connection dropped"));

    const client = new ApiClient();
    try {
      await client.get("/v1/schedule/me");
      expect.unreachable();
    } catch (err) {
      const apiErr = err as ApiClientError;
      expect(apiErr).toBeInstanceOf(ApiClientError);
      expect(apiErr.problem.code).toBe("NETWORK_ERROR");
      expect(apiErr.problem.status).toBe(0);
      expect(apiErr.problem.retryable).toBe(true);
    }
  });

  it("never shows the English reason phrase of a non-JSON error", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false, status: 500, statusText: "Internal Server Error", headers: new Headers({ "content-type": "text/plain" }),
      json: async () => { throw new SyntaxError("not json"); },
    });
    const error = await new ApiClient({ baseUrl: "https://api.example.com" }).get("/v1/policy-simulator/topics").catch((e: unknown) => e) as ApiClientError;
    expect(error).toBeInstanceOf(ApiClientError);
    expect(error.problem.detail).toBe("Máy chủ gặp lỗi. Hãy thử lại sau ít phút.");
    expect(error.message).not.toMatch(/Internal Server Error/);
  });

  it("does not show a server fault explained in English, and keeps one explained in Vietnamese", async () => {
    const answer = (detail: string) => { global.fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: 503, title: "Service Unavailable", detail }), { status: 503 })); };
    const message = () => new ApiClient().get("/v1/tickets/t-1").catch((e: Error) => e.message);
    answer("Conversation storage unavailable");
    expect(await message()).toBe("Máy chủ đang tạm nghỉ. Hãy thử lại sau ít phút.");
    answer("Chưa nhận tệp vì dịch vụ quét mã độc chưa sẵn sàng.");
    expect(await message()).toBe("Chưa nhận tệp vì dịch vụ quét mã độc chưa sẵn sàng.");
  });

  it("words a 429 in Vietnamese, and keeps the limit that already explains itself", async () => {
    const answer = (detail: string) => { global.fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: 429, detail }), { status: 429 })); };
    const message = () => new ApiClient().get("/v1/tickets/t-1").catch((e: Error) => e.message);
    answer("Rate limit exceeded. Maximum 20 requests per 60s.");
    expect(await message()).toBe("Bạn thao tác quá nhanh. Hãy chờ một phút rồi thử lại.");
    answer("Đã quá số thông báo cho phép trong ngày.");
    expect(await message()).toBe("Đã quá số thông báo cho phép trong ngày.");
  });
});
