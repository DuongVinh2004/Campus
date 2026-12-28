import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ProcedureRunner, EXTRACTED_KEY, PENDING_KEY } from "./ProcedureRunner";
import { ApiClientError } from "../../lib/api/client";
import { proceduresApi, type ProcedureRun } from "../../lib/procedures-api";

vi.mock("../../lib/procedures-api", () => ({ proceduresApi: { catalog: vi.fn(), get: vi.fn(), list: vi.fn(), start: vi.fn(), putFields: vi.fn(), preview: vi.fn(), confirm: vi.fn(), cancel: vi.fn() } }));
const api = vi.mocked(proceduresApi);

const info = { id: "student-certificate", title: "Giấy xác nhận", description: "", sources: [], fields: [{ key: "purpose", label: "Mục đích", type: "text", required: true, values: [], min: null, max: null }] };
const run = (over: Partial<ProcedureRun> = {}): ProcedureRun => ({ id: "r1", procedure_id: "student-certificate", title: "Giấy xác nhận", state: "COLLECTING", fields: {}, field_origin: {}, blocked: [], missing: ["purpose"], row_version: 1, next_step: "fill", ticket: null, expires_at: "", ...over });

beforeEach(() => { Object.values(api).forEach(m => m.mockReset()); api.list.mockResolvedValue({ items: [] }); window.sessionStorage.clear(); api.catalog.mockResolvedValue({ items: [info] }); });
afterEach(() => cleanup());

describe("ProcedureRunner", () => {
  it("marks assistant-filled values, confirms them on save and submits only after preview and the explicit button", async () => {
    window.sessionStorage.setItem(EXTRACTED_KEY("r1"), JSON.stringify({ purpose: "vay vốn" }));
    api.get.mockResolvedValue(run());
    api.putFields.mockResolvedValue(run({ state: "READY_FOR_PREVIEW", fields: { purpose: "vay vốn" }, missing: [], row_version: 2, next_step: "preview" }));
    api.preview.mockResolvedValue({ preview_id: "p1", confirmation_token: "tok", expires_at: "", ticket_preview: { title: "Xin giấy xác nhận", summary: "Mục đích: vay vốn", fields: {} } });
    api.confirm.mockResolvedValue(run({ state: "SUBMITTED", next_step: "track", ticket: { id: "t1", code: "TK-1" } }));
    render(<ProcedureRunner runId="r1" />);
    expect(await screen.findByText(/Trợ lý điền từ câu hỏi của bạn/)).toBeTruthy();
    expect((screen.getByLabelText(/Mục đích/) as HTMLInputElement).value).toBe("vay vốn");
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    await waitFor(() => expect(api.putFields).toHaveBeenCalledWith("r1", { purpose: "vay vốn" }, 1, ["purpose"]));
    await screen.findByRole("region", { name: "Xem lại trước khi gửi" });
    expect(api.confirm).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Gửi hồ sơ" }));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm.mock.calls[0].slice(0, 2)).toEqual(["p1", "tok"]);
    expect(api.confirm.mock.calls[0][2]).toMatch(/.+/);
    expect(await screen.findByRole("heading", { name: "Đã gửi hồ sơ TK-1" })).toBeTruthy();
  });

  it("asks a question only when another answer calls for it, and does not send what is no longer asked", async () => {
    const choice = { type: "enum", required: true, min: null, max: null };
    api.catalog.mockResolvedValue({ items: [{ ...info, fields: [{ ...choice, key: "reason_kind", label: "Lý do", values: ["MEDICAL", "MILITARY", "PERSONAL"] },
      { ...choice, key: "period", label: "Học kỳ nghỉ", values: ["YES", "NO"], only_if: { field: "reason_kind", op: "in", value: ["PERSONAL", "OTHER"] } },
      { ...choice, key: "medical_certificate", label: "Chứng nhận khám bệnh", values: ["YES", "NO"], only_if: { field: "reason_kind", op: "=", value: "MEDICAL" } }] }] });
    api.get.mockResolvedValue(run({ fields: { reason_kind: "MEDICAL", medical_certificate: "NO" }, state: "BLOCKED", missing: [] }));
    api.putFields.mockResolvedValue(run({ fields: { reason_kind: "MILITARY" }, missing: [] }));
    render(<ProcedureRunner runId="r1" />);
    expect(await screen.findByLabelText("Chứng nhận khám bệnh")).toBeTruthy();
    expect(screen.queryByLabelText("Học kỳ nghỉ")).toBeNull();
    fireEvent.change(screen.getByLabelText("Lý do"), { target: { value: "PERSONAL" } });
    expect(screen.getByLabelText("Học kỳ nghỉ")).toBeTruthy();  // one of the answers that call for it
    fireEvent.change(screen.getByLabelText("Lý do"), { target: { value: "MILITARY" } });
    expect(screen.queryByLabelText("Chứng nhận khám bệnh")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    await waitFor(() => expect(api.putFields).toHaveBeenCalledWith("r1", { reason_kind: "MILITARY", medical_certificate: null }, 1, []));
  });

  it("says that an optional value was cleared, and sends the day that was picked", async () => {
    api.catalog.mockResolvedValue({ items: [{ ...info, fields: [...info.fields, { key: "note", label: "Ghi chú", type: "text", required: false, values: [], min: null, max: null },
      { key: "day", label: "Ngày cần", type: "date", required: false, values: [], min: null, max: null }] }] });
    api.get.mockResolvedValue(run({ fields: { purpose: "vay vốn", note: "gửi email" }, row_version: 3 }));
    api.putFields.mockResolvedValue(run({ row_version: 4 }));
    render(<ProcedureRunner runId="r1" />);
    fireEvent.change(await screen.findByLabelText(/Ghi chú/), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(/Ngày cần/), { target: { value: "2027-01-05" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    await waitFor(() => expect(api.putFields).toHaveBeenCalledWith("r1", { purpose: "vay vốn", note: null, day: "2027-01-05" }, 3, []));
  });

  it("starts from the assistant's link with what the student already said, once", async () => {
    window.sessionStorage.setItem(PENDING_KEY("student-certificate"), JSON.stringify({ purpose: "vay vốn" }));
    api.start.mockResolvedValue(run());
    render(<ProcedureRunner procedureId="student-certificate" onRun={() => {}} />);
    expect(await screen.findByText(/Trợ lý điền từ câu hỏi của bạn/)).toBeTruthy();
    expect((screen.getByLabelText(/Mục đích/) as HTMLInputElement).value).toBe("vay vốn");
    expect(window.sessionStorage.getItem(PENDING_KEY("student-certificate"))).toBeNull();   // the next form of this kind starts empty
    expect(api.putFields).not.toHaveBeenCalled();                                            // nothing is saved until the student saves
  });

  it("takes up the run of this procedure that was opened and left empty, and no other", async () => {
    api.list.mockResolvedValue({ items: [run({ id: "other", procedure_id: "grade-appeal", state: "STARTED" }), run({ id: "begun", state: "COLLECTING", fields: { purpose: "x" } }), run({ id: "empty", state: "STARTED" })] });
    const onRun = vi.fn();
    render(<ProcedureRunner procedureId="student-certificate" onRun={onRun} />);
    await waitFor(() => expect(onRun).toHaveBeenCalledWith("empty"));
    expect(api.start).not.toHaveBeenCalled();
  });

  it("gives an example under the field and marks the field a refused save names", async () => {
    api.catalog.mockResolvedValue({ items: [{ ...info, fields: [{ ...info.fields[0], key: "course_code", label: "Mã học phần", type: "string", hint: "Ví dụ: 268818 hoặc CS2045." }] }] });
    api.get.mockResolvedValue(run());
    api.putFields.mockRejectedValue(new ApiClientError({ type: "about:blank", title: "", status: 422, code: "PROCEDURE_FIELD_INVALID", detail: "Chưa hợp lệ: Mã học phần.", errors: [{ field: "course_code", code: "BAD_FORMAT" }] as never }));
    render(<ProcedureRunner runId="r1" />);
    const input = await screen.findByLabelText(/Mã học phần/);
    expect(screen.getByText("Ví dụ: 268818 hoặc CS2045.")).toBeTruthy();
    expect(input.getAttribute("aria-invalid")).toBeNull();
    fireEvent.change(input, { target: { value: "Giải tích 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    await waitFor(() => expect(input.getAttribute("aria-invalid")).toBe("true"));
    expect(screen.getByRole("alert").textContent).toContain("Mã học phần");
  });

  it("shows why a blocked run cannot continue and surfaces API failures", async () => {
    // the shape the server sends (application/procedures/service.py, domain run_checks): check, message, source.quote
    api.get.mockResolvedValue(run({ state: "BLOCKED", next_step: "fix_or_ask", missing: ["purpose"], blocked: [{ check: "personal-needs-one-semester",
      message: "Chỉ được xét khi đã học tối thiểu 01 học kỳ ở Trường.", source: { unit_id: "42ef05f36314f96d", quote: "đã phải học tối thiểu 01 học kỳ ở Trường" } }] }));
    render(<ProcedureRunner runId="r1" />);
    expect((await screen.findByRole("alert")).textContent).toContain("Chỉ được xét khi đã học tối thiểu 01 học kỳ");
    expect(screen.getByText("“đã phải học tối thiểu 01 học kỳ ở Trường”")).toBeTruthy();
    expect(screen.getByText(/Còn thiếu: Mục đích\./)).toBeTruthy();  // the label, not the key
    api.cancel.mockRejectedValue(new Error("Phiên đã gửi, không hủy được."));
    fireEvent.click(screen.getByRole("button", { name: "Bỏ thủ tục này" }));
    await waitFor(() => expect(screen.getAllByRole("alert").some(a => a.textContent?.includes("không hủy được"))).toBe(true));
  });

  it("shows the server's block message and clause, and field labels instead of keys", async () => {
    api.get.mockResolvedValue(run({ state: "BLOCKED", next_step: "fix_or_ask", missing: ["purpose"],
      blocked: [{ check: "c1", message: "Chỉ được xét khi đã học tối thiểu 01 học kỳ.", source: { unit_id: "u", quote: "đã phải học tối thiểu 01 học kỳ" } }] }));
    render(<ProcedureRunner runId="r1" />);
    expect((await screen.findByRole("alert")).textContent).toContain("Chỉ được xét khi đã học tối thiểu 01 học kỳ.");
    expect(screen.getByText("“đã phải học tối thiểu 01 học kỳ”")).toBeTruthy();
    expect(screen.getByText(/Còn thiếu: Mục đích\./)).toBeTruthy();
  });

  it("lists the procedures when opened without one, and names the new run in the address", async () => {
    render(<ProcedureRunner />);
    expect((await screen.findByRole("link", { name: /Giấy xác nhận/ })).getAttribute("href")).toBe("/services/procedures?procedure=student-certificate");
    expect(api.start).not.toHaveBeenCalled();
    cleanup();
    api.start.mockResolvedValue(run({ id: "r9" }));
    const replace = vi.spyOn(window.history, "replaceState");
    render(<ProcedureRunner procedureId="student-certificate" />);
    await screen.findByRole("heading", { name: "Giấy xác nhận" });
    expect(replace).toHaveBeenCalledWith(null, "", "/services/procedures?run=r9");
    expect(api.start).toHaveBeenCalledTimes(1);
  });

  it("starts a run from ?procedure= once and hands its id back; enum options show words", async () => {
    const onRun = vi.fn();
    api.catalog.mockResolvedValue({ items: [{ ...info, id: "leave-of-absence", fields: [{ key: "reason_kind", label: "Lý do", type: "enum", required: true,
      values: ["MILITARY", "PERSONAL"], min: null, max: null, value_labels: { MILITARY: "Đi nghĩa vụ quân sự", PERSONAL: "Lý do cá nhân khác" } }] }] });
    api.start.mockResolvedValue(run({ id: "r5", procedure_id: "leave-of-absence", missing: ["reason_kind"] }));
    render(<ProcedureRunner procedureId="leave-of-absence" onRun={onRun} />);
    expect(await screen.findByRole("option", { name: "Đi nghĩa vụ quân sự" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "MILITARY" })).toBeNull();
    expect(api.start).toHaveBeenCalledTimes(1);
    expect(onRun).toHaveBeenCalledWith("r5");
  });
});
