import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { fakeApi, type Routes } from "../training/test-api";
import { MarkSheet } from "./MarkSheet";
import { away, change, markSheet, recordPreview } from "./test-data";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/classes", useSearchParams: () => new URLSearchParams() }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const open = async (sheet = markSheet(), routes: Routes = {}) => {
  const api = fakeApi({ "GET /v1/grades/sections/s1": () => sheet, "POST /v1/grades/previews": () => recordPreview(), "POST /v1/grades/previews/pv-1:confirm": () => ({ message: "" }), ...routes });
  render(<ConfirmProvider><MarkSheet sectionId="s1" /></ConfirmProvider>);
  await screen.findByRole("heading", { name: "Bảng điểm" });
  return api;
};
const cell = (component: string, no: number) => screen.getByRole("textbox", { name: `${component}, SIM-${1000 + no} Sinh viên ${no}` }) as HTMLInputElement;
const payload = (api: Awaited<ReturnType<typeof open>>) => api.writes()[0].body!.payload;

it("sends only the cells that changed, with the version they were read from", async () => {
  const api = await open();
  expect(cell("Điểm quá trình", 1).value).toBe("8,0");
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value: "7.5" } });
  fireEvent.change(cell("Điểm quá trình", 1), { target: { value: "8.0" } }); // the same mark, typed another way
  expect(screen.getByText("1 chỗ chưa lưu")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(payload(api)).toEqual({ section_id: "s1", revision: 4, marks: [{ enrolment_id: "e2", component_key: "qt", value: "7.5" }], standings: [] });
});

it("goes down the column with Enter and fills it from a pasted one", async () => {
  await open();
  cell("Thi cuối kỳ", 1).focus();
  fireEvent.keyDown(cell("Thi cuối kỳ", 1), { key: "Enter" });
  expect(document.activeElement).toBe(cell("Thi cuối kỳ", 2));
  fireEvent.keyDown(cell("Thi cuối kỳ", 2), { key: "Enter", shiftKey: true });
  expect(document.activeElement).toBe(cell("Thi cuối kỳ", 1));
  fireEvent.paste(cell("Điểm quá trình", 2), { clipboardData: { getData: () => "7,5\t6\r\n9\t8,5\r\n10\t10\r\n" } });
  expect([cell("Điểm quá trình", 2).value, cell("Thi cuối kỳ", 2).value, cell("Điểm quá trình", 3).value, cell("Thi cuối kỳ", 3).value]).toEqual(["7,5", "6", "9", "8,5"]);
  expect(screen.getByText(/Đã dán 4 điểm từ dòng 2; 2 ô nằm ngoài bảng/)).toBeTruthy();
});

it.each(["11", "10,5", "8,5,5", "-1", "tám"])("does not send %s", async value => {
  const api = await open();
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value } });
  expect(cell("Điểm quá trình", 2).getAttribute("aria-invalid")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  expect(screen.getByRole("group", { name: "Lưu và gửi bảng điểm" }).textContent).toMatch(/1 ô chưa đúng/); // next to the button, not under a long table
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value: "8,5" } });
  expect(screen.queryByText(/ô chưa đúng/)).toBeNull();
  expect(api.writes()).toHaveLength(0);
});

it("puts what stops the sheet from being handed in next to the student it is about", async () => {
  await open(markSheet(), { "POST /v1/grades/previews": () => recordPreview({ preview_id: "pv-1", can_confirm: false, problems: [{ code: "MARK_MISSING", ref: "e3", component_key: "thi", message: "SIM-1003 chưa có điểm thi cuối kỳ." }] }) });
  fireEvent.click(screen.getByRole("button", { name: "Gửi duyệt" }));
  const third = (await screen.findByRole("rowheader", { name: /Sinh viên 3/ }));
  await waitFor(() => expect(third.textContent).toContain("chưa có điểm thi cuối kỳ"));
  expect(cell("Thi cuối kỳ", 3).getAttribute("aria-invalid")).toBe("true");
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("asks for a decision about a student above the limit of absence", async () => {
  const api = await open(markSheet({ items: markSheet().items.map(item => item.no === 2 ? { ...item, absence: away({ level: 3, percent_x10: 266 }) } : item.no === 1 ? { ...item, absence: away() } : item) }));
  const standing = screen.getByRole("combobox", { name: /SIM-1002/ }) as HTMLSelectElement;
  expect([...standing.options].map(o => o.value)).toContain("ABSENCE_F");
  expect([...(screen.getByRole("combobox", { name: /SIM-1001/ }) as HTMLSelectElement).options].map(o => o.value)).not.toContain("ABSENCE_F");
  expect([...(screen.getByRole("combobox", { name: /SIM-1003/ }) as HTMLSelectElement).options].map(o => o.value)).toContain("ABSENCE_F"); // attendance is not kept here: the lecturer knows
  fireEvent.change(screen.getByLabelText(/ghi lý do không áp dụng/), { target: { value: "Có xác nhận của bệnh viện" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(payload(api)).toMatchObject({ marks: [], standings: [{ enrolment_id: "e2", standing: "NORMAL", waiver: "Có xác nhận của bệnh viện" }] }));
});

it("sends a sheet back only with a reason, and shows nothing to type to who decides", async () => {
  const api = await open(markSheet({ status: "SUBMITTED", submitted_at: "2026-12-23T03:00:00+00:00", can: { edit: false, submit: false, decide: true } }));
  expect(screen.queryByRole("textbox", { name: /Điểm quá trình/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Trả lại để sửa" }));
  fireEvent.click(screen.getByRole("button", { name: "Trả lại bảng điểm" }));
  expect(api.writes()).toHaveLength(0);
  fireEvent.change(screen.getByLabelText(/Lý do trả lại/), { target: { value: "Thiếu điểm của hai sinh viên" } });
  fireEvent.click(screen.getByRole("button", { name: "Trả lại bảng điểm" }));
  await waitFor(() => expect(api.writes()[0].body).toEqual({ action: "grades.return", payload: { section_id: "s1", reason: "Thiếu điểm của hai sinh viên" } }));
});

it("takes an average with many digits, as a spreadsheet copies it", async () => {
  const api = await open();
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value: "7,333333333333333" } });
  expect(cell("Điểm quá trình", 2).getAttribute("aria-invalid")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(payload(api)).toMatchObject({ marks: [{ enrolment_id: "e2", component_key: "qt", value: "7,333333333333333" }] }));
});

it("tells the lecturer what became of each correction and takes back the one nobody answered", async () => {
  const published = markSheet({ status: "PUBLISHED", published_at: "2026-12-20T03:00:00+00:00", can: { edit: false, submit: false, propose_change: true },
    changes: [change({ can_withdraw: true }), change({ id: "x2", student_code: "SIM-1002", display_name: "Sinh viên 2", status: "REJECTED", status_label: "Không chấp nhận", note: "Bài chấm đúng thang điểm" })] });
  const api = await open(published);
  const panel = screen.getByRole("region", { name: "Đề nghị sửa điểm" });
  expect(panel.textContent).toContain("7,6 (B) thành 8,5 (A)");
  expect(panel.textContent).toContain("Bài chấm đúng thang điểm");
  expect(within(panel).getAllByRole("button")).toHaveLength(1);
  fireEvent.click(within(panel).getByRole("button", { name: /^Rút đề nghị/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rút đề nghị" }));
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(api.writes()[0].body).toEqual({ action: "grades.change_withdraw", payload: { id: "x1" } });
});

it("shows the office how far the sheet is, not the marks, until it is handed in", async () => {
  await open(markSheet({ marks_visible: false, complete: 2, can: { edit: false, submit: false } }));
  expect(screen.getByRole("heading", { name: "2/3 sinh viên đã đủ điểm" })).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
});

it("after a reload says which typed cells would write over a mark saved elsewhere", async () => {
  let server = markSheet();
  await open(server, {
    "GET /v1/grades/sections/s1": () => server,
    "POST /v1/grades/previews": () => ({ status: 409, body: { detail: "Bảng điểm vừa được lưu ở nơi khác.", code: "STALE_SHEET" } }),
  });
  fireEvent.change(cell("Điểm quá trình", 1), { target: { value: "9,9" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  const reload = await screen.findByRole("button", { name: "Tải lại bảng điểm, giữ chỗ đang sửa" });
  server = markSheet({ revision: 5, items: server.items.map(item => item.no === 1 ? { ...item, marks: { ...item.marks, qt: 61 } } : item) });
  fireEvent.click(reload);
  expect((await screen.findByRole("alert")).textContent).toContain("SIM-1001, Điểm quá trình: 6,1 → 9,9");
  expect(cell("Điểm quá trình", 1).value).toBe("9,9");
  expect(screen.getByText("đang lưu 6,1")).toBeTruthy();
});

it("takes no other mark while it is being saved", async () => {
  const api = await open();
  const answer = api.spy.getMockImplementation()!;
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  api.spy.mockImplementation(async (input, init) => { if (String(input).includes(":confirm")) await held; return answer(input, init); });
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value: "7,5" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(cell("Điểm quá trình", 1).readOnly && cell("Điểm quá trình", 2).readOnly).toBe(true));
  release();
  await screen.findByText("Đã lưu mọi điểm");
  expect(cell("Điểm quá trình", 1).readOnly).toBe(false);
});

it("keeps the typed values until the saved sheet has arrived", async () => {
  const api = await open();
  const answer = api.spy.getMockImplementation()!;
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  api.spy.mockImplementation(async (input, init) => { if ((init?.method ?? "GET") === "GET") await held; return answer(input, init); });
  fireEvent.change(cell("Điểm quá trình", 2), { target: { value: "7,5" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm" }));
  await screen.findByText("Đang tải lại…");
  expect(cell("Điểm quá trình", 2).value).toBe("7,5");
  expect((screen.getByRole("button", { name: "Lưu điểm" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole("button", { name: "Gửi duyệt" })).toBeNull();
  release();
  expect(await screen.findByText("Đã lưu mọi điểm")).toBeTruthy();
});

it("gives focus back to the button of a write that was taken back, also where disabling it dropped the focus", async () => {
  await open();
  const submit = screen.getByRole("button", { name: "Gửi duyệt" });
  submit.focus();
  fireEvent.click(submit);
  submit.blur(); // what a browser does to a button that becomes disabled; jsdom does not
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Quay lại" }));
  await waitFor(() => expect(document.activeElement).toBe(submit));
});
