// 2026-12-15: a student can add files to an open request, ask to prioritise an overdue one, rate a closed one, and sees
// when the deadline is only provisional (computed from a working calendar nobody has approved).
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SubmittedTickets } from "./SubmittedTickets";
import { ticketsApi, uploadTicketAttachment, type TicketDetail } from "@/lib/campus-ops-api";
import { ApiClientError, type ProblemDetails } from "@/lib/api/client";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return {
    ...actual,
    uploadTicketAttachment: vi.fn(),
    ticketsApi: { mine: vi.fn(), detail: vi.fn(), reply: vi.fn(), cancel: vi.fn(), reopen: vi.fn(), nudge: vi.fn(), rate: vi.fn() },
  };
});

const open: TicketDetail = {
  id: "t-1", code: "HS-2026-000001", service_kind: "GENERAL_SUPPORT", service_label: "Hỗ trợ thủ tục học vụ",
  title: "Xin bảng điểm", summary: "Em cần bảng điểm.", fields: {}, status: "IN_REVIEW", priority: "NORMAL",
  owner_display: "Sinh viên A", owner_code: "66IT001", assignee_display: "Cán bộ B",
  created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-02T08:00:00Z", due_at: "2026-12-08T08:00:00Z", overdue: true,
  sla_basis: "WORKING_DAYS_DEMO", events: [], attachments: [], allowed_actions: ["reply", "attach", "nudge"],
};

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("student request extras", () => {
  it("marks an overdue request, labels a provisional deadline, sends a file and asks to prioritise", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [open] });
    vi.mocked(ticketsApi.detail)
      .mockResolvedValueOnce(open)
      .mockResolvedValue({ ...open, attachments: [{ id: "a1", filename: "don.pdf", media_type: "application/pdf", byte_size: 2048,
        created_at: "2026-12-03T08:00:00Z", uploader_display: "Sinh viên A", uploader_role_label: "Sinh viên", is_mine: true,
        download_url: "/v1/tickets/t-1/attachments/a1" }] });
    vi.mocked(uploadTicketAttachment).mockResolvedValue({} as never);
    vi.mocked(ticketsApi.nudge).mockResolvedValue({ ...open, priority: "HIGH", allowed_actions: ["reply", "attach"] });
    render(<SubmittedTickets initialId="t-1" />);
    expect(await screen.findByTestId("ticket-overdue-t-1")).toBeTruthy();
    expect(await screen.findByTestId("ticket-due-provisional")).toBeTruthy();

    const file = new File(["%PDF-1.4"], "don.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByTestId("ticket-attach-input"), { target: { files: [file] } });
    await waitFor(() => expect(uploadTicketAttachment).toHaveBeenCalledWith("t-1", file));
    expect(await screen.findByRole("link", { name: "don.pdf" })).toBeTruthy();

    fireEvent.click(screen.getByTestId("ticket-nudge"));
    await waitFor(() => expect(ticketsApi.nudge).toHaveBeenCalledWith("t-1"));
    expect(await screen.findByText(/Cán bộ phụ trách đã được báo/)).toBeTruthy();
    expect(screen.queryByTestId("ticket-nudge")).toBeNull();
  });

  it("shows the case as it stands once a cancellation was refused and the question is closed", async () => {
    const mine: TicketDetail = { ...open, allowed_actions: ["reply", "cancel"] };
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [mine] });
    vi.mocked(ticketsApi.detail).mockResolvedValueOnce(mine).mockResolvedValue({ ...open, status: "RESOLVED", allowed_actions: ["rate"] });
    vi.mocked(ticketsApi.cancel).mockRejectedValue(new ApiClientError({ status: 409, detail: "Hồ sơ đã đóng, không hủy được." } as ProblemDetails));
    render(<SubmittedTickets initialId="t-1" />);
    fireEvent.click(await screen.findByTestId("ticket-cancel-button"));
    fireEvent.click(screen.getByTestId("ticket-cancel-confirm"));
    expect(await screen.findByText("Hồ sơ đã đóng, không hủy được.")).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("ticket-cancel-confirm")).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Giữ lại" }));
    await waitFor(() => expect(screen.queryByTestId("ticket-cancel-button")).toBeNull());
  });

  it("refuses a file over 10 MB before sending it", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [open] });
    vi.mocked(ticketsApi.detail).mockResolvedValue(open);
    render(<SubmittedTickets initialId="t-1" />);
    const input = await screen.findByTestId("ticket-attach-input");
    const big = new File(["x"], "lon.pdf", { type: "application/pdf" });
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("lớn hơn 10 MB");
    expect(uploadTicketAttachment).not.toHaveBeenCalled();
  });

  it("rates a closed request once", async () => {
    const closed: TicketDetail = { ...open, status: "RESOLVED", overdue: false, sla_basis: "WORKING_DAYS_APPROVED", allowed_actions: ["reopen", "rate"] };
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [closed] });
    vi.mocked(ticketsApi.detail).mockResolvedValue(closed);
    vi.mocked(ticketsApi.rate).mockResolvedValue({ ...closed, allowed_actions: ["reopen"], rating: { score: 4, comment: "", created_at: "2026-12-04T08:00:00Z" } });
    render(<SubmittedTickets initialId="t-1" />);
    const submit = (await screen.findByTestId("ticket-rating-submit")) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("4 sao"));
    fireEvent.click(submit);
    await waitFor(() => expect(ticketsApi.rate).toHaveBeenCalledWith("t-1", 4, ""));
    expect(await screen.findByTestId("ticket-rating")).toHaveTextContent("4/5");
    expect(screen.queryByTestId("ticket-rating-form")).toBeNull();
    expect(screen.queryByTestId("ticket-due-provisional")).toBeNull();
  });
});
