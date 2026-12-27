import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { fakeApi } from "../training/test-api";
import { LeaveInbox, LeavePanel } from "./LeavePanel";
import { WaitingPanel } from "./WaitingPanel";
import { away, classDetail, leave, recordPreview, session } from "./test-data";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/classes", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.useFakeTimers({ now: new Date("2026-12-24T05:00:00+00:00"), toFake: ["Date"] }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });
const WRITE = { "POST /v1/classes/previews": () => recordPreview(), "POST /v1/classes/previews/pv-1:confirm": () => ({ message: "" }) };

it("lets a student ask leave for a coming session, never for one that is long past or already asked for", async () => {
  const days = [["old", "2026-12-10"], ["past", "2026-12-22"], ["asked", "2026-12-29"], ["next", "2026-12-31"]].map(([key, day]) =>
    ({ ...session({ key, starts_at: `${day}T00:00:00+00:00`, ends_at: `${day}T02:25:00+00:00` }), state: key === "past" || key === "old" ? "UNEXCUSED" : "UPCOMING", leave: key === "asked" ? "PENDING" : null }));
  const api = fakeApi({ ...WRITE, "GET /v1/classes/leave-requests\\?section_id=s1": () => ({ items: [], can_decide: false }),
    "GET /v1/classes/s1/attendance/me": () => ({ items: days, summary: { ...away(), left_sessions: 3 }, by_timetable: true, basis: "", limit_pct: 20 }) });
  render(<ConfirmProvider><LeavePanel section={classDetail({ relation: "STUDIES", can: { ask_leave: true } })} /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Xin nghỉ buổi học" }));
  const picks = await screen.findAllByRole("checkbox");
  expect(picks).toHaveLength(2);
  const form = screen.getByRole("form", { name: /Xin nghỉ/ });
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Em đi khám bệnh" } });
  fireEvent.submit(form);
  expect(api.writes()).toHaveLength(0); // no session chosen
  fireEvent.click(picks[1]);
  fireEvent.submit(form);
  await waitFor(() => expect(api.writes()[0].body).toEqual({ action: "leave.create", payload: { section_id: "s1", meeting_keys: ["next"], reason: "Em đi khám bệnh" } }));
});

it("offers no form once the mark sheet was handed in, and keeps what was asked before", async () => {
  fakeApi({ "GET /v1/classes/leave-requests\\?section_id=s1": () => ({ items: [leave()], can_decide: false }) });
  render(<ConfirmProvider><LeavePanel section={classDetail({ relation: "STUDIES", leave_closed: true, can: { ask_leave: true } })} /></ConfirmProvider>);
  expect(await screen.findByText(/không nhận thêm đơn/)).toBeTruthy();
  expect(await screen.findByText(/Chờ trả lời/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Xin nghỉ buổi học" })).toBeNull();
});

it("a lecturer approves at once and refuses only with a reason", async () => {
  const api = fakeApi({ ...WRITE, "GET /v1/classes/leave-requests\\?section_id=s1": () => ({ items: [leave()], can_decide: true }) });
  render(<ConfirmProvider><LeavePanel section={classDetail({ can: { decide_leave: true } })} /></ConfirmProvider>);
  expect(await screen.findByText("SIM-1001 Sinh viên 1")).toBeTruthy(); // the code goes with the name
  fireEvent.click(screen.getByRole("button", { name: /^Không duyệt/ }));
  const form = screen.getByRole("form", { name: "Không duyệt đơn" });
  fireEvent.submit(form);
  expect(api.writes()).toHaveLength(0);
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Buổi này có bài kiểm tra" } });
  fireEvent.submit(form);
  await waitFor(() => expect(api.writes()[0].body).toEqual({ action: "leave.decide", payload: { id: "l1", approve: false, note: "Buổi này có bài kiểm tra" } }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Không duyệt" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Không duyệt đơn" })).toBeNull()); // answered: no form left on it
});

it("the home page leads to what waits in one's classes, and is quiet when nothing does", async () => {
  const found = vi.fn();
  let items: unknown[] = [
    { kind: "NOT_TAKEN", section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", count: 2 },
    { kind: "ABSENCE", section_id: "s2", section_code: "PM-02", course_name: "Cơ sở dữ liệu", level: 2, percent_x10: 160 }, { kind: "TO_PUBLISH", count: 4 },
    { kind: "DEFERRALS", count: 1 }, { kind: "APPEALS", section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", count: 1 }];
  fakeApi({ "GET /v1/classes/to-do": () => ({ items }) });
  const view = render(<WaitingPanel onFound={found} />);
  expect((await screen.findByRole("link", { name: /Nhập môn phần mềm.*chưa điểm danh/ })).getAttribute("href")).toBe("/classes?id=s1&tab=attendance");
  expect(screen.getByRole("link", { name: /Cơ sở dữ liệu/ }).textContent).toContain("16%");
  expect(screen.getAllByRole("link").map(link => link.getAttribute("href"))).toContain("/grades/approvals");
  expect(screen.getByRole("link", { name: "1 đơn xin hoãn thi chờ trả lời" }).getAttribute("href")).toBe("/exams?tab=requests");
  expect(screen.getByRole("link", { name: /1 đơn phúc khảo chờ bạn trả lời/ }).getAttribute("href")).toBe("/classes?id=s1&tab=grades");
  expect(found).toHaveBeenCalled();
  view.unmount(); found.mockClear(); items = [{ kind: "SOMETHING_NEWER_THAN_THIS_PAGE", count: 2 }]; // the server learned it after the page was opened: passed over
  const quiet = render(<WaitingPanel onFound={found} />);
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(quiet.container.innerHTML).toBe(""));
  expect(found).not.toHaveBeenCalled();
});

it("counts only the requests about a session that is still on", async () => {
  fakeApi({ "GET /v1/classes/leave-requests\\?status=PENDING": () => ({ items: [leave({ id: "off", sessions: [session({ cancelled: true })] }), leave({ id: "on" })], can_decide: true }) });
  render(<ConfirmProvider><LeaveInbox /></ConfirmProvider>);
  expect(await screen.findByRole("heading", { name: "1 đơn xin nghỉ chờ trả lời" })).toBeTruthy();
});
