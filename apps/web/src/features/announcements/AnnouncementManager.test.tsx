import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ pendingAcks: vi.fn(), authored: vi.fn(), approvals: vi.fn(), stats: vi.fn(), approve: vi.fn(), reject: vi.fn(), withdrawPreview: vi.fn(), withdrawConfirm: vi.fn(), revisionPreview: vi.fn(), revisionConfirm: vi.fn(), deleteDraft: vi.fn(), unschedule: vi.fn() }));
vi.mock("../../lib/announcements-api", () => ({ announcementsApi: api }));
const flags = vi.hoisted(() => ({ secondApproval: true }));
vi.mock("../../lib/features", () => ({ useFeature: () => flags.secondApproval }));
import { AnnouncementManager as Manager } from "./AnnouncementManager";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ApiClientError } from "@/lib/api/client";
const refused = (status: number) => new ApiClientError({ type: "", title: "", status, detail: "", code: "X" });
const AnnouncementManager = (props: React.ComponentProps<typeof Manager>) => <ConfirmProvider><Manager {...props} /></ConfirmProvider>;

const item = (over = {}) => ({ id: "a1", code: "TB-2026-000001", title: "Lịch thi cuối kỳ", category: "EXAM", priority: "NORMAL", issuer_unit: "Phòng Đào tạo",
  status: "PUBLISHED", revision: 1, expires_at: "2026-12-31T00:00:00Z", requires_ack: false, ack_deadline: null, published_at: "2026-11-26T00:00:00Z", row_version: 3,
  body: "Thi tại nhà A1.", links: [], audience: { groups: [{ roles: ["STUDENT"] }] }, publish_at: null, review_note: "", ...over });

const waiting = (over = {}) => ({ ...item({ status: "PENDING_APPROVAL" }), body: "Thi tại nhà A1.", links: [{ label: "Lịch chi tiết", url: "https://huce.edu.vn/lich" }],
  audience: { groups: [{ class_codes: ["66IT1"] }] }, audience_total: 5, kind: "PUBLISH", ...over });

beforeEach(() => {
  Object.values(api).forEach(f => f.mockReset());
  flags.secondApproval = true;
  api.approvals.mockRejectedValue(refused(403));
  api.stats.mockResolvedValue({ delivered: 120, read: 90, acked: 0, read_rate: 0.75,
    by_faculty: [{ key: "CNTT", delivered: 100, read: 80, acked: 0 }, { key: "khác", delivered: 20, read: 10, acked: 0 }], by_cohort: [], timeline: [] });
});
afterEach(cleanup);

describe("AnnouncementManager", () => {
  it("says that the approval queue could not be read instead of showing that nothing waits", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.approvals.mockRejectedValueOnce(refused(503)).mockResolvedValue({ items: [waiting()] });
    render(<AnnouncementManager />);
    expect((await screen.findByRole("alert")).textContent).toContain("Chưa tải được danh sách thông báo chờ duyệt");
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText("Chờ duyệt (1)")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the reach of a sent announcement with small groups merged", async () => {
    api.authored.mockResolvedValue({ items: [item()] });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: /Số liệu/ }));
    expect(await screen.findByText("Đã gửi 120 · đã đọc 90 (75%) · đã xác nhận 0")).toBeTruthy();
    expect(screen.getByText("Nhóm nhỏ (gộp)")).toBeTruthy();
    expect(screen.queryByText("Chờ duyệt", { exact: false })).toBeNull();          // the author cannot approve: no queue
  });

  it("names who has not confirmed reading only when asked, and says how many the list leaves out", async () => {
    api.authored.mockResolvedValue({ items: [item({ requires_ack: true, ack_deadline: "2026-12-01T10:00:00Z" })] });
    api.pendingAcks.mockResolvedValue({ total: 640, items: [{ subject_id: "s1", display_name: "Trần Thị An", class_code: "66IT1" }, { subject_id: "s2", display_name: "", class_code: null }] });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: /Số liệu/ }));
    const ask = await screen.findByRole("button", { name: "Xem ai chưa xác nhận" });
    expect(api.pendingAcks).not.toHaveBeenCalled();   // each reading is logged on the server
    fireEvent.click(ask);
    expect(await screen.findByText("640 người chưa xác nhận, dưới đây là 2 người.")).toBeTruthy();
    expect(screen.getByRole("row", { name: "Trần Thị An 66IT1" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Tài khoản không còn trong danh bạ Không thuộc lớp" })).toBeTruthy();
    cleanup();
    api.authored.mockResolvedValue({ items: [item()] });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: /Số liệu/ }));
    expect(await screen.findByText(/Đã gửi 120/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem ai chưa xác nhận" })).toBeNull();
  });

  it("withdraws only after the reach is shown and confirmed", async () => {
    api.authored.mockResolvedValue({ items: [item()] });
    api.withdrawPreview.mockResolvedValue({ preview_id: "p", confirmation_token: "t", expires_at: "x", summary: { delivered: 120, knowledge_revoked: true } });
    api.withdrawConfirm.mockResolvedValue({ id: "a1", status: "WITHDRAWN" });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: /Số liệu/ }));
    fireEvent.change(await screen.findByLabelText("Lý do thu hồi"), { target: { value: "Sai ngày thi" } });
    fireEvent.click(screen.getByRole("button", { name: "Thu hồi thông báo" }));
    const dialog = await screen.findByRole("dialog", { name: "Thu hồi thông báo này?" });
    expect(dialog.textContent).toContain("120 người đã nhận");
    expect(dialog.textContent).toContain("nguồn của trợ lý cũng được gỡ");
    expect(api.withdrawConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Thu hồi" }));
    await waitFor(() => expect(api.withdrawConfirm).toHaveBeenCalledWith("p", "t", expect.any(String)));
  });

  it("lets an approver approve, and reject only with a note", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.approvals.mockResolvedValue({ items: [waiting({ id: "a2", priority: "URGENT", row_version: 5 })] });
    api.approve.mockResolvedValue({});
    render(<AnnouncementManager />);
    expect(await screen.findByText("Chờ duyệt (1)")).toBeTruthy();
    const reject = () => (screen.getByRole("button", { name: "Từ chối" }) as HTMLButtonElement).disabled;
    expect(reject()).toBe(true);
    const note = screen.getByLabelText("Ghi chú của người duyệt");
    expect(note).toHaveAccessibleDescription(/Nếu từ chối, hãy ghi lý do \(ít nhất 8 ký tự\)/);
    fireEvent.change(note, { target: { value: "1234567" } });
    expect(reject()).toBe(true);
    fireEvent.change(note, { target: { value: "12345678" } });
    expect(reject()).toBe(false);
    fireEvent.change(note, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Duyệt" }));
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Duyệt thông báo?" })).getByRole("button", { name: "Duyệt" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("a2", "", 5));
  });

  it("revises a sent announcement only with a change note and after the confirm step", async () => {
    api.authored.mockResolvedValue({ items: [item()] });
    api.revisionPreview.mockResolvedValue({ preview_id: "p", confirmation_token: "t", expires_at: "x", summary: { material: true, revision: 2 } });
    api.revisionConfirm.mockResolvedValue({ id: "a1", revision: 2 });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: /Số liệu/ }));
    const previewButton = await screen.findByRole("button", { name: "Lưu bản sửa" });
    expect((previewButton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Thay đổi điều gì?"), { target: { value: "Đổi phòng thi" } });
    expect(previewButton).toHaveAccessibleDescription("Bạn chưa đổi tiêu đề hay nội dung.");
    const body = screen.getByLabelText("Nội dung") as HTMLTextAreaElement;
    expect(body.value).toBe("Thi tại nhà A1.");          // the text people are reading now, not an empty box
    fireEvent.change(body, { target: { value: "Thi tại nhà A2." } });
    fireEvent.click(screen.getByLabelText(/Thay đổi quan trọng/));
    fireEvent.click(previewButton);
    expect((await screen.findByRole("dialog", { name: "Lưu bản sửa này?" })).textContent).toContain("người đã nhận sẽ được báo lại");
    expect(api.revisionPreview).toHaveBeenCalledWith("a1", { change_note: "Đổi phòng thi", material: true, body: "Thi tại nhà A2." });
    fireEvent.click(within(screen.getByRole("dialog", { name: "Lưu bản sửa này?" })).getByRole("button", { name: "Lưu bản sửa" }));
    await waitFor(() => expect(api.revisionConfirm).toHaveBeenCalledWith("p", "t", expect.any(String)));
  });

  it("says an edit waits for a second person, and marks it in both lists", async () => {
    api.authored.mockResolvedValue({ items: [item({ revision_pending: true, pending_revision: { title: "Lịch thi cuối kỳ (đề nghị)", body: "Thi tại nhà A2.", links: [],
      expires_at: "2026-12-31T00:00:00Z", ack_deadline: null, change_note: "Đổi phòng thi" } })] });
    api.approvals.mockResolvedValue({ items: [waiting({ status: "PUBLISHED", kind: "REVISION", proposed: { title: "Lịch thi cuối kỳ", body: "Thi tại nhà A2.", links: [],
      expires_at: "2026-12-31T00:00:00Z", ack_deadline: null, change_note: "Đổi phòng thi", material: true, injection_flagged: false } })] });
    api.revisionPreview.mockResolvedValue({ preview_id: "p", confirmation_token: "t", expires_at: "x", summary: { material: true, revision: 2, needs_approval: true } });
    render(<AnnouncementManager />);
    expect(await screen.findByText("Bản sửa chờ duyệt")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Duyệt" }));
    const approval = await screen.findByRole("dialog", { name: "Duyệt bản sửa?" });
    fireEvent.click(within(approval).getByRole("button", { name: "Quay lại" }));
    fireEvent.click(screen.getByRole("button", { name: /Số liệu/ }));
    expect(await screen.findByRole("region", { name: "Bản sửa chờ duyệt" })).toHaveTextContent("Lịch thi cuối kỳ (đề nghị)");
    fireEvent.change(await screen.findByLabelText("Thay đổi điều gì?"), { target: { value: "Đổi phòng thi" } });
    fireEvent.change(screen.getByLabelText("Tiêu đề"), { target: { value: "Lịch thi cuối kỳ (sửa)" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu bản sửa" }));
    expect((await screen.findByRole("dialog", { name: "Lưu bản sửa này?" })).textContent).toContain("cần người thứ hai duyệt");
  });

  it("shows the approver the text, links and audience, old and new for an edit", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.approvals.mockResolvedValue({ items: [waiting(), waiting({ id: "a3", status: "PUBLISHED", kind: "REVISION", proposed: { title: "Lịch thi cuối kỳ", body: "Thi tại nhà A2.", links: [],
      expires_at: "2026-12-31T00:00:00Z", ack_deadline: null, change_note: "Đổi phòng thi", material: true, injection_flagged: false } })] });
    render(<AnnouncementManager />);
    expect(await screen.findByRole("region", { name: "Nội dung chờ duyệt" })).toHaveProperty("textContent", expect.stringContaining("Thi tại nhà A1."));
    expect(screen.getByRole("region", { name: "Bản đang phát" }).textContent).toContain("Thi tại nhà A1.");
    expect(screen.getByRole("region", { name: "Bản sửa đề nghị" }).textContent).toContain("Thi tại nhà A2.");
    expect(screen.getAllByRole("link", { name: "https://huce.edu.vn/lich" }).length).toBe(2);
    expect(screen.getAllByText(/Đối tượng nhận: lớp 66IT1 \(5 người\)/).length).toBe(2);
  });

  it("takes a returned draft up again with the approver's reason, and deletes one only after asking", async () => {
    const draft = item({ status: "DRAFT", published_at: null, review_note: "Thiếu phòng thi." });
    api.authored.mockResolvedValue({ items: [draft] });
    api.deleteDraft.mockResolvedValue({ id: "a1" });
    const onEdit = vi.fn();
    render(<AnnouncementManager onEdit={onEdit} />);
    expect(await screen.findByText("Bị trả lại: Thiếu phòng thi.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Soạn tiếp" }));
    expect(onEdit).toHaveBeenCalledWith(draft);
    fireEvent.click(screen.getByRole("button", { name: "Xóa bản nháp" }));
    const dialog = await screen.findByRole("dialog", { name: "Xóa bản nháp này?" });
    expect(api.deleteDraft).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Xóa bản nháp" }));
    await waitFor(() => expect(api.deleteDraft).toHaveBeenCalledWith("a1"));
  });

  it("calls a scheduled announcement back to a draft, and says why when that fails", async () => {
    api.authored.mockResolvedValue({ items: [item({ status: "SCHEDULED", published_at: null, publish_at: "2026-12-30T01:00:00Z" })] });
    api.unschedule.mockRejectedValue(new Error("Chỉ hủy hẹn được thông báo đã hẹn giờ."));
    render(<AnnouncementManager />);
    expect(await screen.findByText(/Hẹn gửi/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hủy lịch gửi" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Hủy lịch gửi?" })).getByRole("button", { name: "Hủy lịch gửi" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Chỉ hủy hẹn được");
  });

  it("takes a notice that waits for approval back to a draft only after asking", async () => {
    api.authored.mockResolvedValue({ items: [item({ status: "PENDING_APPROVAL", published_at: null })] });
    api.unschedule.mockResolvedValue({ id: "a1", status: "DRAFT" });
    render(<AnnouncementManager />);
    fireEvent.click(await screen.findByRole("button", { name: "Lấy lại để sửa" }));
    const dialog = await screen.findByRole("dialog", { name: "Lấy lại thông báo đang chờ duyệt?" });
    expect(api.unschedule).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Lấy lại để sửa" }));
    await waitFor(() => expect(api.unschedule).toHaveBeenCalledWith("a1"));
  });

  it("names the class sections of a lecturer's notice instead of their ids", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.approvals.mockResolvedValue({ items: [waiting({ audience: { groups: [{ offering_ids: ["019a-section"] }] }, section_labels: { "019a-section": "Cấu trúc dữ liệu (CT101.01)" } })] });
    render(<AnnouncementManager />);
    expect(await screen.findByText(/lớp học phần Cấu trúc dữ liệu \(CT101\.01\)/)).toBeTruthy();
    expect(screen.queryByText(/019a-section/)).toBeNull();
  });

  it("does not ask for the approval queue while second approval is off", async () => {
    flags.secondApproval = false;
    api.authored.mockResolvedValue({ items: [] });
    render(<AnnouncementManager />);
    await waitFor(() => expect(api.authored).toHaveBeenCalled());
    expect(api.approvals).not.toHaveBeenCalled();
  });
});
