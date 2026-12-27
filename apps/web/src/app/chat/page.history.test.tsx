import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import ChatPage from "./page";
import { FAILED_GUIDANCE } from "../../features/chat/sse";
vi.mock("../../features/chat/ConversationHistory", () => ({ ConversationHistory: () => null }));

const conv = "019a0000-0024-7000-8000-000000000010";
const id = "019a0000-0024-7000-8000-000000000011";
function response(legacy = false) {
  const final_result = { conversation_id: conv, message_id: id, status: "abstained",
    response_class: "safe_refusal", content: "Chưa đủ nguồn synthetic.", citations: [] };
  return { items: [{ id, conversation_id: conv, sequence_no: 2, sender_type: "ASSISTANT",
    content: final_result.content, content_format: "MARKDOWN_SAFE", citations: [],
    created_at: "2026-10-06T00:00:00Z", ...(!legacy ? { final_result } : {}) }],
    page: { next_cursor: null as string | null, has_more: false } };
}
beforeEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  window.history.replaceState(null, "", `/chat?conversation_id=${conv}`);
});
afterEach(() => { cleanup(); window.history.replaceState(null, "", "/chat"); window.localStorage.removeItem("campus247_token"); vi.restoreAllMocks(); });
describe("chat refresh recovery", () => {
  it("marks the answer the reader rated before the page was reloaded", async () => {
    const saved = response();
    const answer = { ...saved, items: [{ ...saved.items[0], content: "Câu trả lời đã lưu.",
      final_result: { ...saved.items[0].final_result!, status: "answered", response_class: "tool_result", content: "Câu trả lời đã lưu." } }] };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => ({ ok: true, status: 200,
      json: async () => String(url).endsWith(`/v1/conversations/${conv}/feedback`) ? { items: [{ message_id: id, rating: "NOT_HELPFUL" }] } : answer }) as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Chưa hữu ích" })).toHaveAttribute("aria-pressed", "true"));
    expect(screen.getByRole("button", { name: "Hữu ích" })).toHaveAttribute("aria-pressed", "false");
  });
  it("restores the citation summary and opens its verified source after refresh", async () => {
    const page = response();
    const mapping = { turn_citation_id: "CIT-001", citation: {
      citation_id: id, source_id: conv, document_version_id: conv,
      source_title: "Synthetic source", canonical_uri: "synthetic://audit/source", version_label: "v1",
      source_status: "SYNTHETIC", locator: { section_path: "Section 1" }, quote: "Synthetic quote",
    } };
    const final = { ...page.items[0].final_result!, status: "answered", response_class: "grounded_answer",
      content: "Verified answer [CIT-001]", citations: [mapping] };
    const body = { ...page, items: [{ ...page.items[0], content: final.content,
      citations: [mapping.citation], final_result: final }] };
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => body } as Response);
    render(<ChatPage />);
    const summary = await screen.findByRole("button", { name: /Xem nguồn trích dẫn \[1\]/ });
    fireEvent.click(summary);
    expect(await screen.findByRole("dialog", { name: "Nguồn của câu trả lời" })).toBeDefined();
    expect(screen.getByRole("heading", { name: /Synthetic source$/ })).toBeDefined();
  });
  it("discards an expired local token and restores committed history with cookies", async () => {
    window.localStorage.setItem("campus247_token", btoa(JSON.stringify({ exp: 1 })) + ".signature");
    const fetcher = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => response() } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText("Chưa đủ nguồn synthetic.")).toBeDefined());
    expect(fetcher.mock.calls[0][0]).toContain(`/v1/conversations/${conv}/messages?limit=100`);
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).has("Authorization")).toBe(false);
    expect(window.localStorage.getItem("campus247_token")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("restores a committed final via authenticated GET without recreating a conversation", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => response() } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText("Chưa đủ nguồn synthetic.")).toBeDefined());
    expect(screen.getByText("Chưa có nguồn trả lời")).toBeDefined();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith(expect.stringContaining(`/v1/conversations/${conv}/messages?limit=100`),
      expect.objectContaining({ credentials: "include", cache: "no-store" }));
  });
  it("shows legacy content as unknown and never as a successful answer", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => response(true) } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText(FAILED_GUIDANCE)).toBeDefined());
    expect(screen.queryByText("Chưa đủ nguồn synthetic.")).toBeNull();
    expect(screen.getByText("Chưa xác nhận")).toBeDefined();
  });
  it("blocks send after unauthorized restore without leaking old history", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: false, status: 401 } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText(/Phiên đăng nhập đã hết hạn/)).toBeDefined());
    fireEvent.change(screen.getByLabelText(/Đặt câu hỏi/), { target: { value: "Synthetic question" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi/i }));
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Chưa đủ nguồn synthetic.")).toBeNull();
  });
  it("publishes no partial history when a later page fails", async () => {
    const first = response(); first.page = { next_cursor: id, has_more: true };
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => first } as Response)
      .mockResolvedValueOnce({ ok: false, status: 503 } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText(/Chưa mở được hội thoại này/)).toBeDefined());
    expect(screen.queryByText("Chưa đủ nguồn synthetic.")).toBeNull();
  });
  it("says that the last question has no answer and offers to ask it again", async () => {
    const question = { id, conversation_id: conv, sequence_no: 1, sender_type: "USER", content: "Bao giờ thi cuối kỳ?", content_format: "TEXT", citations: [], created_at: "2026-10-06T00:00:00Z" };
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => ({ items: [question], page: { next_cursor: null, has_more: false } }) } as Response);
    render(<ChatPage />);
    expect(await screen.findByText(/Câu này chưa có câu trả lời/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Hỏi lại/ })).toBeEnabled();
  });

  it("starts a new chat without deleting server history", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => response() } as Response);
    render(<ChatPage />);
    await waitFor(() => expect(screen.getByText("Chưa đủ nguồn synthetic.")).toBeDefined());
    fireEvent.click(screen.getAllByRole("button", { name: /Hội thoại mới/ })[0]);
    expect(new URL(window.location.href).searchParams.has("conversation_id")).toBe(false);
    expect(screen.queryByText("Chưa đủ nguồn synthetic.")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
