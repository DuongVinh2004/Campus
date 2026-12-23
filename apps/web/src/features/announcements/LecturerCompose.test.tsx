import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ sections: vi.fn(), audienceCount: vi.fn(), createDraft: vi.fn(), updateDraft: vi.fn(), publishPreview: vi.fn(), publishConfirm: vi.fn() }));
vi.mock("../../lib/announcements-api", () => ({ announcementsApi: api }));
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { AuthoredItem } from "../../lib/announcements-api";
import { LecturerCompose } from "./LecturerCompose";

const SECTIONS = [{ id: "s1", label: "Cấu trúc dữ liệu (CT101.01)", term: "Học kỳ 1", students: 38 }, { id: "s2", label: "Cơ sở dữ liệu (CT202.02)", term: "Học kỳ 1", students: 41 }];
const show = (draft?: AuthoredItem) => render(<ConfirmProvider><LecturerCompose draft={draft} /></ConfirmProvider>);

beforeEach(() => {
  Object.values(api).forEach(f => f.mockReset());
  api.sections.mockResolvedValue({ items: SECTIONS });
  api.audienceCount.mockResolvedValue({ total: 38, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
});
afterEach(cleanup);

describe("LecturerCompose", () => {
  it("offers only the taught sections, and writes to the chosen one", async () => {
    api.createDraft.mockResolvedValue({ id: "a1", row_version: 1, code: "TB-2026-000001" });
    show();
    const first = await screen.findByRole("checkbox", { name: /Cấu trúc dữ liệu/ });
    expect(screen.queryByRole("checkbox", { name: "Toàn trường" })).toBeNull();
    expect(screen.queryByLabelText(/Chỉ các khoa/)).toBeNull();
    expect(screen.getByText("Chưa chọn người nhận.")).toBeTruthy();
    expect(api.audienceCount).not.toHaveBeenCalled();
    fireEvent.click(first);
    expect(await screen.findByText("Sẽ gửi cho 38 người.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "Đổi phòng học tuần 5" } });
    fireEvent.change(screen.getByLabelText("Nội dung"), { target: { value: "Lớp học tại H3-204." } });
    fireEvent.click(screen.getByRole("button", { name: "1 tuần nữa" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" }));
    await waitFor(() => expect(api.createDraft).toHaveBeenCalled());
    expect(api.createDraft.mock.calls[0][0].audience).toEqual({ groups: [{ offering_ids: ["s1"] }] });
  });

  it("takes a draft up with its sections, leaving out one that is over", async () => {
    show({ id: "a1", code: "TB-2026-000001", title: "Đổi phòng", body: "Học tại H3", category: "ACADEMIC", priority: "NORMAL", issuer_unit: "Giảng viên A", status: "DRAFT", revision: 1,
      expires_at: "2027-01-10T10:00:00Z", requires_ack: false, ack_deadline: null, published_at: null, row_version: 2, links: [], publish_at: null, review_note: "",
      audience: { groups: [{ offering_ids: ["s2", "gone"] }] } });
    expect((await screen.findByRole("checkbox", { name: /Cơ sở dữ liệu/ }) as HTMLInputElement).checked).toBe(true);
    await waitFor(() => expect(api.audienceCount).toHaveBeenCalledWith({ groups: [{ offering_ids: ["s2"] }] }));
  });

  it("says so when there is no section to write to, and offers a retry when the list fails", async () => {
    api.sections.mockResolvedValueOnce({ items: [] });
    show();
    expect(await screen.findByRole("heading", { name: "Bạn chưa có lớp học phần nào đang mở" })).toBeTruthy();
    cleanup();
    api.sections.mockRejectedValueOnce(new Error("offline"));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Thử lại" }));
    expect(await screen.findByRole("checkbox", { name: /Cấu trúc dữ liệu/ })).toBeTruthy();
  });
});
