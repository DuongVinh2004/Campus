import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ChatPanel, type ChatMessage } from "./ChatPanel";
import { linkCitations } from "./ChatMarkdown";
import { groupByDay } from "./ConversationHistory";
import { ChatDraftActor, ChatDraftSessionProvider, RouteDraftChatPanel, type DraftSendLifecycle } from "./route-drafts";

afterEach(cleanup);
const question: ChatMessage = { id: "q", role: "user", content: "Số tín chỉ tối đa?" };
const answer: ChatMessage = { id: "a", role: "assistant", status: "success", content: "Tối đa 25 tín chỉ. [CIT-002] Có ngoại lệ. [CIT-009]",
  citations: [{ id: "c1", index: 1, title: "Quy chế đào tạo", place: "Điều 9" }, { id: "c2", index: 2, title: "Quy chế đào tạo", place: "Điều 12 · Trang 11" }] };

describe("source numbers inside an answer", () => {
  it("links only the numbers that have a source", () => {
    expect(linkCitations("Có. [CIT-001][CIT-002]", new Set([1]))).toBe("Có. [1](#nguon-1)[2]");
  });

  it("opens the source behind the number, and one card per document lists where the passages are", () => {
    const open = vi.fn();
    render(<ChatPanel messages={[question, answer]} onCitationClick={open} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem nguồn số 2" }));
    expect(open).toHaveBeenLastCalledWith("c2");
    expect(screen.queryByRole("button", { name: "Xem nguồn số 9" })).toBeNull();
    const card = screen.getByRole("button", { name: "Xem nguồn trích dẫn [1, 2]: Quy chế đào tạo" });
    expect(within(card).getByText("Điều 9; Điều 12 · Trang 11")).toBeTruthy();
  });
});

describe("states of a turn", () => {
  it("waits visibly until the first words arrive, then only says the text is not checked yet", () => {
    const { rerender } = render(<ChatPanel messages={[question]} isStreaming />);
    expect(screen.getByRole("status").textContent).toContain("Đang tìm câu trả lời");
    rerender(<ChatPanel messages={[question, { id: "a", role: "assistant", status: "streaming", content: "Tối đa" }]} isStreaming />);
    expect(screen.queryByText(/Đang tìm câu trả lời/)).toBeNull();
    expect(screen.getByText("Đang viết, chưa kiểm xong")).toBeTruthy();
  });

  it("lets a stopped question be asked again", () => {
    const retry = vi.fn();
    render(<ChatPanel messages={[question, { id: "a", role: "assistant", status: "stopped", content: "Bạn đã dừng." }]} onRetry={retry} />);
    fireEvent.click(screen.getByRole("button", { name: "Hỏi lại câu này" }));
    expect(retry).toHaveBeenCalledWith("a");
  });

  it("offers no retry when the server says the day's allowance is spent", () => {
    const hint = /DAY_SPENT_HINT = "([^"]+)"/.exec(readFileSync(resolve(__dirname, "../../../../../services/api/src/campus247/rag_v2/outcome/compose.py"), "utf8"))![1];
    const failed = (content: string): ChatMessage[] => [question, { id: "a", role: "assistant", status: "failed", content }];
    const { rerender } = render(<ChatPanel messages={failed(`Hôm nay trợ lý đã hết lượt trả lời. ${hint}`)} onRetry={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    rerender(<ChatPanel messages={failed("Trợ lý đang bận. Bạn thử lại sau ít phút.")} onRetry={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Thử lại" })).toBeTruthy();
  });

  it("shows the notice of a conversation being opened instead of the welcome", () => {
    render(<ChatPanel messages={[]} notice={<p>Đang mở</p>} />);
    expect(screen.getByText("Đang mở")).toBeTruthy();
    expect(screen.queryByText("Bạn cần hỗ trợ gì?")).toBeNull();
  });
});

describe("a question that may not have been sent", () => {
  const panel = (messages: ChatMessage[], send?: (content: string, lifecycle?: DraftSendLifecycle) => void) => <ChatDraftSessionProvider><ChatDraftActor value="actor">
    <RouteDraftChatPanel draftId="new" retainUntilAcknowledged messages={messages} onSendMessage={send} />
  </ChatDraftActor></ChatDraftSessionProvider>;

  it("is repeated above the composer only when the conversation no longer shows it", () => {
    const { rerender } = render(panel([], vi.fn()));
    fireEvent.change(screen.getByRole("textbox", { name: "Đặt câu hỏi" }), { target: { value: question.content } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
    expect(screen.getByText(/Câu hỏi này có thể chưa được gửi/)).toBeTruthy();
    rerender(panel([question, { id: "a", role: "assistant", status: "failed", content: "Chưa gửi được." }]));
    expect(screen.queryByText(/Câu hỏi này có thể chưa được gửi/)).toBeNull();
  });
});

it("splits the conversation list by pinned, today, past week and earlier", () => {
  const at = (day: string, extra = {}) => ({ id: day, title: day, created_at: `${day}T03:00:00Z`, ...extra });
  const groups = groupByDay([at("2026-10-01", { pinned: true }), at("2026-12-22"), at("2026-12-18"), at("2026-12-01"), at("2026-11-01")], "2026-12-22");
  expect(groups.map(group => [group.label, group.items.length])).toEqual([
    ["c3ConversationHistory.32", 1], ["chatx.today", 1], ["chatx.week", 1], ["chatx.older", 2]]);
});
