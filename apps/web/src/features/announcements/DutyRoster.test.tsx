import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ duty: vi.fn(), dutyAdd: vi.fn(), dutyRemove: vi.fn(), authored: vi.fn(), approvals: vi.fn(), approve: vi.fn(), reject: vi.fn(),
  audienceCount: vi.fn(), createDraft: vi.fn(), publishPreview: vi.fn(), publishConfirm: vi.fn() }));
vi.mock("../../lib/announcements-api", () => ({ announcementsApi: api }));
vi.mock("@/lib/features", () => ({ useFeature: () => true }));
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ApiClientError } from "@/lib/api/client";
import { addDays, vnToday } from "@/lib/vn-date";
import { AnnouncementCompose } from "./AnnouncementCompose";
import { AnnouncementManager } from "./AnnouncementManager";
import { DutyRoster } from "./DutyRoster";

const show = (node: React.ReactNode) => render(<ConfirmProvider>{node}</ConfirmProvider>);
const turn = { id: "d1", subject_id: "s1", name: "Trần Minh", starts_on: "2026-12-28", ends_on: "2027-01-03" };
const view = (over = {}) => ({ until: null, can_manage: true, max_days: 31, items: [turn], people: [{ subject_id: "s2", name: "Lê Hà" }], ...over });

beforeEach(() => { Object.values(api).forEach(f => f.mockReset()); });
afterEach(cleanup);

describe("people on duty", () => {
  it("lets an administrator name somebody for some days, after a confirmation", async () => {
    api.duty.mockResolvedValue(view());
    api.dutyAdd.mockResolvedValue({ id: "d2" });
    show(<DutyRoster />);
    expect(await screen.findByText("28/12/2026 đến 03/01/2027")).toBeTruthy();
    const add = screen.getByRole("button", { name: "Phân công trực" });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Người trực"), { target: { value: "s2" } });
    fireEvent.click(add);
    const dialog = await screen.findByRole("dialog", { name: "Phân công người trực?" });
    expect(dialog.textContent).toContain("Lê Hà");
    expect(api.dutyAdd).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Phân công" }));
    await waitFor(() => expect(api.dutyAdd).toHaveBeenCalledWith("s2", vnToday(), addDays(vnToday(), 6)));
  });

  it("keeps the reason of a refusal on the screen after the list is read again", async () => {
    api.duty.mockResolvedValue(view());
    api.dutyRemove.mockRejectedValue(new ApiClientError({ type: "", title: "", status: 404, detail: "Không tìm thấy lịch trực này.", code: "DUTY_NOT_FOUND" }));
    show(<DutyRoster />);
    fireEvent.click(await screen.findByRole("button", { name: "Bỏ lịch trực" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Bỏ lịch trực" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Không tìm thấy lịch trực này.");
    expect(api.duty).toHaveBeenCalledTimes(2);
  });

  it("shows other staff the list without the means to change it", async () => {
    api.duty.mockResolvedValue(view({ can_manage: false, people: [] }));
    show(<DutyRoster />);
    expect(await screen.findByText("Trần Minh")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("sending first", () => {
  const fill = () => {
    fireEvent.change(screen.getByLabelText(/^Tiêu đề/), { target: { value: "Nghỉ học sáng nay vì bão" } });
    fireEvent.change(screen.getByLabelText(/^Nội dung/), { target: { value: "Toàn trường nghỉ sáng nay." } });
    fireEvent.change(screen.getByLabelText("Hết hạn vào ngày"), { target: { value: "2099-12-30" } });
    fireEvent.click(screen.getByLabelText("Toàn trường"));
    fireEvent.change(screen.getByLabelText("Mức độ"), { target: { value: "URGENT" } });
  };
  beforeEach(() => {
    api.audienceCount.mockResolvedValue({ total: 900, by_role: [], by_faculty: [], by_cohort: [], warnings: [] });
    api.createDraft.mockResolvedValue({ id: "a1", row_version: 1 });
  });

  it("is offered only to somebody on duty, asks why, and says what happens", async () => {
    api.duty.mockResolvedValue(view({ until: "2027-01-03" }));
    api.publishPreview.mockResolvedValue({ preview_id: "p", confirmation_token: "t", warnings: [], summary: { total: 900, needs_approval: false, sent_first: true, knowledge_sync: false, publish_at: null } });
    show(<AnnouncementCompose />);
    fill();
    fireEvent.click(await screen.findByLabelText(/Gửi ngay, người thứ hai xem lại sau/));
    const send = screen.getByRole("button", { name: "Gửi thông báo" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Vì sao phải gửi ngay?"), { target: { value: "Bão vào trong đêm nay" } });
    fireEvent.click(send);
    const dialog = await screen.findByRole("dialog");
    expect(api.publishPreview).toHaveBeenCalledWith("a1", "Bão vào trong đêm nay");
    expect(dialog.textContent).toContain("Người thứ hai xem lại sau và có thể thu hồi.");
  });

  it("is not offered to anybody else", async () => {
    api.duty.mockResolvedValue(view());
    show(<AnnouncementCompose />);
    fill();
    await waitFor(() => expect(api.duty).toHaveBeenCalled());
    expect(screen.queryByLabelText(/Gửi ngay, người thứ hai xem lại sau/)).toBeNull();
  });

  it("stands in the queue as already sent; refusing it withdraws it with a reason the recipients read", async () => {
    api.authored.mockResolvedValue({ items: [] });
    api.approvals.mockResolvedValue({ items: [{ id: "a1", code: "TB-1", title: "Nghỉ học sáng nay", category: "ACADEMIC", priority: "URGENT", issuer_unit: "Một cửa", status: "PUBLISHED", revision: 1,
      expires_at: "2099-12-30T00:00:00Z", requires_ack: false, ack_deadline: null, published_at: "2026-12-28T00:00:00Z", row_version: 3, body: "Toàn trường nghỉ.", links: [],
      audience: { groups: [{}] }, audience_total: 900, kind: "SENT_FIRST", sent_first: { by: "Trần Minh", reason: "Bão vào trong đêm nay", at: "2026-12-28T00:00:00Z" } }] });
    api.reject.mockResolvedValue({});
    show(<AnnouncementManager />);
    expect(await screen.findByText("Đã gửi, chờ xem lại")).toBeTruthy();
    expect(screen.getByText(/Trần Minh gửi .*Lý do gửi ngay: Bão vào trong đêm nay/)).toBeTruthy();
    const refuse = screen.getByRole("button", { name: "Thu hồi" });
    fireEvent.change(screen.getByLabelText("Ghi chú của người duyệt"), { target: { value: "123456789" } });
    expect(refuse).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Ghi chú của người duyệt"), { target: { value: "Trường không cho nghỉ" } });
    fireEvent.click(refuse);
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Thu hồi thông báo đã gửi?" })).getByRole("button", { name: "Thu hồi" }));
    await waitFor(() => expect(api.reject).toHaveBeenCalledWith("a1", "Trường không cho nghỉ", 3));
  });
});
