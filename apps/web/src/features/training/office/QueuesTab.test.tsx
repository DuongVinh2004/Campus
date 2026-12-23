import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { TrainingTerm, TrainingYear } from "@/lib/training-api";
import { fakeApi, preview, term, year } from "../test-api";
import { QueuesTab } from "./QueuesTab";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const show = (status = "PUBLISHED") => render(<ConfirmProvider><QueuesTab year={year() as unknown as TrainingYear} terms={[]} term={term({ status }) as unknown as TrainingTerm}
  reload={() => {}} onOpenTab={() => {}} /></ConfirmProvider>);

describe("QueuesTab", () => {
  it("names the student who asks to withdraw, with their class", async () => {
    fakeApi({
      "GET /v1/training/withdrawals.*": () => [{ id: "w1", enrolment_id: "e1", reason: "Trùng lịch đi làm", status: "PENDING", course_code: "IT3090", section_code: "IT3090-01",
        student_code: "SV0001", display_name: "Nguyễn Minh An", class_code: "71KHMT1", created_at: "2027-02-01T03:00:00+00:00" }],
      "GET /v1/training/terms/t1/wishes": () => [],
    });
    show();
    expect(await screen.findByText(/Nguyễn Minh An \(SV0001\) xin rút/)).toBeInTheDocument();
    expect(screen.getByText(/lớp 71KHMT1/)).toBeInTheDocument();
  });

  it("closes the wishes for a course that will not open, with the reason the students read", async () => {
    const api = fakeApi({
      "GET /v1/training/withdrawals.*": () => [],
      "GET /v1/training/terms/t1/wishes": () => [{ course_code: "IT3080", course_name: "Mạng máy tính", status: "OPEN", n: 4 }],
      "POST /v1/training/terms/t1/wishes:decline": () => preview({ preview_id: "pv-d" }),
      "POST /v1/training/previews/pv-d:confirm": () => ({ id: "t1", declined: 4 }),
    });
    show("FINALIZED"); // too late to open a class, never too late to answer
    fireEvent.click(await screen.findByRole("button", { name: "Không mở lớp Mạng máy tính" }));
    expect(screen.queryByRole("button", { name: "Mở lớp" })).toBeNull();
    const form = screen.getByRole("form", { name: "Không mở lớp IT3080" });
    fireEvent.click(within(form).getByRole("button", { name: "Báo không mở lớp" }));
    expect(api.writes()).toEqual([]);
    fireEvent.change(within(form).getByRole("textbox"), { target: { value: "Chỉ có bốn sinh viên muốn học" } });
    fireEvent.click(within(form).getByRole("button", { name: "Báo không mở lớp" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Báo không mở lớp" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(api.writes()[0].body).toEqual({ course_code: "IT3080", reason: "Chỉ có bốn sinh viên muốn học" });
  });
});
