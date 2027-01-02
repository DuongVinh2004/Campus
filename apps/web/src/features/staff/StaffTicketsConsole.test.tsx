import { ApiClientError, SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StaffTicketsConsole } from "./StaffTicketsConsole";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ShellActorContext } from "@/lib/shell-actor";
import { staffApi, type StaffQueue, type Ticket, type TicketDetail } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return {
    ...actual,
    staffApi: {
      queue: vi.fn(),
      detail: vi.fn(),
      claim: vi.fn(),
      reply: vi.fn(),
      setStatus: vi.fn(),
      note: vi.fn(),
    },
  };
});

const sampleTicket1: Ticket = {
  id: "t-1",
  code: "TK-001",
  service_kind: "GENERAL_SUPPORT",
  service_label: "Hỗ trợ thủ tục học vụ",
  title: "Yêu cầu cấp bảng điểm tạm thời",
  summary: "Cần bảng điểm học kỳ 1 để làm hồ sơ học bổng.",
  fields: { "Học kỳ": "Kỳ 1", "Số lượng": "2 bản" },
  status: "SUBMITTED",
  priority: "NORMAL",
  owner_display: "Nguyễn Văn A",
  owner_code: "123456",
  assignee_display: null,
  created_at: "2025-02-15T08:30:00Z",
  updated_at: "2025-02-15T08:30:00Z",
  due_at: "2025-02-20T17:00:00Z",
  overdue: false,
};

const sampleTicket2: Ticket = {
  id: "t-2",
  code: "TK-002",
  service_kind: "GRADE_APPEAL",
  service_label: "Phúc khảo kết quả học tập",
  title: "Phúc khảo điểm thi Toán cao cấp",
  summary: "Điểm thi có sự chênh lệch lớn.",
  fields: { "Mã môn": "MATH101" },
  status: "IN_REVIEW",
  priority: "HIGH",
  owner_display: "Trần Thị B",
  owner_code: "654321",
  assignee_display: "Cán bộ Hỗ trợ",
  created_at: "2025-02-10T08:30:00Z",
  updated_at: "2025-02-11T09:00:00Z",
  due_at: "2025-02-12T17:00:00Z",
  overdue: true,
};

const sampleQueue: StaffQueue = {
  items: [sampleTicket1, sampleTicket2],
  counts: {
    SUBMITTED: 1,
    IN_REVIEW: 1,
    NEED_INFO: 0,
    RESOLVED: 0,
    REJECTED: 0,
    CANCELLED: 0,
  },
  overdue: 1,
};

const sampleDetail1: TicketDetail = {
  ...sampleTicket1,
  events: [
    {
      id: "ev-1",
      kind: "CREATED",
      actor_role: "STUDENT",
      actor_display: "Nguyễn Văn A",
      body: "Đã tạo yêu cầu hỗ trợ",
      visibility: "PUBLIC",
      created_at: "2025-02-15T08:30:00Z",
    },
    {
      id: "ev-2",
      kind: "NOTE",
      actor_role: "STAFF",
      actor_display: "Cán bộ Lưu",
      body: "Đã kiểm tra sơ bộ hồ sơ.",
      visibility: "INTERNAL",
      created_at: "2025-02-15T09:00:00Z",
    },
  ],
  allowed_actions: ["claim", "reply", "note"],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

beforeEach(() => {
  vi.mocked(staffApi.queue).mockResolvedValue(sampleQueue);
  vi.mocked(staffApi.detail).mockResolvedValue(sampleDetail1);
});

describe("StaffTicketsConsole", () => {
  it("renders queue list with filter chips and ticket cards", async () => {
    render(<StaffTicketsConsole />);

    expect(screen.getByTestId("staff-console")).toBeDefined();
    await waitFor(() => {
      expect(screen.getByTestId("staff-ticket-t-1")).toBeDefined();
      expect(screen.getByTestId("staff-ticket-t-2")).toBeDefined();
    });

    expect(screen.getByTestId("staff-filter-open")).toBeDefined();
    expect(screen.getByTestId("staff-filter-SUBMITTED")).toBeDefined();
    expect(screen.getByTestId("staff-filter-IN_REVIEW")).toBeDefined();
    expect(screen.getByTestId("staff-filter-closed")).toBeDefined();

    expect(screen.getByText("Yêu cầu cấp bảng điểm tạm thời")).toBeDefined();
    expect(screen.getByText("Phúc khảo điểm thi Toán cao cấp")).toBeDefined();
    expect(screen.getAllByText(/^Quá hạn \d+ ngày$/).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Còn hạn 1" })).toBeDefined();
  });

  it("loads ticket detail when initialId is provided", async () => {
    render(<StaffTicketsConsole initialId="t-1" />);

    await waitFor(() => {
      expect(staffApi.detail).toHaveBeenCalledWith("t-1");
    });

    const detailPanel = screen.getByTestId("staff-detail");
    expect(detailPanel).toBeDefined();

    expect(await screen.findByText("Cần bảng điểm học kỳ 1 để làm hồ sơ học bổng.")).toBeDefined();
    expect(screen.getByText("Kỳ 1")).toBeDefined();
    expect(screen.getAllByText("Ghi chú nội bộ").length).toBe(2);
    expect(screen.getByText("Đã kiểm tra sơ bộ hồ sơ.")).toBeDefined();
  });

  it("handles queue error and allows retry", async () => {
    vi.mocked(staffApi.queue).mockRejectedValueOnce(new ApiClientError({ type: "x", title: "Lỗi", status: 503, detail: "Lỗi kết nối máy chủ", code: "UNAVAILABLE" }));
    render(<StaffTicketsConsole />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Lỗi kết nối máy chủ");

    vi.mocked(staffApi.queue).mockResolvedValueOnce(sampleQueue);
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));

    await waitFor(() => {
      expect(screen.getByTestId("staff-ticket-t-1")).toBeDefined();
    });
  });

  it("leads to signing in when the session is over, and finds a name typed without tone marks", async () => {
    vi.mocked(staffApi.queue).mockRejectedValueOnce(new ApiClientError({ type: "x", title: "Unauthorized", status: 401, detail: "A valid Bearer token is required.", code: "UNAUTHENTICATED" }))
      .mockResolvedValue(sampleQueue);
    const { unmount } = render(<StaffTicketsConsole />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(SESSION_EXPIRED_MESSAGE);
    expect(screen.getByRole("link", { name: "Đăng nhập lại" }).getAttribute("href")).toContain("login");
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    unmount();
    render(<StaffTicketsConsole />);
    await screen.findByTestId("staff-ticket-t-1");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "nguyen van a" } });
    expect(screen.getByTestId("staff-ticket-t-1")).toBeDefined();
  });

  it("offers no retry and stops asking when the account may not work the queue", async () => {
    vi.mocked(staffApi.queue).mockClear();
    vi.mocked(staffApi.queue).mockRejectedValue(new ApiClientError({ type: "x", title: "Không có quyền", status: 403, detail: "Chỉ cán bộ hỗ trợ xem được hàng chờ.", code: "FORBIDDEN" }));
    render(<StaffTicketsConsole />);
    expect((await screen.findByRole("alert")).textContent).toContain("Trang này dành cho cán bộ xử lý hồ sơ");
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Làm mới" })).toBeNull();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(vi.mocked(staffApi.queue)).toHaveBeenCalledTimes(1);
  });

  it("claims ticket on button click and fires notification event", async () => {
    const dispatchSpy = vi.spyOn(window, "dispatchEvent");
    vi.mocked(staffApi.claim).mockResolvedValueOnce({
      ...sampleDetail1,
      assignee_display: "Cán bộ Hiện Tại",
      allowed_actions: ["reply", "note"],
    });

    render(<StaffTicketsConsole initialId="t-1" />);

    const claimBtn = await screen.findByTestId("staff-claim-button");
    fireEvent.click(claimBtn);

    await waitFor(() => {
      expect(staffApi.claim).toHaveBeenCalledWith("t-1");
      expect(dispatchSpy).toHaveBeenCalledWith(expect.objectContaining({ type: "campus:notifications-changed" }));
    });
  });

  it("opens the reply box once a case is taken over, not the internal note", async () => {
    vi.mocked(staffApi.detail).mockResolvedValueOnce({ ...sampleDetail1, allowed_actions: ["claim", "note"] });
    vi.mocked(staffApi.claim).mockResolvedValueOnce({ ...sampleDetail1, allowed_actions: ["reply", "note"] });
    render(<StaffTicketsConsole initialId="t-1" />);
    fireEvent.click(await screen.findByTestId("staff-claim-button"));
    expect(await screen.findByRole("button", { name: "Trả lời sinh viên" })).toHaveAttribute("aria-pressed", "true");
    expect(document.getElementById("staff-reply-input")).toBeVisible();
  });

  // The notice about a rating links to the case, so the case has to show it.
  it("shows how the student rated the closed case", async () => {
    vi.mocked(staffApi.detail).mockResolvedValueOnce({ ...sampleDetail1, status: "RESOLVED", allowed_actions: ["note"], rating: { score: 4, comment: "Trả lời nhanh", created_at: "2026-12-27T15:21:06Z" } });
    render(<StaffTicketsConsole initialId="t-1" />);
    expect(await screen.findByText(/4\/5 sao/)).toHaveTextContent("Trả lời nhanh");
  });

  it("requires confirmation when reply status is RESOLVED and submits on confirm", async () => {
    vi.mocked(staffApi.reply).mockResolvedValueOnce({
      ...sampleDetail1,
      status: "RESOLVED",
      allowed_actions: ["note"],
    });

    render(<ConfirmProvider><StaffTicketsConsole initialId="t-1" /></ConfirmProvider>);

    const textarea = await screen.findByTestId("staff-reply-input");
    fireEvent.change(textarea, { target: { value: "Đã xử lý xong và cấp bảng điểm." } });

    fireEvent.click(screen.getByRole("radio", { name: "Đã giải quyết" }));

    const submitBtn = screen.getByTestId("staff-reply-submit");
    fireEvent.click(submitBtn);

    expect(await screen.findByRole("heading", { name: "Đóng hồ sơ?" })).toBeDefined();
    expect(staffApi.reply).not.toHaveBeenCalled();

    const confirmBtn = screen.getByRole("button", { name: "Đóng hồ sơ" });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      // with the newest line the officer had read
      expect(staffApi.reply).toHaveBeenCalledWith("t-1", "Đã xử lý xong và cấp bảng điểm.", "RESOLVED", "ev-2");
    });
  });

  it("keeps what was typed for a case while another one is opened", async () => {
    vi.mocked(staffApi.detail).mockImplementation(async (id) => ({ ...sampleDetail1, ...(id === "t-2" ? sampleTicket2 : {}) }));
    render(<StaffTicketsConsole initialId="t-1" />);
    fireEvent.change(await screen.findByTestId("staff-reply-input"), { target: { value: "Em chờ thêm một ngày nhé." } });
    fireEvent.click(await screen.findByTestId("staff-ticket-t-2"));
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: sampleTicket2.title })).toBeDefined());
    expect((screen.getByTestId("staff-reply-input") as HTMLTextAreaElement).value).toBe("");
    fireEvent.click(screen.getByTestId("staff-ticket-t-1"));
    await waitFor(() => expect((screen.getByTestId("staff-reply-input") as HTMLTextAreaElement).value).toBe("Em chờ thêm một ngày nhé."));
  });

  it("says that a refusal is final and that a solved case can be reopened for 14 days", async () => {
    render(<ConfirmProvider><StaffTicketsConsole initialId="t-1" /></ConfirmProvider>);
    fireEvent.change(await screen.findByTestId("staff-reply-input"), { target: { value: "Kết quả hồ sơ." } });
    for (const [outcome, says] of [["Từ chối", /không mở lại được/], ["Đã giải quyết", /mở lại được trong 14 ngày/]] as const) {
      fireEvent.click(screen.getByRole("radio", { name: outcome }));
      fireEvent.click(screen.getByTestId("staff-reply-submit"));
      const card = await screen.findByRole("dialog");
      expect(card.textContent).toMatch(says);
      fireEvent.click(screen.getByRole("button", { name: "Quay lại" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
  });

  it("tells the officer when the student writes while the case is open, and when the queue could not be refreshed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<StaffTicketsConsole initialId="t-1" />);
      fireEvent.change(await screen.findByTestId("staff-reply-input"), { target: { value: "Từ chối vì thiếu giấy." } });
      expect(screen.queryByText(/Sinh viên vừa gửi thêm nội dung/)).toBeNull();
      vi.mocked(staffApi.detail).mockResolvedValue({ ...sampleDetail1, events: [...sampleDetail1.events,
        { id: "ev-3", kind: "STUDENT_REPLY", actor_role: "STUDENT", actor_display: "Nguyễn Văn A", body: "Em gửi giấy xác nhận.", visibility: "PUBLIC", created_at: "2025-02-15T10:00:00Z" }] });
      vi.mocked(staffApi.queue).mockRejectedValue(new Error("503"));
      await vi.advanceTimersByTimeAsync(30_000);
      expect(await screen.findByText(/Sinh viên vừa gửi thêm nội dung/)).toBeDefined();
      expect(screen.getByText("Em gửi giấy xác nhận.")).toBeDefined();
      expect((screen.getByTestId("staff-reply-input") as HTMLTextAreaElement).value).toBe("Từ chối vì thiếu giấy.");
      expect(await screen.findByText(/Chưa cập nhật được hàng đợi/)).toBeDefined();
    } finally { vi.useRealTimers(); }
  });

  it("keeps an unsent answer for the same officer when they leave the page and come back", async () => {
    window.sessionStorage.clear();
    const desk = (id: string) => <ShellActorContext.Provider value={{ loaded: true, id, roles: ["SUPPORT_OFFICER"] }}><StaffTicketsConsole initialId="t-1" /></ShellActorContext.Provider>;
    const value = () => (screen.getByTestId("staff-reply-input") as HTMLTextAreaElement).value;
    const first = render(desk("can-bo-1"));
    fireEvent.change(await screen.findByTestId("staff-reply-input"), { target: { value: "Đang viết dở" } });
    first.unmount();
    const second = render(desk("can-bo-1"));
    await screen.findByTestId("staff-reply-input");
    expect(value()).toBe("Đang viết dở");
    second.unmount();
    render(desk("can-bo-2"));
    await screen.findByTestId("staff-reply-input");
    expect(value()).toBe("");
  });

  it("says what is missing instead of sending an empty reply", async () => {
    vi.mocked(staffApi.reply).mockClear();
    render(<StaffTicketsConsole initialId="t-1" />);
    fireEvent.click(await screen.findByTestId("staff-reply-submit"));
    expect((await screen.findByRole("alert")).textContent).toContain("Viết nội dung trả lời");
    expect(staffApi.reply).not.toHaveBeenCalled();
  });

  it("goes through the queue with J and K and starts a reply with R", async () => {
    vi.mocked(staffApi.detail).mockImplementation(async (id) => ({ ...sampleDetail1, ...(id === "t-2" ? sampleTicket2 : {}) }));
    render(<StaffTicketsConsole />);
    const rows = await waitFor(() => { const found = screen.getAllByTestId(/^staff-ticket-t-/); expect(found).toHaveLength(2); return found; });
    const order = rows.map(row => row.getAttribute("data-testid"));
    fireEvent.keyDown(document.body, { key: "j" });
    await waitFor(() => expect(screen.getByTestId(order[0]!).getAttribute("aria-pressed")).toBe("true"));
    fireEvent.keyDown(document.body, { key: "j" });
    await waitFor(() => expect(screen.getByTestId(order[1]!).getAttribute("aria-pressed")).toBe("true"));
    fireEvent.keyDown(document.body, { key: "k" });
    await waitFor(() => expect(screen.getByTestId(order[0]!).getAttribute("aria-pressed")).toBe("true"));
    const reply = await screen.findByTestId("staff-reply-input");
    fireEvent.click(screen.getByRole("button", { name: "Ghi chú nội bộ" })); // even when the internal note is the one on screen
    fireEvent.keyDown(document.body, { key: "r" });
    await waitFor(() => expect(document.activeElement).toBe(reply));
    expect(screen.getByRole("button", { name: "Trả lời sinh viên" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.keyDown(reply, { key: "j" }); // typing a j is only a letter
    expect(screen.getByTestId(order[0]!).getAttribute("aria-pressed")).toBe("true");
  });
});
