import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ShellActorContext } from "@/lib/shell-actor";
import { fakeApi, type Routes } from "../training/test-api";

let on = true;
let actor: { loaded: boolean; roles: string[]; mustChangePassword?: boolean };
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/account", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/lib/features", async original => ({ ...(await original<typeof import("@/lib/features")>()), useFeature: () => on, useFeaturesLoaded: () => true }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <ShellActorContext.Provider value={actor}>{children}</ShellActorContext.Provider> }));
import { AccountPageBody } from "./AccountPage";

const profile = (over: Record<string, unknown> = {}) => ({
  display_name: "Sinh viên thử", roles: ["STUDENT"], code: "SIM-1001", code_label: "Mã sinh viên", birth_date: "2006-09-23", place: [{ key: "class_code", label: "Lớp", value: "66PM1" }],
  heads_department: false, contact: { personal_email: "a@example.invalid", phone: "", address: "" }, emergency: { emergency_name: "", emergency_phone: "", emergency_relation: "" },
  relations: ["Bố", "Mẹ"], revision: 3, updated_at: null, username: "student", password: { changeable: true, why: "", rules: ["Ít nhất 8 ký tự"], changed_at: null, must_change: false }, ...over,
});
const SESSIONS = { items: [{ id: "s1", device: "Chrome trên Windows", network: "loopback", created_at: "2026-12-24T01:00:00+00:00", expires_at: "", current: true },
  { id: "s2", device: "Safari trên iPhone", network: "10.1.2.0/24", created_at: "2026-12-20T01:00:00+00:00", expires_at: "", current: false }] };
const open = (routes: Routes = {}) => {
  const api = fakeApi({ "GET /v1/account/profile": () => profile(), "GET /v1/account/sessions": () => SESSIONS,
    "GET /v1/account/second-step": () => ({ on: false, since: null, recovery_left: 0, required: false }), ...routes });
  render(<ConfirmProvider><AccountPageBody /></ConfirmProvider>);
  return api;
};
beforeEach(() => { on = true; actor = { loaded: true, roles: ["STUDENT"] }; vi.stubGlobal("BroadcastChannel", undefined); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("shows the student code first and sends only the contact detail that changed", async () => {
  const api = open({ "PATCH /v1/account/profile": () => profile({ revision: 4, contact: { personal_email: "a@example.invalid", phone: "0900000000", address: "" } }) });
  expect(await screen.findByText("SIM-1001")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Sửa Thông tin liên hệ" }));
  fireEvent.change(screen.getByLabelText("Số điện thoại"), { target: { value: " 0900000000 " } });
  fireEvent.submit(screen.getByRole("form", { name: "Thông tin liên hệ" }));
  await screen.findByText("0900000000");
  expect(api.writes()[0].body).toEqual({ revision: 3, changes: { phone: "0900000000" } });
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Sửa Thông tin liên hệ" })); // the form is gone, focus is not
});

it("checks that the two new passwords are the same, and shows the answer of the server", async () => {
  const api = open({ "POST /v1/account/password": () => ({ status: 422, body: { detail: "Mật khẩu hiện tại không đúng.", code: "WRONG_PASSWORD" } }) });
  fireEvent.click(await screen.findByRole("button", { name: "Đổi mật khẩu" }));
  const form = screen.getByRole("form", { name: "Đổi mật khẩu" }), field = (name: string) => form.querySelector<HTMLInputElement>(`input[name=${name}]`)!;
  for (const [name, value] of [["current", "mat-khau-cu"], ["next", "mat-khau-moi-1"], ["again", "mat-khau-moi-2"]]) fireEvent.change(field(name), { target: { value } });
  fireEvent.submit(form);
  expect(within(form).getByRole("alert")).toBeTruthy();
  expect(document.activeElement).toBe(field("again"));
  expect(api.writes()).toHaveLength(0);
  fireEvent.change(field("again"), { target: { value: "mat-khau-moi-1" } });
  fireEvent.submit(form);
  await waitFor(() => expect(within(form).getByRole("alert").textContent).toBe("Mật khẩu hiện tại không đúng."));
  expect(api.writes()[0].body).toEqual({ current: "mat-khau-cu", new: "mat-khau-moi-1" });
});

it("signs the other devices out after asking, never the one in hand", async () => {
  const api = open({ "POST /v1/account/sessions:sign-out-others": () => ({ closed: 1 }) });
  const here = (await screen.findByText("Chrome trên Windows")).closest("li")!;
  expect(within(here).queryByRole("button")).toBeNull();
  expect(here.textContent).toContain("từ chính máy chủ");
  expect(document.body.textContent).not.toContain("loopback");
  expect(screen.getAllByText("Safari trên iPhone")[0].closest("li")!.textContent).toContain("mạng 10.1.2.0/24");
  const others = screen.getAllByRole("button").find(b => b.getAttribute("data-tone") === "danger" && !b.closest("li"))!;
  fireEvent.click(others);
  expect(api.writes()).toHaveLength(0);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: others.textContent! }));
  await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/account/sessions:sign-out-others"]));
});

it("asks before it signs one other device out", async () => {
  const api = open();
  const row = (await screen.findAllByText("Safari trên iPhone"))[0].closest("li")!;
  fireEvent.click(within(row).getByRole("button", { name: /^Đăng xuất/ }));
  const dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("Đăng xuất khỏi Safari trên iPhone?");
  expect(api.writes()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "Đăng xuất" }));
  await waitFor(() => expect(api.writes()).toHaveLength(1));
});

it.each([true, false])("with a temporary password there is only the change of it (page switched on: %s)", async switchedOn => {
  on = switchedOn; actor = { loaded: true, roles: ["STUDENT"], mustChangePassword: true };
  const api = open();
  expect(await screen.findByRole("form", { name: "Đổi mật khẩu" })).toBeTruthy();
  expect(screen.queryByText("Thông tin liên hệ")).toBeNull();
  expect(api.calls.filter(c => c.path.includes("sessions"))).toHaveLength(0);
});

it("says the page is off while its switch is off", async () => {
  on = false;
  const api = open();
  expect(screen.queryByRole("form")).toBeNull();
  expect(api.calls).toHaveLength(0);
});

it("keeps the other form and what was typed in it when one group is saved, then sends the new revision", async () => {
  let revision = 3;
  const api = open({ "PATCH /v1/account/profile": () => profile({ revision: ++revision }) });
  fireEvent.click(await screen.findByRole("button", { name: "Sửa Liên hệ khẩn cấp" }));
  fireEvent.change(screen.getByLabelText("Họ tên người liên hệ"), { target: { value: "Người thân" } });
  fireEvent.click(screen.getByRole("button", { name: "Sửa Thông tin liên hệ" }));
  fireEvent.change(screen.getByLabelText("Số điện thoại"), { target: { value: "0900000000" } });
  fireEvent.submit(screen.getByRole("form", { name: "Thông tin liên hệ" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Thông tin liên hệ" })).toBeNull());
  expect((screen.getByLabelText("Họ tên người liên hệ") as HTMLInputElement).value).toBe("Người thân");
  fireEvent.submit(screen.getByRole("form", { name: "Liên hệ khẩn cấp" }));
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(api.writes()[1].body).toEqual({ revision: 4, changes: { emergency_name: "Người thân" } });
});

it("marks the field the server refuses, ties the message to it and puts the cursor there", async () => {
  open({ "PATCH /v1/account/profile": () => ({ status: 422, body: { detail: "Số điện thoại: không đúng dạng.", code: "INVALID" } }) });
  fireEvent.click(await screen.findByRole("button", { name: "Sửa Thông tin liên hệ" }));
  const phone = screen.getByLabelText("Số điện thoại") as HTMLInputElement;
  fireEvent.change(phone, { target: { value: "abc" } });
  fireEvent.submit(screen.getByRole("form", { name: "Thông tin liên hệ" }));
  const message = await screen.findByRole("alert");
  expect(phone.getAttribute("aria-invalid")).toBe("true");
  expect(phone.getAttribute("aria-describedby")).toBe(message.id);
  expect(document.activeElement).toBe(phone);
});

it("goes on from a save whose answer never came", async () => {
  let now = profile(), lost = true;
  const api = open({ "GET /v1/account/profile": () => now, "PATCH /v1/account/profile": () => { if (lost) { lost = false; throw new TypeError("Failed to fetch"); } return now; } });
  fireEvent.click(await screen.findByRole("button", { name: "Sửa Thông tin liên hệ" }));
  const form = () => screen.getByRole("form", { name: "Thông tin liên hệ" });
  fireEvent.change(screen.getByLabelText("Số điện thoại"), { target: { value: "0900000000" } });
  fireEvent.submit(form());
  await screen.findByRole("alert");
  now = profile({ revision: 4, contact: { personal_email: "a@example.invalid", phone: "0900000000", address: "" } });
  fireEvent.change(screen.getByLabelText("Địa chỉ"), { target: { value: "Số 1" } });
  fireEvent.submit(form());
  await waitFor(() => expect(screen.queryByRole("form", { name: "Thông tin liên hệ" })).toBeNull());
  expect(api.writes().map(call => call.body)).toEqual([{ revision: 3, changes: { phone: "0900000000" } }, { revision: 3, changes: { phone: "0900000000" } }, { revision: 4, changes: { address: "Số 1" } }]);
});

it("takes what was saved elsewhere into the boxes not touched, and keeps the words typed here", async () => {
  let now = profile();
  const api = open({ "GET /v1/account/profile": () => now, "PATCH /v1/account/profile": body => body?.revision === now.revision ? { ...now, revision: 9 } : { status: 409, body: { code: "STALE_PROFILE", detail: "Thông tin vừa được sửa ở nơi khác." } } });
  fireEvent.click(await screen.findByRole("button", { name: "Sửa Thông tin liên hệ" }));
  fireEvent.change(screen.getByLabelText("Địa chỉ"), { target: { value: "Số 1" } });
  now = profile({ revision: 4, contact: { personal_email: "a@example.invalid", phone: "0911111111", address: "" } });
  fireEvent.submit(screen.getByRole("form", { name: "Thông tin liên hệ" }));
  fireEvent.click(await screen.findByRole("button", { name: "Tải lại" }));
  await waitFor(() => expect(screen.getByLabelText("Số điện thoại")).toHaveValue("0911111111"));
  expect(screen.getByLabelText("Địa chỉ")).toHaveValue("Số 1");
  fireEvent.submit(screen.getByRole("form", { name: "Thông tin liên hệ" }));
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(api.writes()[1].body).toEqual({ revision: 4, changes: { address: "Số 1" } });
});

it("puts the old words back after a save that was never answered, instead of closing the form over the new ones", async () => {
  let now = profile(), lost = true;
  const api = open({ "GET /v1/account/profile": () => now, "PATCH /v1/account/profile": body => { if (lost) { lost = false; throw new TypeError("Failed to fetch"); } const phone = (body!.changes as { phone: string }).phone; now = profile({ revision: phone ? 4 : 5, contact: { ...profile().contact, phone } }); return now; } });
  fireEvent.click(await screen.findByRole("button", { name: "Sửa Thông tin liên hệ" }));
  const form = () => screen.getByRole("form", { name: "Thông tin liên hệ" });
  fireEvent.change(screen.getByLabelText("Số điện thoại"), { target: { value: "0900000000" } });
  fireEvent.submit(form());
  await screen.findByRole("alert");
  fireEvent.change(screen.getByLabelText("Số điện thoại"), { target: { value: "" } });
  fireEvent.submit(form());
  await waitFor(() => expect(screen.queryByRole("form", { name: "Thông tin liên hệ" })).toBeNull());
  expect(api.writes().at(-1)!.body).toEqual({ revision: 4, changes: { phone: "" } });
  expect(now.contact.phone).toBe("");
});
