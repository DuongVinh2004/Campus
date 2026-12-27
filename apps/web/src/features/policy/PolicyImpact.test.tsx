import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("../../lib/api/client", () => ({ ApiClient: class { get = http.get; post = http.post; } }));
const flags = vi.hoisted(() => ({ draft: false }));
vi.mock("../../lib/features", async original => ({ ...(await original<object>()), FeatureGate: ({ children }: { children: React.ReactNode }) => <>{children}</>, useFeature: () => flags.draft }));
vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));
import { PolicyImpact } from "./PolicyImpact";

beforeEach(() => { http.get.mockReset(); http.post.mockReset(); flags.draft = false; });
afterEach(cleanup);

describe("PolicyImpact", () => {
  it("shows what changed by severity, the number change and the rules to review, and conflicting facts", async () => {
    http.get.mockImplementation((path: string) => path === "/v1/policy-conflicts"
      ? Promise.resolve({ count: 1, items: [{ code: "FACT_VALUE_CONFLICT", kind: "fee", subject: "Học phí CLC", a: { value: "533.000", quote: "A" }, b: { value: "580.500", quote: "B" } }] })
      : Promise.resolve({ old_release: "r1", new_release: "r2", status: "ANALYZED", summary: { by_severity: { HIGH: 1 } },
          items: [{ status: "MODIFIED", labels: ["NUMERIC"], severity: "HIGH", renumbered: false, family: "quy_che", path: "Điều 9 > Khoản 3", similarity: 0.9, numeric: [{ old: "20%", new: "25%" }] }],
          dependencies: { rules: [{ rule_id: "attendance-requirement" }], eval_cases: [] } }));
    render(<PolicyImpact />);
    expect((await screen.findByText("Mức cao")).parentElement?.textContent).toContain("1");
    expect(screen.getByRole("row", { name: /Điều 9, Khoản 3/ }).textContent).toContain("20% thành 25%");
    expect(screen.getByText(/1 luật trích đoạn đã đổi, cần rà lại/)).toBeTruthy();
    expect((await screen.findByText("Học phí CLC")).parentElement?.textContent).toContain("Một nguồn ghi 533.000, nguồn khác ghi 580.500.");
  });

  it("explains the first snapshot and an empty conflict list", async () => {
    http.get.mockImplementation((path: string) => path === "/v1/policy-conflicts" ? Promise.resolve({ count: 0, items: [] })
      : Promise.resolve({ old_release: null, new_release: "r1", status: "BASELINE_ONLY", summary: {}, items: [], dependencies: {} }));
    render(<PolicyImpact />);
    expect(await screen.findByText(/Chưa có bản trước để so/)).toBeTruthy();
    expect(await screen.findByText(/Không thấy hai nguồn nào ghi khác nhau/)).toBeTruthy();
  });

  it("does not claim that the sources agree when there was nothing to compare, and says which documents differ", async () => {
    const report = { old_release: null, new_release: "r1", status: "BASELINE_ONLY", summary: {}, items: [], dependencies: {} };
    http.get.mockImplementation((path: string) => Promise.resolve(path === "/v1/policy-conflicts" ? { count: 0, facts: 0, items: [] } : report));
    render(<PolicyImpact />);
    expect(await screen.findByText("Chưa có dữ kiện để đối chiếu")).toBeTruthy();
    expect(screen.queryByText("Các nguồn thống nhất với nhau")).toBeNull();
    cleanup();
    http.get.mockImplementation((path: string) => Promise.resolve(path === "/v1/policy-conflicts" ? { count: 240, facts: 900, items: [{ code: "FACT_VALUE_CONFLICT", kind: "fee", subject: "Lệ phí thi",
      a: { value: "10.000", quote: "A", doc_title: "Quy chế 2025", path: "Điều 3 > Khoản 1" }, b: { value: "20.000", quote: "B", doc_title: "Thông báo 12", path: null } }] } : report));
    render(<PolicyImpact />);
    expect(await screen.findByText("Quy chế 2025, Điều 3, Khoản 1")).toBeTruthy();
    expect(screen.getByText("Thông báo 12")).toBeTruthy();
    expect(screen.getByText(/Có 240 chỗ khác nhau; danh sách hiện 1 chỗ đầu/)).toBeTruthy();
  });

  it("drafts an announcement from the chosen changes only when that feature is on", async () => {
    const report = { old_release: "r1", new_release: "r2", status: "ANALYZED", summary: { by_severity: { HIGH: 1 } },
      items: [{ status: "MODIFIED", labels: ["NUMERIC"], severity: "HIGH", renumbered: false, family: "quy_che", path: "Điều 9 > Khoản 3", similarity: 0.9,
        numeric: [{ old: "20%", new: "25%" }], old_unit_id: "u-old", new_unit_id: "u-new" },
      { status: "MODIFIED", labels: [], severity: "HIGH", renumbered: false, family: "quy_che", path: "Điều 10", similarity: 0.9, numeric: [], old_unit_id: "u-old2", new_unit_id: "u-new2" }], dependencies: {} };
    http.get.mockImplementation((path: string) => Promise.resolve(path === "/v1/policy-conflicts" ? { count: 0, items: [] } : report));
    render(<PolicyImpact />);
    expect((await screen.findAllByText("Mức cao")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("checkbox")).toBeNull();
    cleanup();
    flags.draft = true;
    http.post.mockResolvedValue({ announcement_id: "ann-1", changes: 1, warnings: ["AUDIENCE_UNRESOLVED"] });
    render(<PolicyImpact />);
    // Nothing chosen yet: the page says what to do instead of showing a button that cannot be pressed.
    expect(await screen.findByText(/Đánh dấu tối đa 10 thay đổi/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Soạn nháp/ })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Chọn thay đổi Điều 9 > Khoản 3" }));
    fireEvent.click(screen.getByRole("button", { name: /Soạn nháp từ 1/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Chọn thay đổi Điều 10" })); // while the draft is being made: for the next one
    await waitFor(() => expect(http.post).toHaveBeenCalledWith("/v1/policy-impact/announcement-draft", { release: "r2", unit_ids: ["u-new"] }));
    expect(await screen.findByText(/Đã tạo bản nháp thông báo, chưa gửi cho ai/)).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Chọn thay đổi Điều 9 > Khoản 3" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Chọn thay đổi Điều 10" })).toBeChecked();
    expect(screen.getByRole("link", { name: "Mở trang quản lý thông báo" }).getAttribute("href")).toBe("/announcements/manage");
  });
});
