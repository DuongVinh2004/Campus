import React from "react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { AnswerFeedback } from "./AnswerFeedback";

describe("AnswerFeedback Component (TASK-WEB-CHAT-002)", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders helpful and not-helpful buttons bound to immutable answerId", async () => {
    const handleFeedback = vi.fn().mockResolvedValue(undefined);
    render(
      <AnswerFeedback
        answerId="ans-0199c9ac-4d7c"
        onFeedbackSubmit={handleFeedback}
      />
    );

    const helpfulBtn = screen.getByRole("button", { name: "Hữu ích" });
    const notHelpfulBtn = screen.getByRole("button", { name: "Chưa hữu ích" });

    expect(helpfulBtn).toBeDefined();
    expect(notHelpfulBtn).toBeDefined();

    fireEvent.click(helpfulBtn);

    expect(handleFeedback).toHaveBeenCalledWith("ans-0199c9ac-4d7c", "helpful", undefined);
    await screen.findByText(/Cảm ơn bạn đã phản hồi!/i);
  });

  it("handles retryable error state accessibly", async () => {
    const handleFeedback = vi.fn().mockRejectedValue(new Error("Lỗi mạng"));
    render(
      <AnswerFeedback
        answerId="ans-0199c9ac-4d7c"
        onFeedbackSubmit={handleFeedback}
      />
    );

    const helpfulBtn = screen.getByRole("button", { name: "Hữu ích" });
    fireEvent.click(helpfulBtn);

    const errorAlert = await screen.findByRole("alert");
    expect(errorAlert).toBeDefined();
    expect(screen.getByText(/Chưa gửi được đánh giá/i)).toBeDefined();

    const retryBtn = screen.getByRole("button", { name: "Thử lại" });
    expect(retryBtn).toBeDefined();
  });

  it("shows the rating stored earlier, and lets it be changed", () => {
    const { rerender } = render(<AnswerFeedback answerId="a1" onFeedbackSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Hữu ích" })).toHaveAttribute("aria-pressed", "false");
    rerender(<AnswerFeedback answerId="a1" rated="helpful" onFeedbackSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Hữu ích" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));
    expect(screen.getByRole("button", { name: "Hữu ích" })).toHaveAttribute("aria-pressed", "false");
  });

  it("displays success confirmation after successful submission", async () => {
    const handleFeedback = vi.fn().mockResolvedValue(undefined);
    render(
      <AnswerFeedback
        answerId="ans-0199c9ac-4d7c"
        onFeedbackSubmit={handleFeedback}
      />
    );

    const notHelpfulBtn = screen.getByRole("button", { name: "Chưa hữu ích" });
    fireEvent.click(notHelpfulBtn);
    // It asks why first; skipping still sends the rating.
    fireEvent.click(screen.getByRole("button", { name: "Bỏ qua, chỉ gửi đánh giá" }));

    const successMsg = await screen.findByText(/Cảm ơn bạn đã phản hồi!/i);
    expect(successMsg).toBeDefined();
    expect(handleFeedback).toHaveBeenCalledWith("ans-0199c9ac-4d7c", "not_helpful", undefined);
  });

  it("sends the chosen reason and the student's own words with a not-helpful rating", async () => {
    const handleFeedback = vi.fn().mockResolvedValue(undefined);
    render(<AnswerFeedback answerId="a1" onFeedbackSubmit={handleFeedback} />);
    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));
    fireEvent.click(screen.getByRole("button", { name: "Khó hiểu" }));
    fireEvent.change(screen.getByLabelText(/Nói thêm/), { target: { value: "  bảng học phí đọc không ra  " } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi phản hồi" }));
    await screen.findByText(/Cảm ơn bạn đã phản hồi!/i);
    expect(handleFeedback).toHaveBeenCalledWith("a1", "not_helpful", "Khó hiểu — bảng học phí đọc không ra");
  });
});
