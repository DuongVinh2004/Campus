import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { TrainingApprovals } from "./TrainingApprovals";
import { TeachingAssignments, clashes } from "./TeachingAssignments";
import { Registration, meetingsClash } from "./Registration";
import { HUCE_15, fakeApi, preview, section, term, year } from "./test-api";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const wrap = (node: React.ReactNode) => render(<ConfirmProvider>{node}</ConfirmProvider>);
const dialog = () => screen.findByRole("dialog");

describe("TrainingApprovals (Ban giám hiệu)", () => {
  const submitted = (over = {}) => year({ status: "SUBMITTED", submitted_at: "2026-06-01T02:00:00+00:00", can_decide: true, self_submitted: false,
    findings: [{ code: "SUMMER_TERM_NEEDS_DECISION", level: "BLOCK", message: "Học kỳ phụ chưa có quyết định.", basis: "QĐ 1486 Điều 6.2" }],
    terms: [term(), term({ id: "t3", code: "HK3", name: "Học kỳ III", kind: "SUMMER", starts_on: "2027-06-28", teaching_weeks: 5, exam_weeks: 1 })], ...over });

  it("lists plans waiting for approval with terms, week strip and findings; approving needs a note of 8 characters", async () => {
    const api = fakeApi({
      "GET /v1/training/approvals": () => [submitted({ findings: [] })],
      "POST /v1/training/years/y1:approve": () => preview({ preview_id: "pv-a", effects: ["Duyệt kế hoạch năm học 2026-2027; báo cho người trình."] }),
      "POST /v1/training/previews/pv-a:confirm": () => ({ id: "y1" }),
    });
    wrap(<TrainingApprovals />);
    const plan = await screen.findByRole("article", { name: "Kế hoạch năm học 2026-2027" });
    expect(within(plan).getByTestId("week-strip")).toBeInTheDocument();
    expect(within(plan).getByText(/chờ quyết định học kỳ phụ/)).toBeInTheDocument();
    const approve = within(plan).getByRole("button", { name: "Duyệt" });
    expect(approve).toBeDisabled();
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban giám hiệu/ }), { target: { value: "ngắn" } });
    expect(approve).toBeDisabled();
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban giám hiệu/ }), { target: { value: "Đồng ý kế hoạch" } });
    fireEvent.click(approve);
    const card = await dialog();
    expect(within(card).getByText("Đồng ý kế hoạch")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Duyệt" }));
    await waitFor(() => expect(api.writes().map(c => `${c.path} ${JSON.stringify(c.body)}`)).toEqual([
      `/v1/training/years/y1:approve {"note":"Đồng ý kế hoạch"}`, `/v1/training/previews/pv-a:confirm undefined`]));
  });

  it("refuses approval while the summer term has no decision, and records the decision with a confirm card", async () => {
    const api = fakeApi({
      "GET /v1/training/approvals": () => [submitted()],
      "POST /v1/training/years/y1:approve": () => preview({ can_confirm: false, findings: (submitted() as { findings?: unknown[] }).findings }),
      "POST /v1/training/decisions": () => preview({ preview_id: "pv-d", effects: ["Ghi quyết định của Hiệu trưởng về tổ chức Học kỳ III."] }),
      "POST /v1/training/previews/pv-d:confirm": () => ({ id: "d1" }),
    });
    wrap(<TrainingApprovals />);
    const plan = await screen.findByRole("article");
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban giám hiệu/ }), { target: { value: "Đồng ý kế hoạch" } });
    fireEvent.click(within(plan).getByRole("button", { name: "Duyệt" }));
    expect(await within(plan).findByText(/còn phát hiện chặn/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.change(within(plan).getByRole("combobox", { name: "Học kỳ phụ" }), { target: { value: "t3" } });
    fireEvent.change(within(plan).getByRole("textbox", { name: /Nội dung/ }), { target: { value: "Tổ chức học kỳ hè cho sinh viên học lại" } });
    fireEvent.click(within(plan).getByRole("button", { name: "Ra quyết định" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Ra quyết định" }));
    await waitFor(() => expect(api.writes().at(-1)).toMatchObject({ path: "/v1/training/previews/pv-d:confirm" }));
    expect(api.writes().find(c => c.path === "/v1/training/decisions")!.body).toEqual({ kind: "SUMMER_TERM", term_id: "t3", note: "Tổ chức học kỳ hè cho sinh viên học lại" });
  });

  it("returns a plan with a note, and hides the decision from the person who submitted it", async () => {
    const api = fakeApi({
      "GET /v1/training/approvals": () => [submitted({ findings: [] }), submitted({ id: "y2", code: "2027-2028", name: "Kế hoạch 2027–2028", can_decide: false, self_submitted: true })],
      "POST /v1/training/years/y1:return": () => preview({ preview_id: "pv-r" }),
      "POST /v1/training/previews/pv-r:confirm": () => ({ id: "y1" }),
    });
    wrap(<TrainingApprovals />);
    const [first, second] = await screen.findAllByRole("article");
    expect(within(second).queryByRole("button", { name: "Duyệt" })).toBeNull();
    expect(within(second).getByRole("note")).toHaveTextContent("Bạn là người trình kế hoạch này");
    fireEvent.change(within(first).getByRole("textbox", { name: /Ghi chú của Ban giám hiệu/ }), { target: { value: "Thiếu tuần thi học kỳ II" } });
    fireEvent.click(within(first).getByRole("button", { name: "Trả lại" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Trả lại" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/years/y1:return", "/v1/training/previews/pv-r:confirm"]));
  });

  it("shows the empty and the forbidden states", async () => {
    fakeApi({ "GET /v1/training/approvals": () => [] });
    wrap(<TrainingApprovals />);
    expect(await screen.findByText("Không có kế hoạch năm học nào đang chờ duyệt.")).toBeInTheDocument();
    cleanup(); vi.restoreAllMocks();
    fakeApi({ "GET /v1/training/approvals": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "x" } }) });
    wrap(<TrainingApprovals />);
    expect(await screen.findByText(/Trang này dành cho Ban giám hiệu/)).toBeInTheDocument();
  });
});

describe("TeachingAssignments (trưởng bộ môn)", () => {
  // The API works out sections, teaching hours (50-minute hours) and the busy slots (all departments) of every lecturer.
  const busy = (over: Record<string, unknown> = {}) => ({ section_id: "s2", section_code: "IT3090-02", course_code: "IT3090", department_code: "CNPM", meeting_id: "m2",
    weekday: 0, period_from: 2, period_to: 4, starts: "07:25", ends: "10:10", weeks: [24, 25], room_code: "H3-301", kind: "LT", ...over });
  const data = {
    term_id: "t1", term: "Học kỳ II", term_status: "PUBLISHED", scope: "MEMBER", departments: ["CNPM"],
    sections: [section(), section({ id: "s2", section_code: "IT3090-02", lecturer_subject_id: "gv1", lecturer_name: "TS. Lê Minh Châu",
      meetings: [{ id: "m2", section_id: "s2", code: "B1", weekday: 0, period_from: 2, period_to: 4, room_code: "H3-301", weeks: [24, 25], kind: "LT" }] })],
    lecturers: [
      { subject_id: "gv1", display_name: "TS. Lê Minh Châu", department_code: "CNPM", sections: 2, teaching_hours: 21.5, busy: [busy(), busy({ section_id: "s7", section_code: "MI1010-01", course_code: "MI1010", department_code: "TOAN", weekday: 3, period_from: 1, period_to: 2, weeks: [24] })] },
      { subject_id: "gv2", display_name: "ThS. Phạm Thu Hà", department_code: "CNPM", sections: 0, teaching_hours: 0, busy: [] }],
  };

  it("finds a lecturer's busy slot that overlaps a section's meeting on day, periods and a common week", () => {
    const [first] = data.sections;
    expect(clashes(data.lecturers[0] as never, first as never)).toHaveLength(1);
    expect(clashes(data.lecturers[0] as never, { ...first, meetings: [{ ...first.meetings![0], weeks: [30] }] } as never)).toHaveLength(0);
    expect(clashes(data.lecturers[1] as never, first as never)).toHaveLength(0);
    expect(clashes(undefined, first as never)).toEqual([]);
  });

  it("shows the department's sections and lecturers, warns about a clash, and assigns after a confirm card", async () => {
    const api = fakeApi({
      "GET /v1/training/assignments\\?term=t1": () => data,
      "POST /v1/training/sections/s1/assignment": () => preview({ preview_id: "pv-as", findings: [
        { code: "LECTURER_CLASH", level: "BLOCK", message: "Giảng viên TS. Lê Minh Châu có hai buổi trùng giờ.", basis: "Không có căn cứ" }], can_confirm: false }),
    });
    wrap(<TeachingAssignments termId="t1" />);
    expect(await screen.findByText(/Học kỳ II \(Đã công bố\) · Bộ môn CNPM · 2 lớp, 1 lớp chưa có giảng viên/)).toBeInTheDocument();
    const lecturers = screen.getByRole("region", { name: "Lịch bận của giảng viên" });
    // hours and sections come from the API, and the busy list covers other departments too
    const row = within(lecturers).getByRole("row", { name: /TS\. Lê Minh Châu/ });
    expect(row).toHaveTextContent("221.5");
    expect(row).toHaveTextContent("Thứ 2 tiết 2–4 (IT3090 IT3090-02, bộ môn CNPM, tuần 24, 25)");
    expect(row).toHaveTextContent("Thứ 5 tiết 1–2 (MI1010 MI1010-01, bộ môn TOAN, tuần 24)");
    expect(screen.getAllByRole("option", { name: "TS. Lê Minh Châu (21.5 giờ, 2 lớp)", hidden: true }).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByRole("combobox", { name: "Giảng viên cho lớp IT3090-01" }), { target: { value: "gv1" } });
    expect(screen.getByText(/Trùng giờ: Thứ 2 tiết 2–4/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Phân công" })[0]);
    expect(await screen.findByText(/có hai buổi trùng giờ/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.writes()[0].body).toEqual({ lecturer_subject_id: "gv1" });
  });

  it("assigns a free lecturer with the confirm card", async () => {
    const api = fakeApi({
      "GET /v1/training/assignments\\?term=t1": () => data,
      "POST /v1/training/sections/s1/assignment": () => preview({ preview_id: "pv-ok" }),
      "POST /v1/training/previews/pv-ok:confirm": () => ({ id: "s1" }),
    });
    wrap(<TeachingAssignments termId="t1" />);
    fireEvent.change(await screen.findByRole("combobox", { name: "Giảng viên cho lớp IT3090-01" }), { target: { value: "gv2" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Phân công" })[0]);
    const card = await dialog();
    expect(within(card).getByText("ThS. Phạm Thu Hà")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Phân công" }));
    await waitFor(() => expect(api.writes().at(-1)).toMatchObject({ path: "/v1/training/previews/pv-ok:confirm" }));
  });
});

describe("TeachingAssignments without a term", () => {
  it("asks the API for the default term, shows which term it chose and lets the head pick another one", async () => {
    const api = fakeApi({
      "GET /v1/training/assignments": () => ({ term_id: "t1", term: "Học kỳ II", term_status: "PLANNING", scope: "MEMBER", departments: ["CNPM"], sections: [], lecturers: [] }),
      "GET /v1/training/assignments\\?term=t3": () => ({ term_id: "t3", term: "Học kỳ III", term_status: "PLANNING", scope: "MEMBER", departments: ["CNPM"], sections: [], lecturers: [] }),
      "GET /v1/training/years": () => ({ items: [year({ status: "APPROVED", terms: [term(), term({ id: "t3", code: "HK3", name: "Học kỳ III" })] })] }),
    });
    wrap(<TeachingAssignments />);
    expect(await screen.findByText(/Học kỳ II \(Đang lập\) · Bộ môn CNPM/)).toBeInTheDocument();
    expect(screen.queryByText(/Mở trang này từ liên kết/)).toBeNull();
    const picker = await screen.findByRole("combobox", { name: "Chọn học kỳ cần phân công" });
    expect(picker).toHaveValue("t1");
    fireEvent.change(picker, { target: { value: "t3" } });
    expect(await screen.findByText(/Học kỳ III \(Đang lập\) · Bộ môn CNPM/)).toBeInTheDocument();
    expect(api.calls.filter(c => c.path.startsWith("/v1/training/assignments")).map(c => c.path)).toEqual(["/v1/training/assignments", "/v1/training/assignments?term=t3"]);
  });

  it("still shows the default term when the head cannot list the years", async () => {
    fakeApi({
      "GET /v1/training/assignments": () => ({ term_id: "t1", term: "Học kỳ II", scope: "MEMBER", departments: ["CNPM"], sections: [section()], lecturers: [] }),
      "GET /v1/training/years": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "x" } }),
    });
    wrap(<TeachingAssignments />);
    expect(await screen.findByText(/Bộ môn CNPM · 1 lớp/)).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Chọn học kỳ cần phân công" })).toBeNull();
  });
});

describe("Registration (sinh viên)", () => {
  const open = { id: "r1", term_id: "t1", kind: "ENROL", planned_from: "2026-11-23", planned_to: "2026-12-13", opened_at: "2026-11-23T01:00:00+00:00", closed_at: null, is_open: true };
  const current = (over: Record<string, unknown> = {}, termOver: Record<string, unknown> = {}) => ({
    student_code: "SIM-SV-0001", class_code: "71KHMT1",
    program: { id: "c1", program_code: "KHMT", cohort: "K71", name: "Khoa học máy tính" },
    limits: { average: 20, minimum: 13.3, maximum: 30, basis: "QĐ 1486 Điều 7.3" },
    terms: [{ ...term({ status: "PUBLISHED", rounds: [open] }), credits: 27,
      enrolments: [{ id: "e1", section_id: "s9", section_code: "MI2020-01", course_code: "MI2020", course_name: "Xác suất thống kê", credits: 3, status: "ACTIVE", counts_toward_credits: 1 }],
      sections: [section({ status: "OPEN", credits: 4 }), section({ id: "s9", course_code: "MI2020", section_code: "MI2020-01", status: "OPEN",
        meetings: [{ id: "m9", section_id: "s9", code: "B1", weekday: 0, period_from: 2, period_to: 3, room_code: "H3-101", weeks: [24, 25, 26], kind: "LT" }] }),
        section({ id: "s3", course_code: "IT3080", course_name: "Mạng máy tính", section_code: "IT3080-01", status: "OPEN", credits: 2,
          meetings: [{ id: "m3", section_id: "s3", code: "B1", weekday: 3, period_from: 7, period_to: 9, room_code: "H3-301", weeks: [24, 25], kind: "LT" }] })],
      ...termOver }],
    ...over,
  });

  it("shows the credit bar with current, minimum and maximum, and flags what would go above the maximum", async () => {
    fakeApi({ "GET /v1/registration/current": () => current(), "GET /v1/registration/wishes": () => [] });
    wrap(<Registration />);
    const bar = await screen.findByTestId("credit-bar");
    expect(bar).toHaveTextContent("27 tín chỉ · tối thiểu 13,3 · tối đa 30");
    expect(bar).toHaveAttribute("data-state", "ok");
    expect(within(bar).getByRole("meter")).toHaveAttribute("aria-valuenow", "27");
    fireEvent.click(within(screen.getByRole("row", { name: /IT3090-01/ })).getByRole("button", { name: "Chọn" }));
    expect(screen.getByTestId("credit-bar")).toHaveAttribute("data-state", "above");
    expect(screen.getByTestId("credit-bar")).toHaveTextContent("đang chọn thêm 4");
    expect(screen.getByText(/lưu đăng ký sẽ bị chặn/)).toBeInTheDocument();
    // the basket shows on the preview week grid, with a clash against MI2020-01 on Monday
    const grid = screen.getByRole("grid", { name: "Lịch tuần xem thử" });
    expect(within(grid).getByTestId("cell-0-2")).toHaveAttribute("data-level", "BLOCK");
    expect(screen.getByTestId("simulated-note")).toBeInTheDocument();
  });

  it("shows clock times from the term's periods in the offered list and on the preview grid, and says how many seats are left", async () => {
    fakeApi({
      "GET /v1/registration/current": () => current({}, { periods: HUCE_15 }),
      "GET /v1/registration/wishes": () => [],
    });
    wrap(<Registration />);
    const row = await screen.findByRole("row", { name: /IT3080-01/ });
    expect(row).toHaveTextContent("tiết 7–9 (12:30–15:10)");
    // seats are spelled out, so "48/60" cannot be mistaken for a full section
    expect(screen.getByRole("row", { name: /IT3090-01/ })).toHaveTextContent("còn 48/60 chỗ");
    fireEvent.click(within(row).getByRole("button", { name: "Chọn" }));
    const grid = screen.getByRole("grid", { name: "Lịch tuần xem thử" });
    expect(within(grid).getByText(/06:30/)).toBeInTheDocument();
  });

  it("reads an empty section as free seats and a full one as full", async () => {
    fakeApi({
      "GET /v1/registration/current": () => current({}, { sections: [
        section({ status: "OPEN", capacity: 35, active: 0, seats_left: 35 }),
        section({ id: "s5", section_code: "IT3090-02", status: "OPEN", capacity: 35, active: 35, seats_left: 0 })] }),
      "GET /v1/registration/wishes": () => [],
    });
    wrap(<Registration />);
    expect(await screen.findByRole("row", { name: /IT3090-01/ })).toHaveTextContent("còn 35/35 chỗ");
    expect(screen.getByRole("row", { name: /IT3090-02/ })).toHaveTextContent("hết chỗ (35)");
  });

  it("refuses the save on a BLOCK finding from the server and shows it with its clause, without a confirm card", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current(),
      "GET /v1/registration/wishes": () => [],
      "POST /v1/registration/enrolments": () => preview({ can_confirm: false, findings: [
        { code: "CREDITS_ABOVE_MAX", level: "BLOCK", message: "Tổng 31 tín chỉ vượt mức tối đa 30 tín chỉ.", basis: "QĐ 1486 Điều 7.3b", ref: "SIM-SV-0001" }] }),
    });
    wrap(<Registration />);
    fireEvent.click(within(await screen.findByRole("row", { name: /IT3080-01/ })).getByRole("button", { name: "Chọn" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu đăng ký" }));
    const finding = (await screen.findByText(/Tổng 31 tín chỉ vượt mức tối đa/)).closest("li")!;
    expect(finding).toHaveAttribute("data-level", "BLOCK");
    expect(finding).toHaveTextContent("Căn cứ: QĐ 1486 Điều 7.3b");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.writes().map(c => c.path)).toEqual(["/v1/registration/enrolments"]);
    expect(api.writes()[0].body).toEqual({ section_ids: ["s3"] });
  });

  it("saves the basket: preview, confirm card, confirmation with an Idempotency-Key", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current(),
      "GET /v1/registration/wishes": () => [],
      "POST /v1/registration/enrolments": () => preview({ preview_id: "pv-en", effects: ["Đăng ký IT3080-01 (IT3080).", "Tổng tín chỉ tính tích lũy sau đăng ký: 29 (giới hạn 13.3–30.0)."] }),
      "POST /v1/registration/previews/pv-en:confirm": () => ({ id: "e2", enrolment_ids: ["e2"] }),
    });
    wrap(<Registration />);
    fireEvent.click(within(await screen.findByRole("row", { name: /IT3080-01/ })).getByRole("button", { name: "Chọn" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu đăng ký" }));
    const card = await dialog();
    expect(within(card).getByText(/Tổng tín chỉ tính tích lũy sau đăng ký: 29/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Lưu đăng ký" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(api.writes()[1]).toMatchObject({ path: "/v1/registration/previews/pv-en:confirm", body: undefined });
    expect(api.writes()[1].headers["Idempotency-Key"]).toBeTruthy();
  });

  it("cancels within the round and asks a reason before a withdrawal in the withdrawal round", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current(),
      "GET /v1/registration/wishes": () => [],
      "DELETE /v1/registration/enrolments/e1": () => preview({ preview_id: "pv-c" }),
      "POST /v1/registration/previews/pv-c:confirm": () => ({ id: "e1", status: "CANCELLED" }),
    });
    wrap(<Registration />);
    fireEvent.click(await screen.findByRole("button", { name: "Hủy đăng ký" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Hủy đăng ký" }));
    await waitFor(() => expect(api.writes().map(c => `${c.method} ${c.path}`)).toEqual([
      "DELETE /v1/registration/enrolments/e1", "POST /v1/registration/previews/pv-c:confirm"]));
    cleanup(); vi.restoreAllMocks();

    const withdraw = { ...open, id: "r4", kind: "WITHDRAW" };
    const api2 = fakeApi({
      "GET /v1/registration/current": () => current({}, { rounds: [withdraw] }),
      "GET /v1/registration/wishes": () => [],
      "POST /v1/registration/withdrawals": () => preview({ preview_id: "pv-w" }),
      "POST /v1/registration/previews/pv-w:confirm": () => ({ id: "w1" }),
    });
    wrap(<Registration />);
    expect(screen.queryByRole("button", { name: "Hủy đăng ký" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Xin rút bớt" }));
    const send = screen.getByRole("button", { name: "Gửi" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "Lý do rút MI2020" }), { target: { value: "Trùng lịch thực tập" } });
    fireEvent.click(send);
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Gửi yêu cầu" }));
    await waitFor(() => expect(api2.writes().map(c => c.path)).toEqual(["/v1/registration/withdrawals", "/v1/registration/previews/pv-w:confirm"]));
    expect(api2.writes()[0].body).toEqual({ enrolment_id: "e1", reason: "Trùng lịch thực tập" });
  });

  it("says when no round is open and when no term is published", async () => {
    fakeApi({ "GET /v1/registration/current": () => current({}, { rounds: [{ ...open, is_open: false, closed_at: "2026-12-13T17:00:00+00:00" }] }), "GET /v1/registration/wishes": () => [] });
    wrap(<Registration />);
    expect(await screen.findByRole("note")).toHaveTextContent("Hiện không có đợt nào đang mở");
    expect(screen.queryByRole("button", { name: "Lưu đăng ký" })).toBeNull();
    cleanup(); vi.restoreAllMocks();
    fakeApi({ "GET /v1/registration/current": () => current({ terms: [] }) });
    wrap(<Registration />);
    expect(await screen.findByText("Chưa có học kỳ nào công bố thời khóa biểu.")).toBeInTheDocument();
  });

  it("tells clashing meetings apart from ones in other weeks", () => {
    const m = (weekday: number, from: number, to: number, weeks: number[]) => ({ id: "", section_id: "", code: "", weekday, period_from: from, period_to: to, room_code: "", weeks, kind: "LT" as const });
    expect(meetingsClash(m(0, 1, 3, [24]), m(0, 3, 4, [24, 25]))).toBe(true);
    expect(meetingsClash(m(0, 1, 3, [24]), m(0, 3, 4, [25]))).toBe(false);
    expect(meetingsClash(m(0, 1, 2, [24]), m(0, 3, 4, [24]))).toBe(false);
  });
});
