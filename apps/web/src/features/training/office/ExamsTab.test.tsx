import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { TrainingTerm, TrainingYear } from "@/lib/training-api";
import { fakeApi, preview, section, term, year } from "../test-api";
import { ExamsTab } from "./ExamsTab";

beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"], now: new Date("2027-04-01T03:00:00Z") }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

const exam = (over: Record<string, unknown> = {}) => ({ id: "x1", section_id: "s1", kind: "FINAL", starts_at: "2027-05-04T00:30:00+00:00", ends_at: "2027-05-04T02:00:00+00:00",
  rooms: [{ room_code: "H3-204", seats: 60 }], note: "Mang thẻ sinh viên", ...over });
const context = (over: Record<string, unknown> = {}) => ({ year: year() as unknown as TrainingYear, terms: [], term: term({ status: "FINALIZED", ...over }) as unknown as TrainingTerm,
  reload: () => {}, onOpenTab: () => {} });
const show = () => render(<ConfirmProvider><ExamsTab {...context()} /></ConfirmProvider>);

describe("ExamsTab", () => {
  it("moves an exam of a finalized term: the form opens with what is planned, in Vietnam time", async () => {
    const api = fakeApi({
      "GET /v1/training/terms/t1/sections": () => [section({ exams: [exam()] })],
      "PUT /v1/training/exams/x1": () => preview({ preview_id: "pv-x", effects: ["Báo thay đổi cho 61 người (sinh viên và giảng viên của lớp)."] }),
      "POST /v1/training/previews/pv-x:confirm": () => ({ id: "x1" }),
    });
    show();
    expect(await screen.findByText(/mỗi thay đổi được đưa vào lịch cá nhân và báo cho sinh viên của lớp/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Sửa lịch thi cuối kỳ/ }));
    const form = screen.getByRole("form", { name: "Lịch thi lớp IT3090-01" });
    expect(within(form).getByLabelText("Bắt đầu")).toHaveValue("07:30");
    expect(within(form).getByLabelText("Kết thúc")).toHaveValue("09:00");
    expect(within(form).getByLabelText("Kỳ thi")).toBeDisabled();
    const rooms = within(form).getByLabelText(/Phòng và số chỗ/);
    expect(rooms).toHaveValue("H3-204:60");
    fireEvent.change(rooms, { target: { value: "H3-301:60" } });
    fireEvent.click(within(form).getByRole("button", { name: "Đổi lịch" }));
    const card = await screen.findByRole("dialog");
    expect(within(card).getByText(/Báo thay đổi cho 61 người/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Đổi lịch" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(api.writes()[0].body).toEqual({ starts_at: "2027-05-04T07:30:00+07:00", ends_at: "2027-05-04T09:00:00+07:00", rooms: [{ room_code: "H3-301", seats: 60 }], note: "Mang thẻ sinh viên" });
  });

  it("leaves an exam already held as it is, and offers a second one only while one is missing", async () => {
    fakeApi({ "GET /v1/training/terms/t1/sections": () => [
      section({ exams: [exam({ id: "x0", kind: "MIDTERM", starts_at: "2027-03-10T00:30:00+00:00", ends_at: "2027-03-10T01:30:00+00:00" }), exam()] }),
      section({ id: "s2", section_code: "IT3090-02", exams: [exam({ id: "x2" })] })] });
    show();
    const row = (await screen.findAllByRole("row"))[1];
    expect(within(row).queryByRole("button", { name: /lịch thi giữa kỳ/ })).toBeNull();
    expect(within(row).getByRole("button", { name: /^Xóa lịch thi cuối kỳ/ })).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: /^Thêm lịch thi/ })).toBeNull();
    expect(within(screen.getAllByRole("row")[2]).getByRole("button", { name: /^Thêm lịch thi/ })).toBeInTheDocument();
  });
});
