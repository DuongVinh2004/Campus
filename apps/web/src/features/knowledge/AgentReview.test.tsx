import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AgentReview } from "./AgentReview";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function open(versionId: string) {
  const details = screen.getByTestId(`agent-review-${versionId}`) as HTMLDetailsElement;
  details.open = true;
  fireEvent(details, new Event("toggle"));
}

describe("AgentReview", () => {
  it("loads once on open and shows quoted values, conflicts and the retrieval check", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
      title: "QĐ 94", metadata: { number: { value: "94/QĐ-ĐHXDHN", quote: "Số: 94/QĐ-ĐHXDHN" },
        cohorts: [{ value: "từ khóa 70", quote: "chính quy từ khóa 70" }] },
      metadata_counts: { proposed: 2, kept: 2 }, conflicts: [{ kind: "replaces", title: "Quyết định 1520" }],
      cases: [{ question: "Áp dụng cho khóa nào?", required_facts: ["Từ khóa 70."] }], case_counts: { proposed: 1, kept: 1 },
      retrieval: { checked: 1, found: 1, missed: [] },
    }), { status: 200, headers: { "content-type": "application/json" } }));
    render(<AgentReview versionId="v1" />);
    open("v1");
    await waitFor(() => expect(screen.getAllByText(/từ khóa 70/).length).toBeGreaterThan(0));
    expect(screen.getByText(/Có thể thay thế "Quyết định 1520"/)).toBeTruthy();
    expect(screen.getByText(/Tìm đúng đoạn nguồn cho 1 trong 1 câu/)).toBeTruthy();
    open("v1");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("explains a missing report", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Chưa có báo cáo của trợ lý cho tài liệu này." }),
      { status: 404, headers: { "content-type": "application/json" } }));
    render(<AgentReview versionId="v2" />);
    open("v2");
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Chưa có báo cáo"));
  });
});
