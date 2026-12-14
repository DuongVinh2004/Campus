// Business audit 2026-12-14: a student can reopen a resolved request, an officer can take over a case another officer
// holds (instead of seeing buttons the server refuses), and both see that the deadline clock is paused while the student
// is asked for information.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SubmittedTickets } from "./SubmittedTickets";
import { StaffTicketsConsole } from "@/features/staff/StaffTicketsConsole";
import { staffApi, ticketsApi, type StaffQueue, type TicketDetail } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return {
    ...actual,
    ticketsApi: { mine: vi.fn(), detail: vi.fn(), reply: vi.fn(), cancel: vi.fn(), reopen: vi.fn() },
    staffApi: { queue: vi.fn(), detail: vi.fn(), claim: vi.fn(), takeover: vi.fn(), reply: vi.fn(), setStatus: vi.fn(), note: vi.fn(), agentBrief: vi.fn() },
  };
});

const base: TicketDetail = {
  id: "t-9", code: "HS-2026-000009", service_kind: "GENERAL_SUPPORT", service_label: "Hỗ trợ thủ tục học vụ",
  title: "Đăng ký học phần bị lỗi", summary: "Em không đăng ký được học phần IT1001.", fields: {},
  status: "RESOLVED", priority: "NORMAL", owner_display: "Sinh viên A", owner_code: "66IT001", assignee_display: "Cán bộ B",
  created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-02T08:00:00Z", due_at: "2026-12-08T08:00:00Z", overdue: false,
  events: [], allowed_actions: ["reopen"],
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("student reopen", () => {
  it("sends what is still not solved and shows the reopened request", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [base] });
    vi.mocked(ticketsApi.detail).mockResolvedValue(base);
    vi.mocked(ticketsApi.reopen).mockResolvedValue({ ...base, status: "IN_REVIEW", allowed_actions: ["cancel", "reply"] });
    render(<SubmittedTickets initialId="t-9" />);
    const input = await screen.findByTestId("ticket-reopen-input");
    const submit = screen.getByTestId("ticket-reopen-submit") as HTMLButtonElement;
    fireEvent.change(input, { target: { value: "ok" } });
    expect(submit.disabled).toBe(true);
    fireEvent.change(input, { target: { value: "Học phần vẫn chưa hiện trong thời khóa biểu" } });
    fireEvent.click(submit);
    await waitFor(() => expect(ticketsApi.reopen).toHaveBeenCalledWith("t-9", "Học phần vẫn chưa hiện trong thời khóa biểu"));
    await waitFor(() => expect(screen.queryByTestId("ticket-reopen-input")).toBeNull());
  });

  it("says the deadline is paused while the student is asked for information", async () => {
    const waiting = { ...base, status: "NEED_INFO" as const, sla_paused: true, allowed_actions: ["cancel", "reply"] as TicketDetail["allowed_actions"] };
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [waiting] });
    vi.mocked(ticketsApi.detail).mockResolvedValue(waiting);
    render(<SubmittedTickets initialId="t-9" />);
    expect(await screen.findByTestId("ticket-sla-paused")).toBeDefined();
  });
});

describe("officer takeover", () => {
  const held: TicketDetail = { ...base, status: "IN_REVIEW", allowed_actions: ["takeover", "note"] };
  const queue: StaffQueue = { items: [held], counts: { SUBMITTED: 0, IN_REVIEW: 1, NEED_INFO: 0, RESOLVED: 0, REJECTED: 0, CANCELLED: 0 }, overdue: 0 };

  it("offers a takeover with a reason, not claim or reply, on a case another officer holds", async () => {
    vi.mocked(staffApi.queue).mockResolvedValue(queue);
    vi.mocked(staffApi.detail).mockResolvedValue(held);
    vi.mocked(staffApi.takeover).mockResolvedValue({ ...held, assignee_display: "Cán bộ C", allowed_actions: ["reply", "status", "note"] });
    render(<StaffTicketsConsole initialId="t-9" />);
    const button = await screen.findByTestId("staff-takeover-button");
    expect(screen.queryByTestId("staff-claim-button")).toBeNull();
    fireEvent.click(button);
    expect(staffApi.takeover).not.toHaveBeenCalled();
    expect((await screen.findByRole("alert")).textContent).toContain("lý do");
    fireEvent.change(screen.getByLabelText("Lý do nhận chuyển"), { target: { value: "Cán bộ B nghỉ phép tuần này" } });
    fireEvent.click(button);
    await waitFor(() => expect(staffApi.takeover).toHaveBeenCalledWith("t-9", "Cán bộ B nghỉ phép tuần này"));
  });
});
