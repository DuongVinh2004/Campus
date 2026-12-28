import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { PolicySimulator, parseDecimal, plainRule } from "./PolicySimulator";
import { policyApi, type PolicyResult } from "../../lib/policy-api";
import { ShellRoleContext } from "../../lib/shell-actor";

vi.mock("../../lib/policy-api", () => ({ policyApi: { topics: vi.fn(), form: vi.fn(), evaluate: vi.fn() } }));
const api = vi.mocked(policyApi);
vi.mock("../../lib/account-api", () => ({ accountApi: { profile: vi.fn(async () => ({ place: [{ key: "class_code", label: "Lớp", value: "66IT1" }, { key: "cohort", label: "Khóa", value: "K66" }] })) } }));

const result = (over: Partial<PolicyResult> = {}): PolicyResult => ({
  topic: "ATTENDANCE_REQUIREMENT", outcome: "NOT_SATISFIED", reason: null, as_of: "2026-11-26", conclusion: { code: "X", label: "Không bị điểm F do nghỉ học" },
  proof: { id: "g", kind: "all", value: "F", children: [{ id: "c1", kind: "pred", value: "F", text: "Tỉ lệ nghỉ: 23,3 % — yêu cầu không vượt quá 20 %", source: { unit_id: "u", path: "Điều 9 > Khoản 3", quote: "vượt quá 20%" } }] },
  missing: [], thresholds: [{ var: "attendance.absent_periods", flip_at: 6, direction: "<=", text: "Số tiết nghỉ cần không vượt quá 6 tiết" }], exceptions: [], refer_to: null,
  rule: { rule_id: "r", version: 1 }, disclaimer_code: "SIMULATION_NOT_DECISION", ...over,
});

it("words a rule without a double negative and without saying the same thing twice", () => {
  expect(plainRule("Không bị điểm F do nghỉ học", "bạn")).toEqual({ ask: "có bị điểm F do nghỉ học không?", holds: "Không, bạn không bị điểm F do nghỉ học", fails: "Có, bạn bị điểm F do nghỉ học" });
  expect(plainRule("Thuộc diện buộc thôi học", "sinh viên").ask).toBe("có thuộc diện buộc thôi học không?");
  expect(plainRule("Đủ điều kiện tốt nghiệp", "bạn")).toMatchObject({ holds: "Có, bạn đủ điều kiện tốt nghiệp", fails: "Không, bạn không đủ điều kiện tốt nghiệp" });
  expect(plainRule("Hạng tốt nghiệp bị giảm", "bạn")).toEqual({ ask: "có thuộc diện “Hạng tốt nghiệp bị giảm” không?", holds: "Có, bạn thuộc diện này", fails: "Không, bạn không thuộc diện này" });
});

describe("PolicySimulator", () => {
  beforeEach(() => { Object.values(api).forEach(m => m.mockReset()); window.history.replaceState(null, "", "/policy/simulator"); }); // the open condition stands in the address
  afterEach(() => cleanup());

  it("walks topic -> form -> verdict with proof, threshold and the fixed disclaimer", async () => {
    api.topics.mockResolvedValue({ topics: [{ topic: "ATTENDANCE_REQUIREMENT", label: "Điều kiện nghỉ học", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "ATTENDANCE_REQUIREMENT", conclusion: "Không bị điểm F do nghỉ học", needs_cohort: false, fields: [
      { var: "attendance.absent_periods", label: "Số tiết nghỉ", type: "integer", unit: "period", min: 0, max: 300, step: 1, values: [], input: "USER", help: "", source: { path: "Điều 9 > Khoản 3" } }] });
    api.evaluate.mockResolvedValue(result());
    render(<PolicySimulator />);
    fireEvent.click(await screen.findByRole("button", { name: /Điều kiện nghỉ học/ }));
    const input = await screen.findByLabelText(/Số tiết nghỉ/);
    fireEvent.change(input, { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    await waitFor(() => expect(screen.getByTestId("policy-outcome").textContent).toBe("Có, bạn bị điểm F do nghỉ học"));
    expect(screen.getByRole("heading", { name: "Bạn có bị điểm F do nghỉ học không?" })).toBeTruthy();
    expect(screen.getByText("Điều được kiểm tra: “Không bị điểm F do nghỉ học”")).toBeTruthy();
    expect(screen.getByLabelText(/Số tiết nghỉ \(tiết\)/)).toBeTruthy();
    expect(api.evaluate).toHaveBeenCalledWith("ATTENDANCE_REQUIREMENT", { "attendance.absent_periods": 7 });
    expect(screen.getByRole("list", { name: /Từng điều kiện/ })).toBeTruthy();
    expect(screen.getByText("Yêu cầu không vượt quá 20 %")).toBeTruthy();
    expect(screen.getByText("Xem điều khoản: Điều 9, Khoản 3")).toBeTruthy();
    expect(screen.getByText("Số tiết nghỉ cần không vượt quá 6 tiết")).toBeTruthy();
    expect(screen.getByText(/không thay quyết định của nhà trường/)).toBeTruthy();
  });

  it("fills in the student's own cohort and says when the rule is for later ones", async () => {
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Đạt học phần", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "Đạt học phần", needs_cohort: true, cohorts: "khóa 67 trở về sau (tuyển sinh từ năm 2022)", fields: [
      { var: "score", label: "Điểm học phần", type: "number", unit: null, min: 0, max: 10, step: 0.1, values: [], input: "USER", help: "", source: { path: null } }] });
    api.evaluate.mockResolvedValue(result({ outcome: "UNDETERMINED", reason: "NO_APPLICABLE_RULE", proof: null, thresholds: [], rule: null }));
    render(<ShellRoleContext.Provider value="student"><PolicySimulator /></ShellRoleContext.Provider>);
    fireEvent.click(await screen.findByRole("button", { name: /Đạt học phần/ }));
    await waitFor(() => expect(screen.getByLabelText("Khóa")).toHaveProperty("value", "66"));
    expect(screen.getByText(/Quy định này áp dụng cho khóa 67 trở về sau/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Điểm học phần/), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    expect(await screen.findByText(/chỉ áp dụng cho khóa 67 trở về sau .*chưa kết luận được cho khóa 66/)).toBeTruthy();
    expect(api.evaluate).toHaveBeenCalledWith("T", { score: 5 }, "66");
  });

  it("reads a decimal comma as a decimal point and refuses what is not a number in range", async () => {
    expect(parseDecimal("3,9")).toBe(3.9);
    expect(parseDecimal(" 3.9 ")).toBe(3.9);
    expect(parseDecimal("3,9,1")).toBeNull();
    expect(parseDecimal("2.5", true)).toBeNull();
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Chủ đề", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "KQ", needs_cohort: false, fields: [
      { var: "gpa", label: "Điểm trung bình", type: "number", unit: null, min: 0, max: 4, step: 0.01, values: [], input: "USER", help: "", source: { path: null } }] });
    api.evaluate.mockResolvedValue(result());
    render(<PolicySimulator />);
    fireEvent.click(await screen.findByRole("button", { name: /Chủ đề/ }));
    const input = await screen.findByLabelText(/Điểm trung bình/);
    fireEvent.change(input, { target: { value: "39" } });
    expect(screen.getByRole("alert").textContent).toContain("từ 0 đến 4");
    // Not evaluated as if it were left empty: the field with the mistake is shown instead.
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    expect(document.activeElement).toBe(input);
    fireEvent.change(input, { target: { value: "1,99999" } });
    expect(screen.getByRole("alert").textContent).toContain("2 chữ số sau dấu phẩy");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    expect(api.evaluate).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: "3,9" } });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    await waitFor(() => expect(api.evaluate).toHaveBeenCalledWith("T", { gpa: 3.9 }));
  });

  it("says what is missing instead of guessing, and shows the empty state", async () => {
    api.topics.mockResolvedValueOnce({ topics: [] });
    render(<PolicySimulator />);
    expect(await screen.findByText(/Chưa có quy định nào/)).toBeTruthy();
    cleanup();
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Chủ đề", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "KQ", needs_cohort: false, fields: [
      { var: "a", label: "Giá trị A", type: "number", unit: null, min: 0, max: 10, step: 0.1, values: [], input: "USER", help: "", source: { path: null } }] });
    api.evaluate.mockResolvedValue(result({ outcome: "UNDETERMINED", reason: "MISSING_INPUT", missing: ["a"], proof: null, thresholds: [], refer_to: { refer_to: "ACADEMIC_SERVICES" } }));
    render(<PolicySimulator />);
    fireEvent.click(await screen.findByRole("button", { name: /Chủ đề/ }));
    await screen.findByLabelText(/Giá trị A/);
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    await waitFor(() => expect(screen.getByTestId("policy-outcome").textContent).toBe("Chưa đủ thông tin để kết luận"));
    expect(screen.getByText(/Còn thiếu:/).textContent).toBe("Còn thiếu: Giá trị A.");
    expect(screen.getByText(/hỏi Phòng Đào tạo/)).toBeTruthy();
  });

  it("asks yes / no / unknown for a yes-no condition, so an untouched one is not read as no", async () => {
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Chủ đề", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "Bị cảnh báo học tập", needs_cohort: false, fields: [
      { var: "b", label: "Đã bị kỷ luật", type: "boolean", unit: null, min: null, max: null, step: null, values: [], input: "USER", help: "", source: { path: null } }] });
    api.evaluate.mockResolvedValue(result({ outcome: "SATISFIED", conclusion: { code: "W", label: "Bị cảnh báo học tập" } }));
    render(<PolicySimulator />);
    fireEvent.click(await screen.findByRole("button", { name: /Chủ đề/ }));
    const group = await screen.findByRole("group", { name: "Đã bị kỷ luật" });
    expect((within(group).getByRole("radio", { name: "Chưa biết" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    await waitFor(() => expect(api.evaluate).toHaveBeenCalledWith("T", {}));
    fireEvent.click(within(group).getByRole("radio", { name: "Không" }));
    expect(await screen.findByText(/Số liệu đã thay đổi/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));
    await waitFor(() => expect(api.evaluate).toHaveBeenLastCalledWith("T", { b: false }));
    expect(screen.getByTestId("policy-outcome").textContent).toBe("Có, bạn bị cảnh báo học tập");
  });

  it("asks for the cohort when the rule depends on it, and names a choice in words", async () => {
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Bị buộc thôi học", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "Bị buộc thôi học", needs_cohort: true, fields: [{ var: "program.kind", label: "Loại chương trình", type: "enum", unit: null, min: null, max: null, step: null,
      values: ["BACHELOR"], value_labels: { BACHELOR: "cử nhân" }, input: "USER", help: "", source: { path: null } }] });
    api.evaluate.mockResolvedValue({ topic: "T", outcome: "UNDETERMINED", reason: "MISSING_INPUT", as_of: "x", conclusion: null, proof: null, missing: ["student.cohort"], thresholds: [], exceptions: [], refer_to: null, rule: null, disclaimer_code: "x" });
    render(<PolicySimulator />);
    fireEvent.click(await screen.findByRole("button", { name: /Bị buộc thôi học/ }));
    expect(await screen.findByRole("option", { name: "Cử nhân" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    expect((await screen.findByText(/Còn thiếu:/)).textContent).toBe("Còn thiếu: Khóa.");
    fireEvent.change(screen.getByLabelText("Khóa"), { target: { value: "66" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));
    await waitFor(() => expect(api.evaluate).toHaveBeenLastCalledWith("T", {}, "66"));
  });

  it("speaks about the student, not to them, when a lecturer checks", async () => {
    api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Chủ đề", description: "", rule_count: 1, effective_from: null }] });
    api.form.mockResolvedValue({ topic: "T", conclusion: "Bị cảnh báo học tập", needs_cohort: false, fields: [] });
    api.evaluate.mockResolvedValue(result({ outcome: "SATISFIED", conclusion: { code: "W", label: "Bị cảnh báo học tập" } }));
    render(<ShellRoleContext.Provider value="lecturer"><PolicySimulator /></ShellRoleContext.Provider>);
    fireEvent.click(await screen.findByRole("button", { name: /Chủ đề/ }));
    expect(await screen.findByRole("heading", { name: "Sinh viên có bị cảnh báo học tập không?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra" }));
    await waitFor(() => expect(screen.getByTestId("policy-outcome").textContent).toBe("Có, sinh viên bị cảnh báo học tập"));
    fireEvent.click(screen.getByRole("button", { name: "Chọn điều kiện khác" }));
    expect(screen.getByRole("button", { name: /Chủ đề/ })).toBeTruthy();
  });
});

it("shows the numbers again when the same condition is opened again", async () => {
  Object.values(api).forEach(m => m.mockReset());
  api.topics.mockResolvedValue({ topics: ["A", "B"].map(topic => ({ topic, label: `Chủ đề ${topic}`, description: "", rule_count: 1, effective_from: null })) });
  api.form.mockImplementation(async (topic: string) => ({ topic, conclusion: "KQ", needs_cohort: false, fields: [
    { var: "x", label: "Số tiết nghỉ", type: "integer", unit: "period", min: 0, max: 300, step: 1, values: [], input: "USER", help: "", source: { path: "Điều 9" } }] }));
  window.history.pushState(null, "", "/policy/simulator");
  render(<PolicySimulator />);
  const open = async (name: RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); return await screen.findByLabelText(/Số tiết nghỉ/) as HTMLInputElement; };
  fireEvent.change(await open(/Chủ đề A/), { target: { value: "7" } });
  window.history.back();
  expect((await open(/Chủ đề B/)).value).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Chọn điều kiện khác" }));
  expect((await open(/Chủ đề A/)).value).toBe("7");
  cleanup(); window.history.replaceState(null, "", "/");
});

it("returns to the list of conditions with a step back, and opens the one the address names", async () => {
  Object.values(api).forEach(m => m.mockReset());
  api.topics.mockResolvedValue({ topics: [{ topic: "T", label: "Chủ đề", description: "", rule_count: 1, effective_from: null }] });
  api.form.mockResolvedValue({ topic: "T", conclusion: "KQ", needs_cohort: false, fields: [] });
  window.history.pushState(null, "", "/policy/simulator");
  render(<PolicySimulator />);
  fireEvent.click(await screen.findByRole("button", { name: /Chủ đề/ }));
  await screen.findByRole("form", { name: "Biểu mẫu: KQ" }); expect(window.location.search).toBe("?topic=T");
  window.history.back();
  expect(await screen.findByRole("button", { name: /Chủ đề/ })).toBeTruthy(); expect(window.location.pathname + window.location.search).toBe("/policy/simulator");
  cleanup(); window.history.replaceState(null, "", "/policy/simulator?topic=T");
  render(<PolicySimulator />);
  expect(await screen.findByRole("form", { name: "Biểu mẫu: KQ" })).toBeTruthy();
  cleanup(); window.history.replaceState(null, "", "/");
});
