import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ShellActorContext } from "@/lib/shell-actor";
import { fakeApi, type Routes } from "../training/test-api";
import { recordPreview } from "../records/test-data";
import { AccountsPanel } from "./AccountsPanel";

let on = true;
vi.mock("@/lib/features", async original => ({ ...(await original<typeof import("@/lib/features")>()), useFeature: () => on }));
beforeEach(() => { on = true; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const row = { subject_id: "s1", display_name: "Nguyễn Văn A", username: "sv.a", roles: ["STUDENT"], code: "SIM-1", source: "directory", locked: false, lock_reason: null, lockable: true, editable: true, can_reset: true };
const detail = (over = {}) => ({ subject_id: "s1", username: "sv.a", display_name: "Nguyễn Văn A", roles: ["STUDENT"], code: "SIM-1", class_code: "66PM1", program_code: "", cohort: "K66", department_code: null, source: "directory",
  heads_department: false, birth_date: null, editable: true, can_reset: true, has_contact: false, must_change: false, temp_expires_at: null, password_changed_at: null,
  roles_allowed: { STUDENT: "Sinh viên", LECTURER: "Giảng viên", TRAINING_OFFICER: "Phòng Đào tạo" }, departments: { CNPM: "Công nghệ phần mềm" }, ...over });
const made = { message: "", subject_id: "s1", accounts: [{ username: "sv.a", display_name: "Nguyễn Văn A", code: "SIM-1", temporary_password: "tam-Kx7-9qPz", expires_at: "2026-12-31T00:00:00+00:00" }] };
const open = (roles: string[], routes: Routes = {}) => {
  const api = fakeApi({ "GET /v1/admin/accounts(\\?.*)?": () => ({ items: [row], total: 1, roles: ["STUDENT"], note: "" }), "GET /v1/admin/accounts/s1": () => detail(),
    "POST /v1/admin/accounts/previews": () => recordPreview(), "POST /v1/admin/accounts/previews/pv-1:confirm": () => made, ...routes });
  render(<ShellActorContext.Provider value={{ loaded: true, roles }}><ConfirmProvider><AccountsPanel /></ConfirmProvider></ShellActorContext.Provider>);
  return api;
};
const agree = async (name: string) => fireEvent.click(within((await screen.findByRole("button", { name: "Quay lại" })).closest<HTMLElement>("[role=dialog]")!).getByRole("button", { name }));

it("a new temporary password needs a reason, is shown once and is gone after closing", async () => {
  const api = open(["SYSTEM_ADMIN"]);
  fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cấp mật khẩu tạm" }));
  const form = screen.getByRole("form", { name: "Cấp mật khẩu tạm" });
  fireEvent.submit(form);
  expect(api.writes()).toHaveLength(0);
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Sinh viên quên mật khẩu" } });
  fireEvent.submit(form);
  await agree("Cấp mật khẩu tạm");
  const once = await screen.findByTestId("temporary-passwords");
  expect(once.textContent).toContain("tam-Kx7-9qPz");
  expect(api.writes()[0].body).toEqual({ action: "account.reset_password", payload: { subject_id: "s1", reason: "Sinh viên quên mật khẩu" } });
  fireEvent.keyDown(once, { key: "Escape" }); // not closed by accident: the list cannot be read again
  expect(screen.queryByTestId("temporary-passwords")).toBeTruthy();
  fireEvent.click(within(once).getByRole("button", { name: "Đã lưu, đóng" }));
  await waitFor(() => expect(screen.queryByTestId("temporary-passwords")).toBeNull());
  expect(document.body.textContent).not.toContain("tam-Kx7-9qPz");
});

it("gives an officer the office whose cases they see, and takes it away with the role", async () => {
  const offices = { MOT_CUA: "Bộ phận Một cửa", TAI_CHINH: "Phòng Tài chính - Kế toán" };
  const api = open(["SYSTEM_ADMIN"], { "GET /v1/admin/accounts/s1": () => detail({ roles: ["SUPPORT_OFFICER"], class_code: null, program_code: null, cohort: null, service_unit: "TAI_CHINH", service_units: offices,
    roles_allowed: { STUDENT: "Sinh viên", SUPPORT_OFFICER: "Cán bộ Một cửa", TRAINING_OFFICER: "Phòng Đào tạo" } }) });
  fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
  const office = await screen.findByLabelText(/Đơn vị xử lý hồ sơ/);
  expect((office as HTMLSelectElement).value).toBe("TAI_CHINH");
  expect(within(office).getByRole("option", { name: "Bộ phận Một cửa (thấy mọi hồ sơ)" })).toBeTruthy();
  const form = screen.getByRole("form", { name: "Sửa tài khoản" });
  fireEvent.change(within(form).getByLabelText("Vai trò"), { target: { value: "TRAINING_OFFICER" } });
  expect(screen.queryByLabelText(/Đơn vị xử lý hồ sơ/)).toBeNull();
  fireEvent.submit(form);
  await waitFor(() => expect(api.writes()).toHaveLength(1));
  expect(api.writes()[0].body).toEqual({ action: "account.update", payload: { subject_id: "s1", role: "TRAINING_OFFICER", service_unit: "" } });
});

it("takes the second step off for somebody who lost the phone, with a reason", async () => {
  const api = open(["SYSTEM_ADMIN"], { "GET /v1/admin/accounts/s1": () => detail({ second_step: true }), "POST /v1/admin/accounts/previews/pv-1:confirm": () => ({ message: "", subject_id: "s1" }) });
  fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Gỡ xác thực hai bước" }));
  const form = screen.getByRole("form", { name: "Gỡ xác thực hai bước" });
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Mất điện thoại, đã gặp trực tiếp" } });
  fireEvent.submit(form);
  await agree("Gỡ xác thực hai bước");
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(api.writes()[0].body).toEqual({ action: "account.reset_second_step", payload: { subject_id: "s1", reason: "Mất điện thoại, đã gặp trực tiếp" } });
});

it("says how to go on when the only answer with the password was lost", async () => {
  open(["SYSTEM_ADMIN"], { "POST /v1/admin/accounts/previews/pv-1:confirm": () => ({ message: "", replayed: true }) });
  fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cấp mật khẩu tạm" }));
  const form = screen.getByRole("form", { name: "Cấp mật khẩu tạm" });
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Sinh viên quên mật khẩu" } });
  fireEvent.submit(form);
  await agree("Cấp mật khẩu tạm");
  expect(await screen.findByText(/mật khẩu tạm chỉ hiện một lần và lần đó đã mất kết nối/)).toBeTruthy();
});

it("a lecturer is made with a department and a staff code, without the fields of a student", async () => {
  const api = open(["SYSTEM_ADMIN"]);
  fireEvent.click(await screen.findByRole("button", { name: "Tạo tài khoản" }));
  const form = await screen.findByRole("form", { name: "Tạo tài khoản" }), field = (name: RegExp) => within(form).getByLabelText(name);
  fireEvent.change(field(/^Lớp/), { target: { value: "66PM1" } });
  fireEvent.change(field(/^Vai trò/), { target: { value: "LECTURER" } });
  expect(within(form).queryByLabelText(/^Mã sinh viên/)).toBeNull();
  for (const [name, value] of [[/^Họ và tên/, "Trần Thị B"], [/^Tên đăng nhập/, "gv.b"], [/^Mã cán bộ/, "CB-9"], [/^Bộ môn/, "CNPM"]] as const) fireEvent.change(field(name), { target: { value } });
  fireEvent.click(field(/^Là trưởng bộ môn/));
  fireEvent.submit(form);
  await waitFor(() => expect(api.writes()[0].body).toEqual({ action: "account.create", payload: { username: "gv.b", role: "LECTURER", display_name: "Trần Thị B", staff_code: "CB-9", department_code: "CNPM", heads_department: true } }));
});

it.each([[["KNOWLEDGE_ADMIN"], true], [["SYSTEM_ADMIN"], false]])("offers none of this to %j with the switch %s", async (roles, switchedOn) => {
  on = switchedOn;
  open(roles);
  expect(await screen.findByRole("rowheader", { name: "Nguyễn Văn A" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Tạo tài khoản" })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Sửa/ })).toBeNull();
});

it("cannot be closed while the write is in flight: its answer carries the only copy of the password", async () => {
  const api = open(["SYSTEM_ADMIN"]);
  const answer = api.spy.getMockImplementation()!;
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  api.spy.mockImplementation(async (input, init) => { if (String(input).endsWith(":confirm")) await held; return answer(input, init); });
  fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cấp mật khẩu tạm" }));
  const form = screen.getByRole("form", { name: "Cấp mật khẩu tạm" });
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Sinh viên quên mật khẩu" } });
  fireEvent.submit(form);
  await agree("Cấp mật khẩu tạm");
  await waitFor(() => expect((within(form).getByRole("button", { name: "Đóng" }) as HTMLButtonElement).disabled).toBe(true));
  screen.getAllByRole("button", { name: "Đóng" }).forEach(button => fireEvent.click(button)); // the one of the other form does nothing either
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeTruthy();
  release();
  expect(await screen.findByTestId("temporary-passwords")).toBeTruthy();
});

it("keeps the buttons that add accounts when a search finds nobody", async () => {
  const api = open(["SYSTEM_ADMIN"], { "GET /v1/admin/accounts(\\?.*)?": (_, path) => path.includes("q=") ? { items: [], total: 0, roles: ["STUDENT"], note: "" } : { items: [row], total: 1, roles: ["STUDENT"], note: "" } });
  await screen.findByRole("button", { name: "Tạo tài khoản" });
  fireEvent.change(screen.getByLabelText("Tìm tài khoản"), { target: { value: "khong co ai" } });
  expect(await screen.findByText("Không có tài khoản nào khớp.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Tạo từ tệp Excel" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
  expect(await screen.findByRole("form", { name: "Tạo tài khoản" })).toBeTruthy();
  expect(api.calls.some(c => c.path === "/v1/admin/accounts/s1")).toBe(true);
});
