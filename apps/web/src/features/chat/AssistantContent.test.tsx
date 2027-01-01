import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const real = vi.hoisted(() => ({ fails: true }));
vi.mock("./ChatMarkdown", async (original) => {
  if (real.fails) throw new Error("no network");
  return original();
});
import { AssistantContent } from "./AssistantContent";

afterEach(cleanup);

describe("an answer whose reader could not be fetched", () => {
  it("is shown in plain words, with its steps and its table, and offers to try again", async () => {
    render(<AssistantContent content={"## Cách nộp\n**Hạn nộp** là 12/01 [1](#nguon-1)"} blocks={[
      { type: "steps", items: ["Điền đơn", "Gửi đơn"] }, { type: "table", columns: ["Khóa", "Mức"], rows: [["67", "456.000 đồng"]] }]} />);
    const text = (await screen.findByText(/Hạn nộp là 12\/01 \[1\]/)).textContent!;
    expect(text).toBe("Cách nộp\nHạn nộp là 12/01 [1]\n1. Điền đơn\n2. Gửi đơn\nKhóa: 67; Mức: 456.000 đồng");
    real.fails = false;
    fireEvent.click(screen.getByRole("button", { name: "Tải lại cách trình bày" }));
    expect(document.querySelector("[aria-busy]")).not.toBeNull();
  });
});
