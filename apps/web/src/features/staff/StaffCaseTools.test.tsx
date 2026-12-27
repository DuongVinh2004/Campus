// 2026-12-15: officers fill a reply from a shared template, manage templates, send a case to another office with an
// internal reason, see files on the case and filter the queue by office.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StaffTicketsConsole } from "./StaffTicketsConsole";
import { staffApi, type StaffQueue, type TicketDetail } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return {
    ...actual,
    staffApi: {
      queue: vi.fn(), detail: vi.fn(), claim: vi.fn(), takeover: vi.fn(), reply: vi.fn(), setStatus: vi.fn(), note: vi.fn(),
      agentBrief: vi.fn().mockRejectedValue(new Error("off")), transfer: vi.fn(), templates: vi.fn(), createTemplate: vi.fn(),
      updateTemplate: vi.fn(), archiveTemplate: vi.fn(),
    },
  };
});

const detail: TicketDetail = {
  id: "t-5", code: "HS-2026-000005", service_kind: "GENERAL_SUPPORT", service_label: "Hỗ trợ thủ tục học vụ",
  title: "Xin bảng điểm", summary: "Em cần bảng điểm.", fields: {}, status: "IN_REVIEW", priority: "HIGH",
  owner_display: "Nguyễn Văn A", owner_code: "66IT001", assignee_display: "Cán bộ B",
  created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-02T08:00:00Z", due_at: "2026-12-08T08:00:00Z", overdue: false,
  unit: "MOT_CUA", unit_label: "Bộ phận Một cửa", events: [],
  attachments: [{ id: "a1", filename: "don.pdf", media_type: "application/pdf", byte_size: 4096, created_at: "2026-12-02T08:00:00Z",
    uploader_display: "Nguyễn Văn A", uploader_role_label: "Sinh viên", is_mine: false, download_url: "/v1/tickets/t-5/attachments/a1" }],
  units: { MOT_CUA: "Bộ phận Một cửa", DAO_TAO: "Phòng Đào tạo" },
  allowed_actions: ["reply", "status", "note", "attach", "transfer"],
};
const queue: StaffQueue = {
  items: [detail], overdue: 0,
  counts: { SUBMITTED: 0, IN_REVIEW: 1, NEED_INFO: 0, RESOLVED: 0, REJECTED: 0, CANCELLED: 0 },
  units: [{ key: "MOT_CUA", label: "Bộ phận Một cửa", open: 1 }, { key: "DAO_TAO", label: "Phòng Đào tạo", open: 0 }],
};
const template = { id: "tpl-1", title: "Đã nhận hồ sơ", body: "Chào {ho_ten}, hồ sơ {ma_ho_so} ({loai_thu_tuc}) đã được tiếp nhận.",
  created_by_display: "Hệ thống", updated_at: "2026-12-01T08:00:00Z" };

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("staff case tools", () => {
  it("fills the reply from a template, shows files and transfers with a reason", async () => {
    vi.mocked(staffApi.queue).mockResolvedValue(queue);
    vi.mocked(staffApi.detail).mockResolvedValue(detail);
    vi.mocked(staffApi.templates).mockResolvedValue({ items: [template], placeholders: { "{ho_ten}": "Họ tên sinh viên" } });
    vi.mocked(staffApi.transfer).mockResolvedValue({ ...detail, unit: "DAO_TAO", unit_label: "Phòng Đào tạo", assignee_display: null,
      allowed_actions: ["claim", "attach", "transfer"] });
    render(<StaffTicketsConsole initialId="t-5" />);

    expect(await screen.findByRole("link", { name: "don.pdf" })).toBeTruthy();
    expect(screen.getAllByText("Ưu tiên cao")).toHaveLength(2); // in the queue and on the case
    const select = await screen.findByLabelText("Mẫu trả lời");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    fireEvent.change(select, { target: { value: "tpl-1" } });
    expect((screen.getByTestId("staff-reply-input") as HTMLTextAreaElement).value)
      .toBe("Chào Nguyễn Văn A, hồ sơ HS-2026-000005 (Hỗ trợ thủ tục học vụ) đã được tiếp nhận.");
    // A template that does not fit is not cut in the middle: nothing is put in, and the officer is told.
    const reply = screen.getByTestId("staff-reply-input") as HTMLTextAreaElement;
    fireEvent.change(reply, { target: { value: "x".repeat(1950) } });
    fireEvent.change(select, { target: { value: "" } });
    fireEvent.change(select, { target: { value: "tpl-1" } });
    expect(reply.value).toBe("x".repeat(1950));
    expect(screen.getByText(/^Chưa chèn: ô trả lời chỉ nhận 2\.000 ký tự/)).toBeTruthy();
    // What the template leaves open is not sent to the student as it stands.
    fireEvent.change(reply, { target: { value: "Bạn vui lòng bổ sung: ... Đính kèm ngay trong hồ sơ." } });
    fireEvent.click(screen.getByTestId("staff-reply-submit"));
    expect(await screen.findByText(/chỗ “\.\.\.” chưa điền/)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.change(reply, { target: { value: "" } });

    const form = screen.getByTestId("staff-transfer-form");
    const unitSelect = within(form).getByLabelText("Đơn vị nhận");
    expect(within(unitSelect).queryByText("Bộ phận Một cửa")).toBeNull(); // the current office is not offered
    fireEvent.change(unitSelect, { target: { value: "DAO_TAO" } });
    const submit = screen.getByTestId("staff-transfer-submit");
    fireEvent.click(submit);
    expect((await within(form).findByRole("alert")).textContent).toContain("lý do chuyển");
    expect(staffApi.transfer).not.toHaveBeenCalled();
    fireEvent.change(within(form).getByLabelText("Lý do chuyển"), { target: { value: "Thuộc thẩm quyền Phòng Đào tạo" } });
    fireEvent.click(submit);
    await waitFor(() => expect(staffApi.transfer).toHaveBeenCalledWith("t-5", "DAO_TAO", "Thuộc thẩm quyền Phòng Đào tạo"));
    expect(await screen.findByText("Phòng Đào tạo", { selector: "dd" })).toBeTruthy();
  });

  it("filters the queue by office", async () => {
    vi.mocked(staffApi.queue).mockResolvedValue(queue);
    vi.mocked(staffApi.templates).mockResolvedValue({ items: [], placeholders: {} });
    render(<StaffTicketsConsole />);
    const filter = await screen.findByTestId("staff-unit-filter");
    fireEvent.change(filter, { target: { value: "DAO_TAO" } });
    await waitFor(() => expect(vi.mocked(staffApi.queue).mock.calls.at(-1)?.[0]).toMatchObject({ unit: "DAO_TAO" }));
  });

  it("creates a shared template from the manager", async () => {
    vi.mocked(staffApi.queue).mockResolvedValue(queue);
    vi.mocked(staffApi.detail).mockResolvedValue(detail);
    vi.mocked(staffApi.templates).mockResolvedValue({ items: [template], placeholders: { "{ho_ten}": "Họ tên sinh viên" } });
    vi.mocked(staffApi.createTemplate).mockResolvedValue({ ...template, id: "tpl-2", title: "Cần bổ sung" });
    render(<StaffTicketsConsole initialId="t-5" />);
    fireEvent.click(await screen.findByRole("button", { name: "Quản lý mẫu" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Thêm mẫu" }));
    fireEvent.change(within(dialog).getByLabelText(/Tên mẫu/), { target: { value: "Cần bổ sung" } });
    fireEvent.change(within(dialog).getByLabelText(/Nội dung/), { target: { value: "Bạn vui lòng bổ sung bản chụp thẻ sinh viên." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu mẫu" }));
    await waitFor(() => expect(staffApi.createTemplate).toHaveBeenCalledWith("Cần bổ sung", "Bạn vui lòng bổ sung bản chụp thẻ sinh viên."));
    await waitFor(() => expect(staffApi.templates).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/Viết nội dung trả lời/)).toBeNull(); // the reply form behind the dialog was not submitted
  });
});
