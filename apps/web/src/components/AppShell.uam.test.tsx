import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AppShell } from "./AppShell";

// Every feature switched on, so the menu shows what roles allow rather than what a flag hides.
vi.mock("../lib/features", async (original) => ({ ...(await original<typeof import("../lib/features")>()), useNavEnabled: () => () => true }));

let roles: unknown;
beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => new Response(JSON.stringify(String(input).includes("/v1/registration/current")
    // An open registration round, so the student menu offers "Đăng ký học phần" (it hides when none is open).
    ? { student_code: "SIM-SV-01", program: null, limits: null, terms: [{ id: "t1", rounds: [{ id: "r1", kind: "ENROL", is_open: true }] }] }
    : { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic owner", roles })));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

// UAM (owner decisions 2026-12-21): the menu offers each role exactly what the access matrix grants it.
const STAFF = "Hàng đợi hồ sơ", SIMULATOR = "Kiểm tra điều kiện", PRIVACY = "Quyền riêng tư", LEARNING = "Học liệu";
const menu = async () => {
  // Privacy, language, theme and signing out belong to the account, so they open from the account button.
  fireEvent.click(await screen.findByRole("button", { name: /^Tài khoản:/ }));
  return (name: string) => screen.queryAllByRole("link", { name }).length > 0;
};

it.each([
  [["SYSTEM_ADMIN"], { staff: true, simulator: true, privacy: true, learning: true }],
  [["KNOWLEDGE_ADMIN"], { staff: false, simulator: true, privacy: true, learning: false }],
  [["SUPPORT_OFFICER"], { staff: true, simulator: true, privacy: true, learning: false }],
  [["LECTURER"], { staff: false, simulator: true, privacy: true, learning: true }],
  [["STUDENT"], { staff: false, simulator: true, privacy: true, learning: true }],
  [["KNOWLEDGE_CONTRIBUTOR"], { staff: false, simulator: false, privacy: true, learning: false }],
])("menu for %j matches the access matrix", async (accountRoles, expected) => {
  roles = accountRoles;
  render(<AppShell activeNav="chat"><p>page</p></AppShell>);
  const has = await menu();
  expect({ staff: has(STAFF), simulator: has(SIMULATOR), privacy: has(PRIVACY), learning: has(LEARNING) }).toEqual(expected);
});

// Training office module (docs/TIMETABLE_BUSINESS_PLAN_20261221.md sections 2.2-2.3): the whole operational menu of each
// role, so a new role gets what the UAM grants it and nothing else (chat.ask, room.view, announcement.read, privacy for
// everyone; learning.catalog for the training office; schedule.view and policy.simulate are not theirs).
const NAV = ["Học liệu", "Trợ lý học vụ", "Phòng Đào tạo", "Phê duyệt kế hoạch", "Phân công giảng dạy", "Đăng ký học phần",
  "Thêm tài liệu", "Nguồn tự động", "Dịch vụ học vụ", "Hồ sơ của tôi", "Lịch học", "Lịch dạy", "Phòng học", "Hàng đợi hồ sơ",
  "Thông báo của tôi", "Thông báo nhà trường", "Soạn thông báo", "Kiểm tra điều kiện", "Tổng quan vận hành",
  "Nguồn tài liệu", "Quyền riêng tư", "Lớp của tôi", "Lớp học phần", "Kết quả học tập", "Duyệt điểm", "Hồ sơ sinh viên", "Thông tin cá nhân"];
const EVERYONE = ["Trợ lý học vụ", "Thông tin cá nhân", "Phòng học", "Thông báo của tôi", "Thông báo nhà trường", "Quyền riêng tư"];

it.each([
  [["TRAINING_OFFICER"], ["Học liệu", "Phòng Đào tạo", "Lớp học phần", "Duyệt điểm", "Hồ sơ sinh viên", ...EVERYONE]],
  [["ACADEMIC_BOARD"], ["Phê duyệt kế hoạch", ...EVERYONE]],
  [["LECTURER", "DEPARTMENT_HEAD"], ["Học liệu", "Lớp của tôi", "Duyệt điểm", "Phân công giảng dạy", "Lịch dạy", "Soạn thông báo", "Kiểm tra điều kiện", ...EVERYONE]],
  [["LECTURER"], ["Học liệu", "Lớp của tôi", "Lịch dạy", "Soạn thông báo", "Kiểm tra điều kiện", ...EVERYONE]],
  [["STUDENT"], ["Học liệu", "Lớp của tôi", "Kết quả học tập", "Đăng ký học phần", "Dịch vụ học vụ", "Hồ sơ của tôi", "Lịch học", "Kiểm tra điều kiện", ...EVERYONE]],
  [["SUPPORT_OFFICER"], ["Hàng đợi hồ sơ", "Hồ sơ sinh viên", "Soạn thông báo", "Kiểm tra điều kiện", ...EVERYONE]],
  // The administrator of the servers has no page of attendance or marks (plan ACADEMIC_RECORDS_PLAN_20261224, section 4.1).
  [["SYSTEM_ADMIN"], ["Học liệu", "Phòng Đào tạo", "Phê duyệt kế hoạch", "Phân công giảng dạy", "Thêm tài liệu", "Nguồn tự động",
    "Dịch vụ học vụ", "Hàng đợi hồ sơ", "Soạn thông báo", "Kiểm tra điều kiện", "Tổng quan vận hành", "Nguồn tài liệu", ...EVERYONE]],
  [["KNOWLEDGE_ADMIN"], ["Thêm tài liệu", "Nguồn tự động", "Soạn thông báo", "Kiểm tra điều kiện", "Tổng quan vận hành",
    "Nguồn tài liệu", ...EVERYONE]],
])("whole menu for %j", async (accountRoles, expected) => {
  roles = accountRoles;
  render(<AppShell activeNav="chat"><p>page</p></AppShell>);
  const has = await menu();
  await waitFor(() => expect(NAV.filter(has).sort()).toEqual([...expected].sort()));
});

it("offers course registration to a student only while a round is open", async () => {
  roles = ["STUDENT"];
  vi.mocked(globalThis.fetch).mockImplementation(async (input) => new Response(JSON.stringify(String(input).includes("/v1/registration/current")
    ? { student_code: "SIM-SV-01", program: null, limits: null, terms: [{ id: "t1", rounds: [{ id: "r1", kind: "ENROL", is_open: false, closed_at: "2026-12-13T17:00:00+00:00" }] }] }
    : { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic owner", roles })));
  render(<AppShell activeNav="chat"><p>page</p></AppShell>);
  const has = await menu();
  await waitFor(() => expect(vi.mocked(globalThis.fetch).mock.calls.some(([url]) => String(url).includes("/v1/registration/current"))).toBe(true));
  expect(has("Đăng ký học phần")).toBe(false);
  cleanup();
  render(<AppShell activeNav="registration"><p>page</p></AppShell>);
  const onPage = await menu();
  expect(onPage("Đăng ký học phần")).toBe(true);
});

it("names the space of the training office and of the academic board", async () => {
  roles = ["TRAINING_OFFICER"];
  render(<AppShell activeNav="training"><p>page</p></AppShell>);
  expect((await screen.findByRole("button", { name: /^Tài khoản:/ })).textContent).toContain("Cán bộ Phòng Đào tạo");
  expect(document.title).toBe("Phòng Đào tạo · Campus 24/7");
  cleanup();
  roles = ["ACADEMIC_BOARD"];
  render(<AppShell activeNav="trainingApprovals"><p>page</p></AppShell>);
  expect((await screen.findByRole("button", { name: /^Tài khoản:/ })).textContent).toContain("Ban Giám hiệu");
});
