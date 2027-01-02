import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AnnouncementInbox } from "./AnnouncementInbox";
import { AnnouncementCompose } from "./AnnouncementCompose";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ApiClientError } from "@/lib/api/client";
import { announcementsApi, type AnnouncementDetail, type AnnouncementSummary, type AuthoredItem } from "../../lib/announcements-api";

vi.mock("../../lib/announcements-api", () => ({
  announcementsApi: { mine: vi.fn(), publicList: vi.fn(), get: vi.fn(), ack: vi.fn(), authored: vi.fn(), createDraft: vi.fn(), updateDraft: vi.fn(), audienceCount: vi.fn(), publishPreview: vi.fn(), publishConfirm: vi.fn() },
}));
const api = vi.mocked(announcementsApi);

const summary = (over: Partial<AnnouncementSummary> = {}): AnnouncementSummary => ({
  id: "a1", code: "TB-2026-000001", title: "Lịch thi cuối kỳ", category: "EXAM", priority: "NORMAL", issuer_unit: "Phòng Đào tạo", status: "PUBLISHED", revision: 1,
  expires_at: "2026-12-30T00:00:00Z", requires_ack: false, ack_deadline: null, published_at: "2026-11-26T00:00:00Z", row_version: 1, read: false, ...over,
});
const detail = (over: Partial<AnnouncementDetail> = {}): AnnouncementDetail => ({
  ...summary(), body: "Nội dung thông báo", links: [{ label: "Quy chế", url: "https://huce.edu.vn/quy-che" }], source_ref: {}, viewer: "recipient", needs_ack: false, ...over,
});

describe("announcements", () => {
  beforeEach(() => { Object.values(api).forEach(m => m.mockReset()); });
  afterEach(() => cleanup());

  it("lists notices with an urgent word label, filters, and shows the empty state", async () => {
    api.mine.mockResolvedValueOnce({ items: [summary({ priority: "URGENT", title: "Đóng cổng ký túc xá" }), summary({ id: "a2", title: "Hội thảo" })], next_offset: null });
    render(<AnnouncementInbox />);
    expect(await screen.findByText(/Đóng cổng ký túc xá/)).toBeTruthy();
    expect(screen.getByText("Khẩn")).toBeTruthy();
    api.mine.mockResolvedValueOnce({ items: [], next_offset: null });
    fireEvent.click(screen.getByRole("button", { name: "Chưa đọc" }));
    expect(await screen.findByText("Bạn đã đọc hết thông báo")).toBeTruthy();
    expect(api.mine).toHaveBeenLastCalledWith("unread");
  });

  it("opens a notice, shows link domains and requires the acknowledge click", async () => {
    api.mine.mockResolvedValue({ items: [summary({ requires_ack: true })], next_offset: null });
    api.get.mockResolvedValue(detail({ requires_ack: true, needs_ack: true, ack_deadline: "2026-12-01T00:00:00Z" }));
    api.ack.mockResolvedValue({ acked: true });
    render(<AnnouncementInbox />);
    fireEvent.click(await screen.findByRole("button", { name: "Lịch thi cuối kỳ" }));
    expect(await screen.findByText(/huce.edu.vn\)/)).toBeTruthy();
    fireEvent.click(screen.getByText("Tôi đã đọc và hiểu"));
    await waitFor(() => expect(api.ack).toHaveBeenCalledWith("a1"));
    expect(await screen.findByText(/Bạn đã xác nhận/)).toBeTruthy();
  });

  it("shows a 404-style error for a notice that is not the reader's", async () => {
    api.mine.mockResolvedValue({ items: [], next_offset: null });
    api.get.mockRejectedValue(new Error("Không tìm thấy thông báo."));
    render(<AnnouncementInbox initialId="zzz" />);
    expect(await screen.findByText("Không tìm thấy thông báo.")).toBeTruthy();
  });

  it("composer shows the live recipient count, previews, then sends only after confirm", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.audienceCount.mockResolvedValue({ total: 5, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
    api.createDraft.mockResolvedValue({ id: "d1", row_version: 1 });
    api.publishPreview.mockResolvedValue({ preview_id: "p1", confirmation_token: "t1", warnings: [], summary: { total: 5, needs_approval: false, knowledge_sync: false, publish_at: null } });
    // The answer to the first sending is lost: the server is asked once more under the same key, and says it went out.
    api.publishConfirm.mockRejectedValueOnce(new ApiClientError({ type: "about:blank", title: "", status: 0, detail: "", code: "NETWORK_ERROR" })).mockResolvedValue({ id: "d1", status: "PUBLISHED" });
    render(<ConfirmProvider><AnnouncementCompose /></ConfirmProvider>);
    fireEvent.change(screen.getByLabelText(/^Tiêu đề/), { target: { value: "Thông báo mới của khoa" } });
    fireEvent.change(screen.getByLabelText(/^Nội dung/), { target: { value: "Nội dung đầy đủ" } });
    fireEvent.change(screen.getByLabelText("Hết hạn vào ngày"), { target: { value: "2026-12-30" } });
    fireEvent.change(screen.getByLabelText(/Chỉ các lớp/), { target: { value: "66IT1" } });
    expect(await screen.findByText(/Sẽ gửi cho 5 người/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Gửi thông báo" }));
    await screen.findByText(/Gửi cho 5 người/);
    expect(api.publishConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
    expect(await screen.findByText("Đã gửi thông báo.")).toBeTruthy();
    const [first, again] = api.publishConfirm.mock.calls;
    expect(first).toEqual(["p1", "t1", expect.any(String)]);
    expect(again).toEqual(first);
  });

  it("saves over a draft whose last saving was never answered, and makes a new one when it was deleted meanwhile", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.audienceCount.mockResolvedValue({ total: 5, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
    const lost = new ApiClientError({ type: "about:blank", title: "", status: 0, detail: "Mất kết nối.", code: "NETWORK_ERROR" });
    const draft = { ...detail(), id: "d7", code: "TB-2026-000007", row_version: 4, publish_at: null, expires_at: "2026-12-30T10:00:00Z", review_note: "", audience: { groups: [{ roles: ["STUDENT"] }] } } as AuthoredItem;
    render(<ConfirmProvider><AnnouncementCompose draft={draft} /></ConfirmProvider>);
    const save = async (body: string) => { fireEvent.change(screen.getByLabelText(/^Nội dung/), { target: { value: body } }); fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" })); };
    api.updateDraft.mockRejectedValueOnce(lost).mockResolvedValueOnce({ id: "d7", row_version: 5 }).mockResolvedValueOnce({ id: "d7", row_version: 6 });
    await save("Lần một");
    expect(await screen.findByText("Mất kết nối.")).toBeTruthy();
    await save("Lần một, thêm chữ");
    expect(await screen.findByText(/Đã lưu bản nháp/)).toBeTruthy();
    expect(api.updateDraft.mock.calls.map(([id, input, version]) => [id, input.body, version])).toEqual([["d7", "Lần một", 4], ["d7", "Lần một", 4], ["d7", "Lần một, thêm chữ", 5]]);
    api.updateDraft.mockRejectedValueOnce(new ApiClientError({ type: "about:blank", title: "", status: 404, detail: "Không tìm thấy thông báo.", code: "ANNOUNCEMENT_NOT_FOUND" }));
    api.createDraft.mockResolvedValue({ id: "d8", row_version: 1 });
    await save("Viết tiếp sau khi xóa");
    await waitFor(() => expect(api.createDraft).toHaveBeenCalledWith(expect.objectContaining({ body: "Viết tiếp sau khi xóa" })));
  });

  it("says a server warning in words before sending, and never shows a code it does not know", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.audienceCount.mockResolvedValue({ total: 900, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
    api.createDraft.mockResolvedValue({ id: "d1", row_version: 1 });
    api.publishPreview.mockResolvedValue({ preview_id: "p1", confirmation_token: "t1", warnings: ["LARGE_AUDIENCE", "SOMETHING_NEW"],
      summary: { total: 900, needs_approval: false, knowledge_sync: false, publish_at: null } });
    render(<ConfirmProvider><AnnouncementCompose /></ConfirmProvider>);
    fireEvent.change(screen.getByLabelText(/^Tiêu đề/), { target: { value: "Thông báo mới của khoa" } });
    fireEvent.change(screen.getByLabelText(/^Nội dung/), { target: { value: "Nội dung đầy đủ" } });
    fireEvent.change(screen.getByLabelText("Hết hạn vào ngày"), { target: { value: "2026-12-30" } });
    fireEvent.change(screen.getByLabelText(/Chỉ các lớp/), { target: { value: "66IT1" } });
    await screen.findByText(/Sẽ gửi cho 900 người/);
    fireEvent.click(screen.getByRole("button", { name: "Gửi thông báo" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Thông báo gửi đến hơn 500 người. Hãy kiểm tra kỹ người nhận.");
    expect(dialog.textContent).not.toMatch(/LARGE_AUDIENCE|SOMETHING_NEW/);
  });

  it("saves one draft and updates it, and sends it at the chosen time with the asked confirmation", async () => {
    api.audienceCount.mockResolvedValue({ total: 5, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
    const draft: AuthoredItem = { ...summary({ status: "DRAFT", published_at: null, row_version: 4 }), body: "Nội dung cũ", links: [], audience: { groups: [{ class_codes: ["66IT1"] }] },
      publish_at: null, expires_at: "2099-12-30T10:00:00Z", review_note: "Thiếu phòng thi." };
    api.updateDraft.mockResolvedValueOnce({ id: "a1", row_version: 5 }).mockResolvedValueOnce({ id: "a1", row_version: 6 });
    api.publishPreview.mockResolvedValue({ preview_id: "p1", confirmation_token: "t1", summary: { total: 5, needs_approval: false, knowledge_sync: false, publish_at: null }, warnings: [] });
    render(<ConfirmProvider><AnnouncementCompose draft={draft} /></ConfirmProvider>);
    expect(screen.getByText("Người duyệt ghi: Thiếu phòng thi.")).toBeTruthy();
    expect((screen.getByLabelText(/^Nội dung/) as HTMLTextAreaElement).value).toBe("Nội dung cũ");
    fireEvent.change(screen.getByLabelText(/^Nội dung/), { target: { value: "Nội dung mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" }));
    expect(await screen.findByText("Đã lưu bản nháp.")).toBeTruthy();
    expect(api.updateDraft).toHaveBeenCalledWith("a1", expect.objectContaining({ body: "Nội dung mới", audience: { groups: [{ roles: [], faculty_codes: [], class_codes: ["66IT1"] }] }, publish_at: null }), 4);
    fireEvent.change(screen.getByLabelText("Gửi vào ngày"), { target: { value: "2099-12-20" } });
    fireEvent.click(screen.getByLabelText(/bấm xác nhận đã đọc/));
    fireEvent.click(screen.getByRole("button", { name: "Hẹn giờ gửi" }));
    expect((await screen.findByRole("dialog", { name: "Hẹn giờ gửi thông báo?" })).textContent).toContain("Gửi lúc");
    expect(api.updateDraft).toHaveBeenLastCalledWith("a1", expect.objectContaining({ publish_at: "2099-12-20T01:00:00.000Z", requires_ack: true, ack_deadline: "2099-12-30T10:00:00.000Z" }), 5);
    expect(api.createDraft).not.toHaveBeenCalled();
  });

  it("reads beside the list on a wide screen: nothing is opened, so nothing counts as read, before a click", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: true, media: query, addEventListener() {}, removeEventListener() {} }));
    api.mine.mockResolvedValue({ items: [summary(), summary({ id: "a2", title: "Hội thảo" })], next_offset: null });
    api.get.mockResolvedValue(detail());
    render(<AnnouncementInbox />);
    const row = await screen.findByRole("button", { name: "Lịch thi cuối kỳ" });
    expect(screen.getByText("Chọn một thông báo để đọc ở đây.")).toBeTruthy();
    expect(api.get).not.toHaveBeenCalled();
    fireEvent.click(row);
    expect(await screen.findByText("Nội dung thông báo")).toBeTruthy();
    expect(row.getAttribute("aria-current")).toBe("true");
    expect(row.hasAttribute("data-unread")).toBe(false);
    expect(screen.getByRole("button", { name: "Hội thảo" }).hasAttribute("data-unread")).toBe(true);
    window.history.replaceState(null, "", "/");
    vi.unstubAllGlobals();
  });
});
