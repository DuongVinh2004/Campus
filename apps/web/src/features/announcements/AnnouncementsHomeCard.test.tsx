import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AnnouncementsHomeCard } from "./AnnouncementsHomeCard";
import { announcementsApi, type AnnouncementSummary } from "../../lib/announcements-api";

vi.mock("../../lib/announcements-api", () => ({ announcementsApi: { mine: vi.fn() } }));
vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));
const api = vi.mocked(announcementsApi);

const row = (n: number, over: Partial<AnnouncementSummary> = {}): AnnouncementSummary => ({
  id: `a${n}`, code: `TB-${n}`, title: `Thông báo số ${n}`, category: "ACADEMIC", priority: "NORMAL", issuer_unit: "Phòng Đào tạo", status: "PUBLISHED",
  revision: 1, expires_at: "2026-12-31T00:00:00Z", requires_ack: false, ack_deadline: null, published_at: null, row_version: 1, ...over,
});

describe("AnnouncementsHomeCard", () => {
  afterEach(() => { cleanup(); vi.mocked(api.mine).mockReset(); });

  it("shows at most three unread announcements in words with links, and how many remain", async () => {
    api.mine.mockResolvedValue({ items: [row(1, { priority: "URGENT", requires_ack: true }), row(2), row(3), row(4)], next_offset: null });
    render(<AnnouncementsHomeCard />);
    expect(await screen.findByText("Khẩn")).toBeTruthy();
    expect(api.mine).toHaveBeenCalledWith("unread");
    expect(screen.getByRole("link", { name: "Thông báo số 1" }).getAttribute("href")).toBe("/announcements?id=a1");
    expect(screen.queryByText("Thông báo số 4")).toBeNull();
    expect(screen.getByText("Còn 1 thông báo chưa đọc.")).toBeTruthy();
    expect(screen.queryByText(/URGENT|NORMAL/)).toBeNull();
  });

  it("says when everything is read and shows a failure without crashing", async () => {
    api.mine.mockResolvedValueOnce({ items: [], next_offset: null });
    render(<AnnouncementsHomeCard />);
    expect(await screen.findByText("Chưa có thông báo mới từ nhà trường.")).toBeTruthy();
    cleanup();
    api.mine.mockRejectedValueOnce(new Error("Máy chủ gặp lỗi. Vui lòng thử lại sau."));
    render(<AnnouncementsHomeCard />);
    expect((await screen.findByRole("alert")).textContent).toContain("Máy chủ gặp lỗi");
  });
});
