import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { accountApi, type AccountProfile } from "../../lib/account-api";
import sentences from "./ask-back-sentences.json";
import { asksWho } from "./chat-text";
import { OwnDetails } from "./OwnDetails";

let role = "STUDENT";
vi.mock("../../lib/shell-actor", () => ({ useShellRole: () => role }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); role = "STUDENT"; });

const profile = (place: Record<string, string>) => vi.spyOn(accountApi, "profile").mockResolvedValue(
  { place: Object.entries(place).map(([key, value]) => ({ key, label: key, value })) } as unknown as AccountProfile);
const both = sentences[0].text;

describe("what the assistant asks", () => {
  it.each(sentences)("$text", ({ text, asks }) => {
    expect(asksWho(`Đơn giá ghi trong bảng. [1]\n\n${text}`)).toEqual({ cohort: asks.includes("cohort"), program: asks.includes("program") });
  });
  it("an ordinary answer asks nothing", () => {
    expect(asksWho("Khóa 67 ngành Kiến trúc nộp trước ngày 15.")).toEqual({ cohort: false, program: false });
  });
});

describe("the student's own cohort and programme", () => {
  it("are offered, and go into the question only when pressed", async () => {
    profile({ class_code: "67PM1", cohort: "K67", program_code: "Công nghệ thông tin" });
    const ask = vi.fn();
    render(<OwnDetails asked="Học phí một tín chỉ bao nhiêu?" answer={both} waiting={false} onAsk={ask} />);
    const button = await screen.findByRole("button", { name: "Hỏi lại cho K67, ngành Công nghệ thông tin" });
    expect(ask).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(ask).toHaveBeenCalledWith("Học phí một tín chỉ bao nhiêu? (K67, ngành Công nghệ thông tin)");
  });

  it("a cohort the question names stays the one it is about", async () => {
    profile({ cohort: "K67", program_code: "Kiến trúc" });
    const ask = vi.fn();
    render(<OwnDetails asked="Học phí K70 bao nhiêu?" answer={both} waiting={false} onAsk={ask} />);
    fireEvent.click(await screen.findByRole("button", { name: "Hỏi lại cho ngành Kiến trúc" }));
    expect(ask).toHaveBeenCalledWith("Học phí K70 bao nhiêu? (ngành Kiến trúc)");
  });

  it("the profile is not read for an answer that asks nothing, for staff, or twice for the same question", async () => {
    const read = profile({ cohort: "K67", program_code: "Kiến trúc" });
    const { rerender } = render(<OwnDetails asked="Học phí?" answer="Đơn giá là 500.000 đồng." waiting={false} onAsk={vi.fn()} />);
    role = "LECTURER";
    rerender(<OwnDetails asked="Học phí?" answer={both} waiting={false} onAsk={vi.fn()} />);
    expect(read).not.toHaveBeenCalled();
    role = "STUDENT";
    rerender(<OwnDetails asked="Học phí? (K67, ngành Kiến trúc)" answer={sentences[2].text} waiting={false} onAsk={vi.fn()} />);
    await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("without a profile the question stays open as before", async () => {
    const read = vi.spyOn(accountApi, "profile").mockRejectedValue(new Error("off"));
    render(<OwnDetails asked="Học phí?" answer={both} waiting={false} onAsk={vi.fn()} />);
    await waitFor(() => expect(read).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
  });
});
