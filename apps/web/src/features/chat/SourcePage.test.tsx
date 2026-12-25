import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { CitationSourceBinding } from "./CitationSource";
import { leavesOf, SourcePages } from "./SourcePage";

const id = (n: number) => `019a0000-0024-7000-8000-0000000000${n}`;
const cited = (n: number, locator: CitationSourceBinding["citation"]["locator"], more: Partial<CitationSourceBinding["citation"]> = {}) => ({
  index: n, title: `Quy chế ${n}`,
  sourceBinding: { conversationId: id(10), messageId: id(11), citation: { citation_id: id(20 + n), source_id: id(30 + n), document_version_id: id(40 + n),
    source_title: `Quy chế ${n}`, canonical_uri: "https://example.test", version_label: "v1", source_status: "CURRENT" as const, locator, ...more } },
});
const picture = () => new Response(new Blob(["x"], { type: "image/webp" }), { status: 200, headers: { "Content-Type": "image/webp" } });
const ask = vi.fn();
const made: string[] = [], dropped: string[] = [];

beforeEach(() => {
  ask.mockReset(); made.length = 0; dropped.length = 0;
  vi.stubGlobal("fetch", ask);
  URL.createObjectURL = () => { made.push(`blob:${made.length + 1}`); return made[made.length - 1]; };
  URL.revokeObjectURL = url => { dropped.push(url); };
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("the original page under an answer", () => {
  it("offers each page once, and none where the source has no pages or is sample data", () => {
    expect(leavesOf([cited(1, { page_start: 7, page_end: 8 }), cited(1, { page_start: 8 }), cited(2, { page_start: 3 })]).map(leaf => [leaf.index, leaf.page])).toEqual([[1, 7], [1, 8], [2, 3]]);
    const { container } = render(<SourcePages citations={[cited(1, { section_path: "Điều 5" }), cited(2, { page_start: 1 }, { source_status: "SYNTHETIC" }), { index: 3, title: "Khác" }]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("asks the server only when the reader wants to see it, and forgets the picture afterwards", async () => {
    ask.mockImplementation(async () => picture());
    render(<SourcePages citations={[cited(1, { page_start: 19 })]} />);
    expect(ask).not.toHaveBeenCalled();
    const open = screen.getByRole("button", { name: "Xem trang văn bản gốc" });
    expect(open).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(open);
    const shown = await screen.findByRole("img", { name: "Ảnh trang 19 của văn bản: Quy chế 1" });
    expect(shown).toHaveAttribute("src", "blob:1");
    expect(String(ask.mock.calls[0][0])).toContain(`/v1/conversations/${id(10)}/messages/${id(11)}/citations/${id(21)}/page?page=19`);
    fireEvent.click(screen.getByRole("button", { name: "Phóng to" }));
    expect(screen.getByRole("dialog", { name: "Trang 19 của tệp" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Đóng ảnh trang" }));
    fireEvent.click(screen.getByRole("button", { name: "Ẩn trang văn bản gốc" }));
    expect(screen.queryByRole("img")).toBeNull();
    expect(dropped).toEqual(["blob:1"]);
  });

  it("shows the page that was chosen among several", async () => {
    ask.mockImplementation(async () => picture());
    render(<SourcePages citations={[cited(1, { page_start: 7 }), cited(2, { page_start: 3 })]} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem trang văn bản gốc" }));
    await screen.findByRole("img");
    fireEvent.click(screen.getByRole("button", { name: "2 Trang 3" }));
    expect(await screen.findByRole("img", { name: "Ảnh trang 3 của văn bản: Quy chế 2" })).toBeInTheDocument();
  });

  it.each([[404, "Văn bản này chưa có ảnh trang."], [403, "Văn bản này chưa có ảnh trang."], [401, /đăng nhập/i]])("says so in words when the answer is %s", async (status, words) => {
    ask.mockImplementation(async () => new Response("{}", { status }));
    render(<SourcePages citations={[cited(1, { page_start: 7 })]} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem trang văn bản gốc" }));
    await waitFor(() => expect(screen.getAllByText(words).length).toBeGreaterThan(0));
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("can be asked again after a failure", async () => {
    ask.mockImplementationOnce(async () => new Response("{}", { status: 503 })).mockImplementation(async () => picture());
    render(<SourcePages citations={[cited(1, { page_start: 7 })]} />);
    fireEvent.click(screen.getByRole("button", { name: "Xem trang văn bản gốc" }));
    fireEvent.click(await screen.findByRole("button", { name: "Thử lại" }));
    expect(await screen.findByRole("img")).toBeInTheDocument();
  });
});
