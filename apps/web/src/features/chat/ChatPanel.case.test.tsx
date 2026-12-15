import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ChatPanel, type ChatMessage } from "./ChatPanel";

const appeal: ChatMessage[] = [
  { id: "q", role: "user", content: "Tôi muốn phúc khảo điểm thi môn Giải tích 1 thì làm thế nào?" },
  { id: "01a279ab-3c22-74be-9d29-8f9e80b79fce", role: "assistant", status: "success", content: "Sinh viên đăng ký phúc khảo trực tuyến. [1]" },
];
const plain: ChatMessage[] = [
  { id: "q", role: "user", content: "Điều kiện xét học bổng khuyến khích học tập là gì?" },
  { id: "01a279ab-296a-7ff0-a201-fd1b4e1042a9", role: "assistant", status: "success", content: "Khá trở lên. [1]" },
];
const refused: ChatMessage[] = [
  { id: "q", role: "user", content: "Giá vé tháng xe buýt cho sinh viên là bao nhiêu?" },
  { id: "a", role: "assistant", status: "abstained", responseClass: "insufficient_evidence", content: "Mình chưa tìm thấy nguồn phù hợp." },
];

describe("from a question to a prefilled case (core feature 2)", () => {
  afterEach(() => cleanup());

  it("offers the matching case under an answer and hands over the question as answered", () => {
    const onPrepareCase = vi.fn();
    render(<ChatPanel messages={appeal} onPrepareCase={onPrepareCase} />);
    const card = screen.getByTestId("case-suggestion");
    expect(card.textContent).toContain("phúc khảo");
    fireEvent.click(screen.getByRole("button", { name: /Tạo hồ sơ phúc khảo/ }));
    expect(onPrepareCase).toHaveBeenCalledWith(appeal[0].content, "GRADE_APPEAL", true);
  });

  it("offers nothing for an information question, for staff, during streaming or after a refusal", () => {
    render(<ChatPanel messages={plain} onPrepareCase={vi.fn()} />);
    expect(screen.queryByTestId("case-suggestion")).toBeNull();
    cleanup();
    render(<ChatPanel messages={appeal} onPrepareCase={vi.fn()} audience="staff" />);
    expect(screen.queryByTestId("case-suggestion")).toBeNull();
    cleanup();
    render(<ChatPanel messages={[appeal[0], { ...appeal[1], status: "streaming" }]} onPrepareCase={vi.fn()} />);
    expect(screen.queryByTestId("case-suggestion")).toBeNull();
    cleanup();
    render(<ChatPanel messages={[appeal[0], { ...refused[1] }]} onPrepareCase={vi.fn()} />);
    expect(screen.queryByTestId("case-suggestion")).toBeNull();
  });
});

describe("a refusal feeds the knowledge loop (core feature 3)", () => {
  afterEach(() => cleanup());

  it("lets the student report the unanswered question right under the refusal", () => {
    render(<ChatPanel messages={refused} onFeedbackSubmit={vi.fn()} onHandover={vi.fn()} />);
    fireEvent.click(screen.getByTestId("gap-report-abstain"));
    const dialog = screen.getByRole("dialog");
    expect((dialog.querySelector("textarea") as HTMLTextAreaElement).value).toBe(refused[0].content);
  });

  it("does not offer a report for a clarification question", () => {
    render(<ChatPanel messages={[refused[0], { ...refused[1], responseClass: "clarification_request" }]} onFeedbackSubmit={vi.fn()} />);
    expect(screen.queryByTestId("gap-report-abstain")).toBeNull();
  });
});
