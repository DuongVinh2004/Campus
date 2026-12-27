import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AnswerQualityPanel } from "./AnswerQualityPanel";
import { StudentGapReports } from "./StudentGapReports";
import { GapLoopSummary, loopNumbers } from "./GapLoopSummary";
import { gapReason } from "./gap-reasons";

// Core feature 3: a question the assistant could not answer → a source is added → published → the gap is recorded as closed.
const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NOW = Date.parse("2026-12-15T12:00:00Z");
const cluster = (over = {}) => ({
  cluster_key: "b".repeat(40), reason: "no_source", version_ids: [], count: 9, count_7d: 3, previous_7d: 1, is_new_trend: false, last_at: "2026-12-14T03:00:00Z",
  sources: [], decision: null, ...over,
});
const report = (clusters: unknown[]) => ({ days: 30, minimum_votes: 3, ratings: 0, sources: [], gaps: { days: 30, minimum_count: 3, clusters } });

describe("refusal reasons", () => {
  it("never shows a raw code and only offers a source where a source fixes it", () => {
    for (const code of ["no_source", "no_evidence", "unverified", "out_of_scope", "unsafe", "unspecified", "brand_new_code"]) {
      expect(gapReason(code).label).not.toMatch(/_/);
    }
    expect(gapReason("no_evidence").label).toBe(gapReason("no_source").label);
    expect(gapReason("unsafe").addSource).toBe(false);
    expect(gapReason("out_of_scope").defaultAction).toBe("OUT_OF_SCOPE");
  });

  it("a safety block offers no 'Thêm nguồn' and explains why", async () => {
    fetchMock.mockResolvedValue(json(200, report([cluster({ reason: "unsafe" }), cluster({ cluster_key: "c".repeat(40), reason: "no_evidence" })])));
    render(<AnswerQualityPanel />);
    const unsafe = await screen.findByTestId(`gap-${"b".repeat(40)}`);
    expect(within(unsafe).queryByRole("link", { name: "Thêm nguồn" })).toBeNull();
    expect(unsafe.textContent).toContain("Không thêm nguồn cho nhóm này");
    const missing = screen.getByTestId(`gap-${"c".repeat(40)}`);
    expect(missing.textContent).toContain("Không tìm thấy nguồn phù hợp");
    expect(missing.textContent).not.toContain("no_evidence");
    expect(within(missing).getByRole("link", { name: "Thêm nguồn" })).toBeTruthy();
  });

  it("fills the serving release when a gap is resolved", async () => {
    fetchMock.mockResolvedValueOnce(json(200, report([cluster()])));
    fetchMock.mockResolvedValueOnce(json(200, { desired: { release_id: "01a1f52c-db80-7e15-8e5e-9e7eff3b2d23" } }));
    fetchMock.mockResolvedValueOnce(json(200, { cluster_key: "b".repeat(40), action: "RESOLVED" }));
    fetchMock.mockResolvedValue(json(200, report([cluster({ decision: { at: "2026-12-15T05:00:00Z", action: "RESOLVED", note: "Đã thêm QĐ", release_ref: "01a1f52c-db80-7e15-8e5e-9e7eff3b2d23", actor: "u" } })])));
    const decided = vi.fn();
    window.addEventListener("campus:gap-decided", decided);
    render(<AnswerQualityPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Ghi nhận xử lý" }));
    fireEvent.change(screen.getByLabelText("Quyết định"), { target: { value: "RESOLVED" } });
    fireEvent.change(screen.getByLabelText(/Ghi chú/), { target: { value: "Đã thêm QĐ" } });
    fireEvent.click(screen.getByRole("button", { name: "Dùng bản đang chạy" }));
    await waitFor(() => expect((screen.getByLabelText("Bản phát hành đã trả lời được") as HTMLInputElement).value).toBe("01a1f52c-db80-7e15-8e5e-9e7eff3b2d23"));
    expect(String(fetchMock.mock.calls[1][0])).toContain("/v1/knowledge/platform/state");
    fireEvent.click(screen.getByRole("button", { name: "Ghi nhận" }));
    expect(await screen.findByText("Đã đóng")).toBeTruthy();
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({ action: "RESOLVED", note: "Đã thêm QĐ", release_ref: "01a1f52c-db80-7e15-8e5e-9e7eff3b2d23" });
    expect(decided).toHaveBeenCalledTimes(1);
    window.removeEventListener("campus:gap-decided", decided);
  });
});

describe("student reports close the loop", () => {
  const reports = (groups: unknown[]) => ({ total: 3, samples: [
    { id: 3, at: "2026-12-14T03:00:00Z", expires_at: "2027-03-14T03:00:00Z", question: "Học phí kỳ 2 nộp đến hạn nào?" },
    { id: 2, at: "2026-12-13T03:00:00Z", expires_at: "2027-03-13T03:00:00Z", question: "Hạn nộp học phí kỳ 2 là khi nào" },
    { id: 1, at: "2026-11-20T03:00:00Z", expires_at: "2027-02-18T03:00:00Z", question: "Lịch thi cuối kỳ lớp SQL?" }], groups });

  it("acts on a whole group, then moves it to the handled list", async () => {
    fetchMock.mockResolvedValueOnce(json(200, reports([
      { question: "Học phí kỳ 2 nộp đến hạn nào?", count: 2, ids: [3, 2], last_at: "2026-12-14T03:00:00Z", decision: null, open: true },
      { question: "Lịch thi cuối kỳ lớp SQL?", count: 1, ids: [1], last_at: "2026-11-20T03:00:00Z", decision: null, open: true }])));
    fetchMock.mockResolvedValueOnce(json(200, { decided: 2, action: "OUT_OF_SCOPE" }));
    fetchMock.mockResolvedValueOnce(json(200, reports([
      { question: "Lịch thi cuối kỳ lớp SQL?", count: 1, ids: [1], last_at: "2026-11-20T03:00:00Z", decision: null, open: true },
      { question: "Học phí kỳ 2 nộp đến hạn nào?", count: 2, ids: [3, 2], last_at: "2026-12-14T03:00:00Z", open: false,
        decision: { at: "2026-12-15T05:00:00Z", action: "OUT_OF_SCOPE", note: "Thuộc phòng tài chính, đã chuyển", release_ref: "" } }])));
    render(<StudentGapReports />);
    const first = (await screen.findAllByTestId("student-report-group"))[0];
    expect(within(first).getByRole("link", { name: "Thêm nguồn" }).getAttribute("href")).toBe("/knowledge/documents");
    fireEvent.click(within(first).getByRole("button", { name: "Ghi nhận xử lý" }));
    fireEvent.change(within(first).getByLabelText("Quyết định"), { target: { value: "OUT_OF_SCOPE" } });
    fireEvent.change(within(first).getByLabelText(/Ghi chú/), { target: { value: "Thuộc phòng tài chính, đã chuyển" } });
    fireEvent.click(within(first).getByRole("button", { name: "Ghi nhận" }));
    const closed = await screen.findByTestId("student-reports-closed");
    expect(closed.textContent).toContain("Đã xử lý (1)");
    expect(closed.textContent).toContain("Ngoài phạm vi");
    expect(within(screen.getByTestId("student-reports-open")).queryByText("Học phí kỳ 2 nộp đến hạn nào?")).toBeNull();
    const post = fetchMock.mock.calls[1];
    expect(String(post[0])).toContain("/v1/knowledge/gap-reports/decision");
    expect(JSON.parse(post[1].body)).toEqual({ ids: [3, 2], action: "OUT_OF_SCOPE", note: "Thuộc phòng tài chính, đã chuyển", release_ref: "" });
  });

  it("does not send the release looked up for another decision", async () => {
    fetchMock.mockResolvedValueOnce(json(200, reports([{ question: "Q?", count: 1, ids: [1], last_at: "2026-11-20T03:00:00Z", decision: null, open: true }])));
    render(<StudentGapReports />);
    fireEvent.click(await screen.findByRole("button", { name: "Ghi nhận xử lý" }));
    fireEvent.change(screen.getByLabelText("Quyết định"), { target: { value: "RESOLVED" } });
    fireEvent.change(screen.getByLabelText(/Bản phát hành đã trả lời được/), { target: { value: "r-1" } });
    fireEvent.change(screen.getByLabelText("Quyết định"), { target: { value: "NEEDS_SOURCE" } });
    fireEvent.change(screen.getByLabelText(/Ghi chú/), { target: { value: "Xin nội quy" } });
    fetchMock.mockResolvedValueOnce(json(200, { decided: 1, action: "NEEDS_SOURCE" }));
    fetchMock.mockResolvedValue(json(200, reports([])));
    fireEvent.click(screen.getByRole("button", { name: "Ghi nhận" }));
    await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(1));
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ ids: [1], action: "NEEDS_SOURCE", note: "Xin nội quy", release_ref: "" });
  });

  it("says when every reported question is handled", async () => {
    fetchMock.mockResolvedValue(json(200, reports([{ question: "Q", count: 3, ids: [3, 2, 1], last_at: "2026-12-14T03:00:00Z", open: false,
      decision: { at: "2026-12-15T05:00:00Z", action: "RESOLVED", note: "n", release_ref: "r" } }])));
    render(<StudentGapReports />);
    expect(await screen.findByTestId("student-reports-all-closed")).toBeTruthy();
  });
});

describe("loop numbers", () => {
  it("counts open gaps, gaps closed this week, new reports and refusals", () => {
    const quality = report([
      cluster({ cluster_key: "1".repeat(40) }),
      cluster({ cluster_key: "2".repeat(40), reason: "unsafe", count_7d: 10 }),
      cluster({ cluster_key: "3".repeat(40), count_7d: 0, decision: { at: "2026-12-14T00:00:00Z", action: "RESOLVED", note: "n", release_ref: "r", actor: "u" } }),
      cluster({ cluster_key: "4".repeat(40), count_7d: 0, decision: { at: "2026-11-01T00:00:00Z", action: "RESOLVED", note: "n", release_ref: "r", actor: "u" } }),
      cluster({ cluster_key: "5".repeat(40), count_7d: 1, decision: { at: "2026-12-14T00:00:00Z", action: "NEEDS_SOURCE", note: "n", release_ref: "", actor: "u" } }),
    ]) as never;
    const students = { total: 2, samples: [{ id: 2, at: "2026-12-14T00:00:00Z", expires_at: "x", question: "a" }, { id: 1, at: "2026-11-01T00:00:00Z", expires_at: "x", question: "b" }],
      groups: [{ question: "a", count: 1, ids: [2], last_at: "2026-12-14T00:00:00Z", open: true, decision: null },
        { question: "b", count: 1, ids: [1], last_at: "2026-11-01T00:00:00Z", open: false, decision: { at: "2026-12-13T00:00:00Z", action: "RESOLVED" as const, note: "n", release_ref: "r" } }] };
    expect(loopNumbers(quality, students, NOW)).toEqual({ open: 3, closedWeek: 2, reportsWeek: 1, refusalsWeek: 14 });
  });

  it("recounts after a decision on the same page and stays hidden without access", async () => {
    fetchMock.mockImplementation(async (url: string) => String(url).includes("gap-reports")
      ? json(200, { total: 0, samples: [] }) : json(200, report([cluster()])));
    render(<GapLoopSummary />);
    expect((await screen.findByTestId("gap-loop-open")).textContent).toBe("1");
    fetchMock.mockImplementation(async (url: string) => String(url).includes("gap-reports")
      ? json(200, { total: 0, samples: [] })
      : json(200, report([cluster({ decision: { at: new Date().toISOString(), action: "RESOLVED", note: "n", release_ref: "r", actor: "u" } })])));
    window.dispatchEvent(new Event("campus:gap-decided"));
    await waitFor(() => expect(screen.getByTestId("gap-loop-open").textContent).toBe("0"));
    expect(screen.getByTestId("gap-loop-closed").textContent).toBe("1");
    cleanup();
    fetchMock.mockImplementation(async () => json(403, { type: "x", title: "t", status: 403, detail: "no", code: "FORBIDDEN" }));
    const { container } = render(<GapLoopSummary />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(container.textContent).toBe("");
  });
});
