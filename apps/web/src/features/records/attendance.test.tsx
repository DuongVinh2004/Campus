import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { fakeApi, type Routes } from "../training/test-api";
import { AttendancePanel } from "./AttendancePanel";
import { away, classDetail, person, recordPreview, session } from "./test-data";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/classes", useSearchParams: () => new URLSearchParams() }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); push.mockReset(); });

const teaches = classDetail({ can: { record_attendance: true } });
const sheet = (over: Record<string, unknown> = {}) => ({ session: session(), state: "FREE", revision: 0, taken_at: null, can_save: true, reason_needed: false, items: [person(1), person(2), person(3)], changes: [], ...over });
const SAVE = { "POST /v1/classes/previews": () => recordPreview(), "POST /v1/classes/previews/pv-1:confirm": () => ({ action: "attendance.save", message: "" }) };
const open = (over: Record<string, unknown> = {}, routes: Routes = SAVE) => {
  const api = fakeApi({ "GET /v1/classes/s1/sessions/m1%3AW15/attendance": () => sheet(over), ...routes }), saved = vi.fn();
  render(<ConfirmProvider><AttendancePanel section={teaches} session="m1:W15" onChanged={saved} /></ConfirmProvider>);
  return { api, saved };
};
const row = async (name: string) => (await screen.findByText(name)).closest("li")!;

it("starts with everybody present: one tap for each absent student, then save and confirm", async () => {
  const { api, saved } = open();
  let taps = 0;
  const tap = (node: HTMLElement) => { taps += 1; fireEvent.click(node); };
  expect((within(await row("Sinh viên 1")).getByRole("radio", { name: "Có mặt" }) as HTMLInputElement).checked).toBe(true);
  tap(within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }));
  expect(within(screen.getByRole("group", { name: "Lưu điểm danh" })).getByText("2 có mặt")).toBeTruthy();
  tap(screen.getByRole("button", { name: "Lưu điểm danh" }));
  tap(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm danh" }));
  await waitFor(() => expect(saved).toHaveBeenCalledOnce());
  expect(taps).toBe(1 + 2);
  const [asked, written] = api.writes();
  expect(asked.body).toEqual({ action: "attendance.save", payload: { section_id: "s1", meeting_key: "m1:W15", revision: 0, marks: [
    { enrolment_id: "e1", state: "PRESENT" }, { enrolment_id: "e2", state: "UNEXCUSED" }, { enrolment_id: "e3", state: "PRESENT" }] } });
  expect(written.headers["Idempotency-Key"]).toBeTruthy();
  expect(push).toHaveBeenCalledWith("/classes?id=s1&tab=attendance");
});

it("takes no other tap while it is being saved, and takes them again when that failed", async () => {
  const { api } = open({}, { ...SAVE, "POST /v1/classes/previews/pv-1:confirm": () => ({ status: 409, body: { status: 409, code: "STALE", detail: "Vừa lưu ở nơi khác." } }) });
  const answer = api.spy.getMockImplementation()!;
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  api.spy.mockImplementation(async (input, init) => { if (String(input).includes(":confirm")) await held; return answer(input, init); });
  const late = async () => within(await row("Sinh viên 3")).getByRole("radio", { name: "Muộn" }) as HTMLInputElement;
  fireEvent.click(within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }));
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm danh" }));
  await screen.findByRole("button", { name: "Đang lưu…" });
  fireEvent.click(await late());
  expect((await late()).checked).toBe(false);
  release();
  await screen.findByText("Vừa lưu ở nơi khác.");
  fireEvent.click(await late());
  expect((await late()).checked).toBe(true);
});

it("lists who changed a mark after it was saved, from what to what and why", async () => {
  open({ revision: 2, taken_at: "2026-12-24T03:00:00+00:00", changes: [{ id: "h1", student_code: "SIM-1002", display_name: "Sinh viên 2", reason: "Ghi nhầm người", by: "Phòng Đào tạo", at: "2026-12-24T04:00:00+00:00",
    before: { state: "UNEXCUSED", minutes_missed: 0, note: "" }, after: { state: "LATE", minutes_missed: 10, note: "" } }] });
  const history = await screen.findByRole("region", { name: "Lịch sử sửa điểm danh" });
  expect(history.textContent).toContain("Từ vắng thành muộn 10 phút");
  expect(history.textContent).toContain("Lý do: Ghi nhầm người");
});

it("shows the approved request, sends the minutes of a late student, and leaves out who had not joined yet", async () => {
  const { api } = open({ items: [person(1, { state: "EXCUSED", on_leave: true }), person(2), person(3, { joined: false })] });
  expect(within(await row("Sinh viên 1")).getByText("Có đơn đã duyệt")).toBeTruthy();
  expect(within(await row("Sinh viên 3")).queryByRole("radio")).toBeNull();
  const late = await row("Sinh viên 2");
  fireEvent.click(within(late).getByRole("radio", { name: "Muộn" }));
  fireEvent.change(within(late).getByLabelText(/Số phút muộn/), { target: { value: "15 phút" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  await waitFor(() => expect(api.writes()).toHaveLength(1));
  expect((api.writes()[0].body!.payload as { marks: unknown[] }).marks).toEqual([{ enrolment_id: "e1", state: "EXCUSED" }, { enrolment_id: "e2", state: "LATE", minutes_missed: 15 }]);
});

it("asks for the reason of a late change before anything is sent", async () => {
  const { api } = open({ state: "REASON", reason_needed: true });
  await row("Sinh viên 1");
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  expect(screen.getByRole("alert").textContent).toContain("Ghi lý do");
  expect(document.activeElement).toBe(screen.getByLabelText(/Lý do ghi hoặc sửa/));
  expect(api.writes()).toHaveLength(0);
  fireEvent.change(screen.getByLabelText(/Lý do ghi hoặc sửa/), { target: { value: "Quên lưu sau giờ học" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  await waitFor(() => expect(api.writes()[0].body!.payload).toMatchObject({ reason: "Quên lưu sau giờ học" }));
});

it("keeps what was tapped when the sheet was changed by somebody else, and offers the new list", async () => {
  open({}, { "POST /v1/classes/previews": () => ({ status: 409, body: { detail: "Bảng điểm danh vừa được người khác lưu.", code: "STALE" } }) });
  fireEvent.click(within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }));
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  expect((await screen.findByRole("alert")).textContent).toContain("vừa được người khác lưu");
  expect((within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }) as HTMLInputElement).checked).toBe(true);
  expect(screen.getByRole("button", { name: "Tải lại danh sách" })).toBeTruthy();
});

it("lists the sessions that wait first, and shows the head of department a sheet without anything to press", async () => {
  fakeApi({ "GET /v1/classes/s1/sessions": () => ({ can_record: true, items: [
    { ...session({ key: "m1:W14", starts_at: "2026-12-17T00:00:00+00:00", ends_at: "2026-12-17T02:25:00+00:00", week: 14 }), state: "REASON", taken: true, counts: { PRESENT: 2, LATE: 0, EXCUSED: 0, UNEXCUSED: 1 } },
    { ...session(), state: "FREE", taken: false, counts: null }] }) });
  render(<ConfirmProvider><AttendancePanel section={teaches} session={null} onChanged={() => {}} /></ConfirmProvider>);
  expect(await screen.findByRole("heading", { name: "1 buổi chưa điểm danh" })).toBeTruthy();
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByRole("link", { name: /Điểm danh/ }).getAttribute("href")).toBe("/classes?id=s1&tab=attendance&session=m1%3AW15");
  fireEvent.click(screen.getByRole("button", { name: /Đã điểm danh/ }));
  expect(screen.getByText(/2 có mặt, 1 không phép/)).toBeTruthy();
  cleanup();
  open({ can_save: false, items: [person(1, { state: "UNEXCUSED", saved: true, absence: away({ unexcused: 1, percent_x10: 53 }) })] });
  expect(within(await row("Sinh viên 1")).getByText("Vắng")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Lưu điểm danh" })).toBeNull();
});

it("keeps what was chosen over the reloaded list and says what saving would write over", async () => {
  let server = sheet();
  open({}, {
    "GET /v1/classes/s1/sessions/m1%3AW15/attendance": () => server,
    "POST /v1/classes/previews": () => ({ status: 409, body: { detail: "Điểm danh vừa được lưu ở nơi khác.", code: "STALE_SHEET" } }),
  });
  fireEvent.click(within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }));
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm danh" }));
  const reload = await screen.findByRole("button", { name: "Tải lại danh sách" });
  server = sheet({ revision: 1, items: [person(1, { state: "UNEXCUSED", saved: true }), person(2, { state: "LATE", minutes_missed: 10, saved: true }), person(3, { state: "PRESENT", saved: true })] });
  fireEvent.click(reload);
  expect((await screen.findByRole("alert")).textContent).toContain("SIM-1002 Sinh viên 2: đang lưu muộn 10 phút, sẽ ghi vắng");
  expect((within(await row("Sinh viên 2")).getByRole("radio", { name: "Vắng" }) as HTMLInputElement).checked).toBe(true);
  expect((within(await row("Sinh viên 1")).getByRole("radio", { name: "Vắng" }) as HTMLInputElement).checked).toBe(true);
});
