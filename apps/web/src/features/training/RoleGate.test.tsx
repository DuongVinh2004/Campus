import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RoleGate } from "@/components/Forbidden";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ShellActorContext } from "@/lib/shell-actor";
import { WeekSchedule } from "../schedule/WeekSchedule";
import { TeachingAssignments } from "./TeachingAssignments";
import { TrainingApprovals } from "./TrainingApprovals";
import { TrainingOffice } from "./TrainingOffice";
import { fakeApi, year } from "./test-api";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const as = (node: React.ReactNode, roles: string[], loaded = true) =>
  <ShellActorContext.Provider value={{ loaded, roles }}><ConfirmProvider>{node}</ConfirmProvider></ShellActorContext.Provider>;

describe("/training is the training office's own workspace", () => {
  it.each(["DEPARTMENT_HEAD", "STUDENT", "ACADEMIC_BOARD"])("tells a %s so instead of nine tabs the API refuses", (role) => {
    const api = fakeApi({});
    render(as(<TrainingOffice />, [role]));
    expect(screen.getByRole("alert").textContent).toContain("Phòng Đào tạo");
    expect(screen.queryByRole("tab")).toBeNull();
    expect(api.calls).toEqual([]);
  });
});

it("leaves the answer to the API when the roles could not be read", () => {
  render(as(<RoleGate roles={["STUDENT"]} who="sinh viên"><p>Trang</p></RoleGate>, []));
  expect(screen.getByText("Trang")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

describe("a training office officer opens pages that are not theirs", () => {
  it("/training/approvals says so without asking for the queue", async () => {
    const api = fakeApi({});
    const view = render(as(<TrainingApprovals />, [], false));
    expect(api.calls).toEqual([]);
    view.rerender(as(<TrainingApprovals />, ["TRAINING_OFFICER"]));
    expect(screen.getByRole("alert").textContent).toContain("Ban Giám hiệu");
    expect(api.calls).toEqual([]);
  });

  it("/schedule says so without asking for a timetable", async () => {
    const api = fakeApi({});
    render(as(<WeekSchedule />, ["TRAINING_OFFICER"]));
    expect((await screen.findByRole("alert")).textContent).toContain("Lịch dành cho tài khoản sinh viên và giảng viên");
    expect(api.calls).toEqual([]);
  });

  it("/training/assignments does not ask for a default term while no year plan is approved", async () => {
    const api = fakeApi({ "GET /v1/training/years": () => ({ items: [year()] }) });
    render(as(<TeachingAssignments />, ["TRAINING_OFFICER"]));
    expect(await screen.findByText("Chưa có học kỳ nào thuộc kế hoạch năm học đã duyệt.")).toBeTruthy();
    await waitFor(() => expect(api.calls.map(c => c.path)).toEqual(["/v1/training/years"]));
  });

  it("/training/assignments asks nothing for an account that cannot assign", () => {
    const api = fakeApi({});
    render(as(<TeachingAssignments />, ["LECTURER"]));
    expect(screen.getByRole("alert").textContent).toContain("trưởng bộ môn");
    expect(api.calls).toEqual([]);
  });
});
