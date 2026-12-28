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

describe("TrainingApprovals (Ban Giám hiệu)", () => {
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
    const plan = await screen.findByRole("article", { name: "Kế hoạch năm học 2026–2027" });
    expect(within(plan).getByTestId("week-strip")).toBeInTheDocument();
    expect(within(plan).getByText(/chờ quyết định học kỳ phụ/)).toBeInTheDocument();
    const approve = within(plan).getByRole("button", { name: "Duyệt" });
    fireEvent.click(approve);
    expect(within(plan).getByRole("alert")).toHaveTextContent("Ghi chú cần ít nhất 8 ký tự");
    expect(within(plan).getByRole("textbox", { name: /Ghi chú của Ban Giám hiệu/ })).toHaveFocus();
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban Giám hiệu/ }), { target: { value: "ngắn" } });
    fireEvent.click(approve);
    expect(within(plan).getByRole("alert")).toHaveTextContent("Ghi chú cần ít nhất 8 ký tự");
    expect(api.writes()).toHaveLength(0);
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban Giám hiệu/ }), { target: { value: "Đồng ý kế hoạch" } });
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
    fireEvent.change(within(plan).getByRole("textbox", { name: /Ghi chú của Ban Giám hiệu/ }), { target: { value: "Đồng ý kế hoạch" } });
    fireEvent.click(within(plan).getByRole("button", { name: "Duyệt" }));
    expect(await within(plan).findByText(/còn vướng quy định/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    // the refusal is the finding already listed on the plan, so it is not written twice
    expect(within(plan).getAllByText(/Học kỳ phụ chưa có quyết định\./)).toHaveLength(1);
    const decision = within(plan).getByRole("form", { name: "Quyết định tổ chức học kỳ phụ" });
    expect(within(decision).getByRole("combobox", { name: "Học kỳ phụ" })).toHaveValue("t3");
    fireEvent.change(within(decision).getByRole("textbox", { name: /Nội dung quyết định/ }), { target: { value: "Tổ chức học kỳ hè cho sinh viên học lại" } });
    fireEvent.click(within(decision).getByRole("button", { name: "Ra quyết định" }));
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
    fireEvent.change(within(first).getByRole("textbox", { name: /Ghi chú của Ban Giám hiệu/ }), { target: { value: "Thiếu tuần thi học kỳ II" } });
    fireEvent.click(within(first).getByRole("button", { name: "Trả lại" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Trả lại" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/years/y1:return", "/v1/training/previews/pv-r:confirm"]));
  });

  it("decides the special schedule of a class while no plan is waiting, naming the class by its code", async () => {
    const api = fakeApi({
      "GET /v1/training/approvals": () => [],
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [term({ year_code: "2026-2027" }), term({ id: "t0", code: "HK1", name: "Học kỳ I", status: "FINALIZED" })] })],
      "POST /v1/training/decisions": () => preview({ preview_id: "pv-s", effects: ["Ghi quyết định của Hiệu trưởng về lịch học đặc thù của lớp IT3090-01."] }),
      "POST /v1/training/previews/pv-s:confirm": () => ({ id: "d2" }),
    });
    wrap(<TrainingApprovals />);
    const panel = await screen.findByRole("region", { name: "Lịch học đặc thù" });
    fireEvent.click(within(panel).getByRole("button", { name: "Ra quyết định cho một lớp" }));
    const form = within(panel).getByRole("form", { name: "Quyết định lịch học đặc thù" });
    expect(within(form).getByRole("combobox", { name: "Học kỳ" })).toHaveValue("t1");  // the only term that is not final
    fireEvent.change(within(form).getByRole("textbox", { name: "Mã lớp học phần" }), { target: { value: " IT3090-01 " } });
    fireEvent.change(within(form).getByRole("textbox", { name: /Nội dung quyết định/ }), { target: { value: "Cho học tập trung ở phòng thí nghiệm" } });
    fireEvent.click(within(form).getByRole("button", { name: "Ra quyết định" }));
    const card = await dialog();
    expect(within(card).getByText("Học kỳ II năm học 2026–2027")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Ra quyết định" }));
    expect(await within(panel).findByText("Đã ghi quyết định cho lớp IT3090-01.")).toBeInTheDocument();
    expect(api.writes()[0].body).toEqual({ kind: "SPECIAL_SCHEDULE", term_id: "t1", section_code: "IT3090-01", note: "Cho học tập trung ở phòng thí nghiệm" });
  });

  it("tells the board why an approved plan comes back, or why it was returned last time", async () => {
    fakeApi({ "GET /v1/training/approvals": () => [submitted({ amends_id: "y0", decision_note: "Lùi học kỳ I một tuần", decided_at: null }),
      submitted({ id: "y2", code: "2027-2028", decision_note: "Thiếu tuần thi", decided_at: "2026-06-02T02:00:00+00:00" })], "GET /v1/training/years": () => [] });
    wrap(<TrainingApprovals />);
    const [first, second] = await screen.findAllByRole("article");
    expect(first).toHaveTextContent("Kế hoạch đã duyệt được điều chỉnh vì: Lùi học kỳ I một tuần");
    expect(second).toHaveTextContent("Lần trước trả lại vì: Thiếu tuần thi");
  });

  it("shows the empty and the forbidden states", async () => {
    fakeApi({ "GET /v1/training/approvals": () => [], "GET /v1/training/years": () => ({ items: [year({ status: "APPROVED", decision_note: "Đồng ý kế hoạch", terms: [term()] }), year({ id: "y0", code: "2025-2026", status: "DRAFT", terms: [] })] }) });
    wrap(<TrainingApprovals />);
    expect(await screen.findByRole("heading", { name: "Không có kế hoạch nào đang chờ duyệt" })).toBeInTheDocument();
    // the plans in force stay readable; a draft is not one of them
    expect(within(await screen.findByRole("region", { name: "Kế hoạch đã duyệt 2026–2027" })).getByText(/Đồng ý kế hoạch/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Kế hoạch đã duyệt 2025-2026" })).toBeNull();
    cleanup(); vi.restoreAllMocks();
    fakeApi({ "GET /v1/training/approvals": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "x" } }) });
    wrap(<TrainingApprovals />);
    expect(await screen.findByText(/Trang này dành cho Ban Giám hiệu/)).toBeInTheDocument();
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
    const sections = await screen.findByRole("region", { name: "Lớp cần phân công" });
    expect(within(sections).getByRole("heading", { name: "1 lớp chưa có giảng viên" })).toBeInTheDocument();
    expect(within(sections).getByText("2 lớp học phần của bộ môn CNPM trong học kỳ II.")).toBeInTheDocument();
    // only the classes that wait are listed first; the other one is one tap away
    expect(within(sections).queryByText(/IT3090-02/)).toBeNull();
    const lecturers = screen.getByRole("region", { name: "Lịch bận của giảng viên" });
    // hours and sections come from the API, and the busy list covers other departments too
    const row = within(lecturers).getByText("TS. Lê Minh Châu").closest("details")!;
    expect(row).toHaveTextContent("2 lớp, 21,5 giờ chuẩn");
    expect(row).toHaveTextContent("Thứ Hai tiết 2–4, tuần 24–25IT3090-02, bộ môn CNPM");
    expect(row).toHaveTextContent("Thứ Năm tiết 1–2, tuần 24MI1010-01, bộ môn TOAN");
    fireEvent.click(within(sections).getByRole("button", { name: "Phân công cho lớp IT3090-01" }));
    const form = within(sections).getByRole("form", { name: "Chọn giảng viên cho lớp IT3090-01" });
    // the free lecturer comes first, the clash of the other one is named before anything is sent
    expect(within(form).getAllByRole("radio").map(radio => radio.closest("label")!.textContent)).toEqual([
      "ThS. Phạm Thu Hà0 lớp, 0 giờ chuẩnKhông trùng giờ",
      "TS. Lê Minh Châu2 lớp, 21,5 giờ chuẩnTrùng giờ: Thứ Hai tiết 2–4, tuần 24–25 (IT3090-02)",
    ]);
    fireEvent.click(within(form).getByRole("button", { name: "Phân công" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Chọn một giảng viên trước.");
    expect(api.writes()).toHaveLength(0);
    fireEvent.click(within(form).getByRole("radio", { name: /TS\. Lê Minh Châu/ }));
    fireEvent.click(within(form).getByRole("button", { name: "Phân công" }));
    expect(await screen.findByText("Giảng viên trùng giờ")).toBeInTheDocument();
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
    fireEvent.click(await screen.findByRole("button", { name: "Phân công cho lớp IT3090-01" }));
    const form = screen.getByRole("form", { name: "Chọn giảng viên cho lớp IT3090-01" });
    fireEvent.click(within(form).getByRole("radio", { name: /ThS\. Phạm Thu Hà/ }));
    fireEvent.click(within(form).getByRole("button", { name: "Phân công" }));
    const card = await dialog();
    expect(within(card).getByText("ThS. Phạm Thu Hà")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Phân công" }));
    await waitFor(() => expect(api.writes().at(-1)).toMatchObject({ path: "/v1/training/previews/pv-ok:confirm" }));
  });
});

describe("TeachingAssignments in a running term", () => {
  it("offers the office only lecturers of the department of the course", async () => {
    const lecturer = (subject_id: string, display_name: string, department_code: string | null) => ({ subject_id, display_name, department_code, sections: 0, teaching_hours: 0, busy: [] });
    fakeApi({ "GET /v1/training/assignments\\?term=t1": () => ({ term_id: "t1", term: "Học kỳ I", term_status: "PLANNING", scope: "ALL", departments: [],
      sections: [section({ department_code: "CNPM" })], lecturers: [lecturer("gv2", "ThS. Phạm Thu Hà", "CNPM"), lecturer("gv8", "TS. Vũ Đức Toàn", "TOAN"), lecturer("gv9", "Tài khoản thử", null)] }) });
    wrap(<TeachingAssignments termId="t1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Phân công cho lớp IT3090-01" }));
    const offered = within(screen.getByRole("form", { name: "Chọn giảng viên cho lớp IT3090-01" })).getAllByRole("radio");
    expect(offered.map(r => r.closest("label")!.querySelector("strong")!.textContent)).toEqual(["ThS. Phạm Thu Hà"]);
  });

  it("hands a class over from its next lesson with a reason, and offers nothing for a class that is over", async () => {
    const lesson = (weeks: number[]) => [{ id: "m1", section_id: "s1", code: "B1", weekday: 0, period_from: 1, period_to: 3, room_code: "H3-301", weeks, kind: "LT" as const }];
    const taught = { lecturer_subject_id: "gv1", lecturer_name: "TS. Lê Minh Châu" };
    const api = fakeApi({
      "GET /v1/training/assignments\\?term=t1": () => ({
        term_id: "t1", term: "Học kỳ I", term_status: "FINALIZED", from_week: 5, scope: "MEMBER", departments: ["CNPM"],
        sections: [section({ ...taught, meetings: lesson([4, 5, 6]) }), section({ id: "s3", section_code: "IT3090-03", ...taught, meetings: lesson([1, 2]) })],
        lecturers: [{ subject_id: "gv2", display_name: "ThS. Phạm Thu Hà", department_code: "CNPM", sections: 1, teaching_hours: 3,
          busy: [{ section_id: "s9", section_code: "IT1010-01", course_code: "IT1010", department_code: "CNPM", meeting_id: "m9", weekday: 0, period_from: 1, period_to: 3, weeks: [4], room_code: "H1-101", kind: "LT" }] }],
      }),
      "POST /v1/training/sections/s1/assignment": () => preview({ preview_id: "pv-run" }),
    });
    wrap(<TeachingAssignments termId="t1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Đổi giảng viên cho lớp IT3090-01" }));
    expect(screen.queryByRole("button", { name: "Đổi giảng viên cho lớp IT3090-03" })).toBeNull();
    const form = screen.getByRole("form", { name: "Chọn giảng viên cho lớp IT3090-01" });
    expect(form).toHaveTextContent("Không trùng giờ"); // the clash of week 4 is over
    fireEvent.click(within(form).getByRole("radio", { name: /ThS\. Phạm Thu Hà/ }));
    fireEvent.click(within(form).getByRole("button", { name: "Đổi giảng viên" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Ghi lý do, ít nhất 8 ký tự.");
    fireEvent.change(within(form).getByLabelText(/Lý do/), { target: { value: "Thầy nghỉ ốm dài ngày" } });
    fireEvent.click(within(form).getByRole("button", { name: "Đổi giảng viên" }));
    await dialog();
    expect(api.writes()[0].body).toEqual({ lecturer_subject_id: "gv2", reason: "Thầy nghỉ ốm dài ngày" });
  });
});

describe("TeachingAssignments without a term", () => {
  it("asks the API for the default term, shows which term it chose and lets the head pick another one", async () => {
    const api = fakeApi({
      "GET /v1/training/assignments": () => ({ term_id: "t1", term: "Học kỳ II", term_status: "PLANNING", scope: "MEMBER", departments: ["CNPM"], sections: [], lecturers: [] }),
      "GET /v1/training/assignments\\?term=t3": () => ({ term_id: "t3", term: "Học kỳ III", term_status: "PLANNING", scope: "MEMBER", departments: ["CNPM"], department_names: { CNPM: "Bộ môn Công nghệ phần mềm (mô phỏng)" }, sections: [], lecturers: [] }),
      "GET /v1/training/years": () => ({ items: [year({ status: "APPROVED", terms: [term(), term({ id: "t3", code: "HK3", name: "Học kỳ III" })] })] }),
    });
    wrap(<TeachingAssignments />);
    expect(await screen.findByText("0 lớp học phần của bộ môn CNPM trong học kỳ II.")).toBeInTheDocument();
    expect(screen.queryByText(/Mở trang này từ liên kết/)).toBeNull();
    const picker = await screen.findByRole("combobox", { name: "Học kỳ" });
    expect(picker).toHaveValue("t1");
    fireEvent.change(picker, { target: { value: "t3" } });
    expect(await screen.findByText("0 lớp học phần của bộ môn Công nghệ phần mềm trong học kỳ III.")).toBeInTheDocument();
    expect(api.calls.filter(c => c.path.startsWith("/v1/training/assignments")).map(c => c.path)).toEqual(["/v1/training/assignments", "/v1/training/assignments?term=t3"]);
  });

  it("still shows the default term when the head cannot list the years", async () => {
    fakeApi({
      "GET /v1/training/assignments": () => ({ term_id: "t1", term: "Học kỳ II", scope: "MEMBER", departments: ["CNPM"], sections: [section()], lecturers: [] }),
      "GET /v1/training/years": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "x" } }),
    });
    wrap(<TeachingAssignments />);
    expect(await screen.findByText("1 lớp học phần của bộ môn CNPM trong học kỳ II.")).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Học kỳ" })).toBeNull();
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

  it("says why a student whose fee came late cannot register", async () => {
    fakeApi({ "GET /v1/registration/current": () => current({}, { hold: { note: "Nợ học phí HK1, liên hệ phòng 201", since: "2026-12-20T03:00:00+00:00", basis: "QĐ 1486 Điều 19.4" } }), "GET /v1/registration/wishes": () => [] });
    wrap(<Registration />);
    const note = await screen.findByRole("note", { name: "Đang dừng đăng ký" });
    expect(note).toHaveTextContent(/vì học phí nộp muộn so với thời hạn \(QĐ 1486 Điều 19\.4\)/);
    expect(note).toHaveTextContent("Nợ học phí HK1, liên hệ phòng 201");
  });

  it("shows the credit bar with current, minimum and maximum, and flags what would go above the maximum", async () => {
    fakeApi({ "GET /v1/registration/current": () => current(), "GET /v1/registration/wishes": () => [] });
    wrap(<Registration />);
    const bar = await screen.findByTestId("credit-bar");
    expect(bar).toHaveTextContent("27 tín chỉ");
    expect(bar).toHaveTextContent("Tối thiểu 13,3, tối đa 30 tín chỉ (QĐ 1486 Điều 7.3)");
    expect(bar).toHaveAttribute("data-state", "ok");
    expect(within(bar).getByRole("meter")).toHaveAttribute("aria-valuenow", "27");
    fireEvent.click(screen.getByRole("button", { name: "Chọn lớp IT3090-01" }));
    expect(screen.getByTestId("credit-bar")).toHaveAttribute("data-state", "above");
    expect(screen.getByTestId("credit-bar")).toHaveTextContent("đang chọn thêm 4");
    expect(screen.getByText("Vượt mức tối đa")).toBeInTheDocument();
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
    const row = await screen.findByRole("listitem", { name: "IT3080-01" });
    expect(row).toHaveTextContent("Thứ Năm, 12:30 – 15:10, phòng H3-301");
    // seats are spelled out, so "48/60" cannot be mistaken for a full section
    expect(screen.getByRole("listitem", { name: "IT3090-01" })).toHaveTextContent("Còn 48/60 chỗ");
    fireEvent.click(within(row).getByRole("button", { name: /^Chọn/ }));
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
    expect(await screen.findByRole("listitem", { name: "IT3090-01" })).toHaveTextContent("Còn 35/35 chỗ");
    const full = screen.getByRole("listitem", { name: "IT3090-02" });
    expect(full).toHaveTextContent("Hết chỗ (35)");
    expect(within(full).queryByRole("button", { name: /^Chọn/ })).toBeNull();
  });

  it("changes class in one confirmation, and lets a student wait for a full class", async () => {
    const other = (over: Record<string, unknown>) => section({ course_code: "MI2020", course_name: "Xác suất thống kê", status: "OPEN", ...over });
    const seat = { id: "m8", section_id: "s8", code: "B1", weekday: 4, period_from: 1, period_to: 3, room_code: "H3-102", weeks: [24], kind: "LT" };
    const lessons = [section({ id: "s9", course_code: "MI2020", section_code: "MI2020-01", status: "OPEN" }), other({ id: "s8", section_code: "MI2020-02", capacity: 40, seats_left: 4, meetings: [seat] }),
      other({ id: "s7", section_code: "MI2020-03", capacity: 40, seats_left: 0, waiting: 2 })];
    let queue: unknown[] = [];
    const api = fakeApi({
      "GET /v1/registration/current": () => current({}, { sections: lessons, queue }),
      "GET /v1/registration/wishes": () => [],
      "POST /v1/registration/enrolments/e1:swap": () => preview({ preview_id: "pv-s", effects: ["Đổi Xác suất thống kê từ lớp MI2020-01 sang lớp MI2020-02."] }),
      "POST /v1/registration/queue": () => preview({ preview_id: "pv-q", effects: ["Bạn là người thứ 3 trong danh sách."] }),
      "DELETE /v1/registration/queue/q1": () => preview({ preview_id: "pv-l" }),
      "POST /v1/registration/previews/pv-.:confirm": () => ({ id: "x" }),
    });
    wrap(<Registration />);
    fireEvent.click(await screen.findByRole("button", { name: "Đổi lớp Xác suất thống kê" }));
    const others = screen.getByRole("region", { name: "Lớp khác của Xác suất thống kê" });
    expect(within(others).getAllByRole("listitem").map(x => x.getAttribute("aria-label"))).toEqual(["MI2020-02", "MI2020-03"]);
    expect(within(others).getByRole("listitem", { name: "MI2020-03" })).toHaveTextContent("Hết chỗ (40), 2 người chờ");
    fireEvent.click(within(others).getByRole("button", { name: "Đổi sang lớp này MI2020-02" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Đổi lớp" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(api.writes()[0]).toMatchObject({ path: "/v1/registration/enrolments/e1:swap", body: { section_id: "s8" } });
    queue = [{ id: "q1", section_id: "s7", section_code: "MI2020-03", course_code: "MI2020", course_name: "Xác suất thống kê", position: 3 }];
    await waitFor(() => expect(screen.queryByRole("region", { name: "Lớp khác của Xác suất thống kê" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Đổi lớp Xác suất thống kê" }));
    fireEvent.click(screen.getByRole("button", { name: "Chờ chỗ lớp MI2020-03" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Vào danh sách chờ" }));
    const line = await screen.findByRole("listitem", { name: "Chờ MI2020-03" });
    expect(line).toHaveTextContent("bạn là người thứ 3");
    fireEvent.click(within(line).getByRole("button", { name: "Thôi chờ lớp MI2020-03" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Thôi chờ" }));
    await waitFor(() => expect(api.writes().map(c => `${c.method} ${c.path}`).slice(-2)).toEqual(["DELETE /v1/registration/queue/q1", "POST /v1/registration/previews/pv-l:confirm"]));
  });

  it("does not promise a last day that has passed", async () => {
    fakeApi({ "GET /v1/registration/current": () => current({}, { rounds: [{ ...open, planned_to: "2020-01-02" }, { ...open, id: "r2", kind: "WITHDRAW", planned_to: "2099-01-02" }] }), "GET /v1/registration/wishes": () => [] });
    wrap(<Registration />);
    expect(await screen.findByText(/vẫn đang mở\. Kế hoạch là đến hết ngày 02\/01\/2020/)).toBeInTheDocument();
    expect(screen.getByText(/đang mở, dự kiến đến hết ngày 02\/01\/2099/)).toBeInTheDocument();
  });

  it("refuses the save on a BLOCK finding from the server and shows it with its clause, without a confirm card", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current(),
      "GET /v1/registration/wishes": () => [],
      "POST /v1/registration/enrolments": () => preview({ can_confirm: false, findings: [
        { code: "CREDITS_ABOVE_MAX", level: "BLOCK", message: "Tổng 31 tín chỉ vượt mức tối đa 30 tín chỉ.", basis: "QĐ 1486 Điều 7.3b", ref: "SIM-SV-0001" }] }),
    });
    wrap(<Registration />);
    expect(screen.queryByRole("button", { name: "Lưu đăng ký" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Chọn lớp IT3080-01" }));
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
      "POST /v1/registration/enrolments": () => preview({ preview_id: "pv-en", effects: ["Đăng ký Mạng máy tính, lớp IT3080-01.", "Sau khi lưu bạn có 29 tín chỉ (giới hạn 13,3–30)."] }),
      "POST /v1/registration/previews/pv-en:confirm": () => ({ id: "e2", enrolment_ids: ["e2"] }),
    });
    wrap(<Registration />);
    expect(screen.queryByRole("button", { name: "Lưu đăng ký" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Chọn lớp IT3080-01" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu đăng ký" }));
    const card = await dialog();
    expect(within(card).getByText(/Sau khi lưu bạn có 29 tín chỉ/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Lưu đăng ký" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(api.writes()[1]).toMatchObject({ path: "/v1/registration/previews/pv-en:confirm", body: undefined });
    expect(api.writes()[1].headers["Idempotency-Key"]).toBeTruthy();
  });

  it("takes back a withdrawal request and a wish the office has not answered", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current({}, { rounds: [], enrolments: [{ id: "e1", section_id: "s9", section_code: "MI2020-01", course_code: "MI2020",
        course_name: "Xác suất thống kê", credits: 3, status: "ACTIVE", counts_toward_credits: 1, withdrawal_status: "PENDING", withdrawal_id: "w1" }] }),
      "GET /v1/registration/wishes": () => [{ id: "v1", term_id: "t1", course_code: "IT3080", course_name: "Mạng máy tính", status: "OPEN" },
        { id: "v2", term_id: "t1", course_code: "IT3100", status: "DECLINED" }],
      "DELETE /v1/registration/withdrawals/w1": () => preview({ preview_id: "pv-r" }),
      "DELETE /v1/registration/wishes/v1": () => preview({ preview_id: "pv-v" }),
      "POST /v1/registration/previews/pv-.:confirm": () => ({ retracted: true }),
    });
    wrap(<Registration />);
    fireEvent.click(await screen.findByRole("button", { name: "Rút lại yêu cầu Xác suất thống kê" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Rút lại yêu cầu" }));
    await waitFor(() => expect(api.writes()).toHaveLength(2));
    expect(screen.getAllByRole("button", { name: /^Rút lại nguyện vọng/ })).toHaveLength(1); // the declined one is answered
    fireEvent.click(screen.getByRole("button", { name: "Rút lại nguyện vọng Mạng máy tính (IT3080)" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Rút lại nguyện vọng" }));
    await waitFor(() => expect(api.writes().map(c => `${c.method} ${c.path}`)).toEqual([
      "DELETE /v1/registration/withdrawals/w1", "POST /v1/registration/previews/pv-r:confirm",
      "DELETE /v1/registration/wishes/v1", "POST /v1/registration/previews/pv-v:confirm"]));
  });

  it("cancels within the round and asks a reason before a withdrawal in the withdrawal round", async () => {
    const api = fakeApi({
      "GET /v1/registration/current": () => current(),
      "GET /v1/registration/wishes": () => [],
      "DELETE /v1/registration/enrolments/e1": () => preview({ preview_id: "pv-c" }),
      "POST /v1/registration/previews/pv-c:confirm": () => ({ id: "e1", status: "CANCELLED" }),
    });
    wrap(<Registration />);
    fireEvent.click(await screen.findByRole("button", { name: "Hủy đăng ký Xác suất thống kê" }));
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
    expect(screen.queryByRole("button", { name: /^Hủy đăng ký/ })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Xin rút bớt Xác suất thống kê" }));
    const send = screen.getByRole("button", { name: "Gửi yêu cầu" });
    fireEvent.click(send);
    expect(await screen.findByRole("alert")).toHaveTextContent("ít nhất 8 ký tự");
    expect(api2.writes()).toEqual([]);
    fireEvent.change(screen.getByRole("textbox", { name: "Lý do rút Xác suất thống kê" }), { target: { value: "Trùng lịch thực tập" } });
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
