import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { SheetLine } from "@/lib/records-api";
import { fakeApi, type Routes } from "../training/test-api";
import { GradeApprovals } from "./GradeApprovals";
import { recordPreview } from "./test-data";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/grades/approvals", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/lib/shell-actor", async original => ({ ...(await original<object>()), useShellActor: () => ({ roles: ["TRAINING_OFFICER"] }), roleGate: () => "allow" }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const line = (no: number, over: Partial<SheetLine> = {}): SheetLine => ({ id: `s${no}`, section_code: `PM-0${no}`, course_name: `Học phần ${no}`, lecturer_name: "Giảng viên thử", term_name: "Học kỳ 1", student_count: 40,
  status: "APPROVED", status_label: "Đã duyệt", submitted_at: "2026-12-20T03:00:00+00:00", approved_at: "2026-12-21T03:00:00+00:00", due_on: null, overdue: false, approver: "HEAD", second_person: false, ...over });
const open = (to_publish: SheetLine[], can_publish = true, routes: Routes = {}) => {
  const api = fakeApi({ "GET /v1/grades/queue": () => ({ to_approve: [], to_publish, changes: [], terms: [], term_id: null, progress: [], can_publish, due_on: null, due_days: 10 }),
    "POST /v1/grades/previews": () => recordPreview(), "POST /v1/grades/previews/pv-1:confirm": () => ({ message: "" }), ...routes });
  render(<ConfirmProvider><GradeApprovals /></ConfirmProvider>);
  return api;
};

it("publishes the chosen classes with one confirmation, without the one this person approved", async () => {
  const api = open([line(1), line(2), line(3), line(4, { second_person: true })]);
  expect((await screen.findByRole("checkbox", { name: "Chọn lớp PM-04" }) as HTMLInputElement).disabled).toBe(true);
  expect(screen.getByText(/bạn đã nhập, gửi hoặc duyệt nên người khác công bố/)).toBeTruthy();
  fireEvent.click(screen.getByRole("checkbox", { name: "Chọn lớp PM-02" }));
  fireEvent.click(screen.getByRole("button", { name: "Công bố 2 lớp đã chọn" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Công bố điểm" }));
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  expect(api.writes()[0].body).toEqual({ action: "grades.publish_many", payload: { section_ids: ["s1", "s3"] } });
});

it("names the class that stops the others, and lets it be left out", async () => {
  const api = open([line(1), line(2)], true, { "POST /v1/grades/previews": () => recordPreview({ can_confirm: false, problems: [{ code: "MARKS_MISSING", ref: "s2", message: "Lớp PM-02: SIM-1002 chưa đủ điểm." }] }) });
  fireEvent.click(await screen.findByRole("button", { name: "Công bố 2 lớp đã chọn" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Lớp PM-02");
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Chọn lớp PM-02" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("button", { name: "Công bố 1 lớp đã chọn" })).toBeTruthy();
  expect(api.writes()).toHaveLength(1);
});

it("offers no boxes to who does not publish, or for a single class", async () => {
  open([line(1), line(2)], false);
  await screen.findByRole("heading", { name: "2 bảng điểm chờ Phòng Đào tạo công bố" });
  expect(screen.queryByRole("checkbox")).toBeNull();
  cleanup();
  open([line(1)]);
  await screen.findByRole("heading", { name: "1 bảng điểm chờ công bố" });
  expect(screen.queryByRole("checkbox")).toBeNull();
});
