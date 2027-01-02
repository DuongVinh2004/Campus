import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { Assignment, ExamList, Programme, StudyWarning, Submissions } from "@/lib/study-api";
import { fakeApi, preview } from "../training/test-api";
import { TeachingChanges } from "../training/TeachingChanges";
import { AdvisingHome } from "./Advising";
import { AppealsPanel } from "./Appeals";
import { AssignmentsPanel } from "./AssignmentsPanel";
import { BoardWeek } from "./BoardWeek";
import { ExamsHome } from "./ExamsHome";
import { ProgrammeView } from "./ProgrammeView";
import { classDetail, markSheet, recordPreview } from "./test-data";

const here = vi.hoisted(() => ({ query: "", roles: ["STUDENT"] }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/", useSearchParams: () => new URLSearchParams(here.query) }));
vi.mock("@/lib/shell-actor", async original => ({ ...(await original<object>()), useShellActor: () => ({ roles: here.roles, loaded: true }) }));
vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useFeature: () => true }));
beforeEach(() => { Object.assign(here, { query: "", roles: ["STUDENT"] }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const show = (node: React.ReactNode) => render(<ConfirmProvider>{node}</ConfirmProvider>);
const confirm = async (name: string) => fireEvent.click(within(await screen.findByRole("dialog", { name: /\?$/ })).getByRole("button", { name }));
const last = (calls: { method: string; path: string; body?: unknown }[], path: string) => calls.filter(c => c.path === path).at(-1)?.body as { action: string; payload: Record<string, unknown> };

const warning = (over: Partial<StudyWarning> = {}): StudyWarning => ({ status: "TOUCHED", term_name: "Học kỳ 1", year_code: "2026-2027", waiting: 0, registered_credits: 17, failed_credits: 11, debt_credits: 11, term_average_x100: 75,
  total_average_x100: 75, year_level: 1, first_term: true, basis: "QĐ 1486 Điều 11.1", conditions: [{ code: "FAILED_RATIO", limit: 50, op: ">", value: 64.7059, touched: true }, { code: "DEBT", limit: 24, op: ">", value: 11, touched: false },
    { code: "TERM_AVERAGE", limit: 0.8, op: "<", value: 0.75, touched: true }, { code: "TOTAL_AVERAGE", limit: 1.2, op: "<", value: null, touched: null }], ...over });
const programme = (over: Partial<Programme> = {}): Programme => ({ programme: { name: "Chương trình thử", cohort: "K66", semesters: 9, total_credits: 150, simulated: true }, earned_credits: 30, total_credits: 150, percent: 20, required_left: 110,
  average_x100: 245, rank: "Trung bình", year_level: 1, semester_now: 2, failed: 1, behind: 1, outside: [], warning: warning(), advisor: { display_name: "Cô Cố Vấn", department_code: "BM", contact: "" }, semesters: [
    { semester_no: 1, items: [{ course_code: "A1", course_name: "Giải tích", credits: 3, required: true, counts: true, state: "FAILED", letter: "F", score_x10: 30, behind: true }] },
    { semester_no: 2, items: [{ course_code: "B1", course_name: "Đại số", credits: 3, required: false, counts: true, state: "STUDYING", letter: null, score_x10: null, behind: false }] }], ...over });

it("tells how far a student is, which conditions are met with whose figures, and that it is no decision", () => {
  show(<ProgrammeView data={programme()} own />);
  expect(screen.getByText("30/150")).toBeTruthy();
  expect(screen.getByRole("meter", { name: "Tiến độ" }).getAttribute("aria-valuenow")).toBe("20");
  const row = (name: string) => screen.getByRole("rowheader", { name }).closest("tr")!.textContent.replace(/\u00a0/g, " ");
  expect(row("Tín chỉ không đạt trong học kỳ")).toContain("64,7%");
  expect(row("Trung bình học kỳ")).toMatch(/0,75.*dưới 0,80.*Chạm/);
  expect(row("Tín chỉ nợ đọng")).toMatch(/11 tín chỉ.*trên 24 tín chỉ.*Chưa tới mức/);
  expect(row("Trung bình tích lũy")).toContain("Chưa biết");
  expect(screen.getByText(/quyết định cảnh báo học tập là của trường/)).toBeTruthy();
  expect(screen.queryByText(/bị cảnh báo học tập/i)).toBeNull();
  expect(screen.getByText("Cố vấn chưa ghi cách liên hệ")).toBeTruthy();
  expect(screen.getByText("Học kỳ 2").closest("details")!.open).toBe(true);
});

it("does not conclude while results are missing, and says so when there is no programme", () => {
  show(<ProgrammeView data={programme({ warning: warning({ status: "OPEN", waiting: 3, conditions: [] }), programme: null, total_credits: null, percent: null, required_left: null, semesters: [] })} own />);
  expect(screen.getByText("Chưa đủ kết quả để xét")).toBeTruthy();
  expect(screen.getByText(/Còn 3 học phần/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: /Chưa có chương trình đào tạo/ })).toBeTruthy();
});

it("lets the office change an advisor only with a reason, and a lecturer without a class reads why the page is empty", async () => {
  here.roles = ["TRAINING_OFFICER"];
  const advisor = { subject_id: "g1", display_name: "Cô A", active: true, contact: "", since: "2026-09-01T00:00:00+00:00", mine: false };
  const api = fakeApi({ "GET /v1/advising/classes": () => ({ items: [{ class_code: "66IT1", students: 40, program_code: "CNTT", cohort: "K66", advisor }], can_assign: true, all_classes: true, lecturers: [{ subject_id: "g1", display_name: "Cô A" }, { subject_id: "g2", display_name: "Thầy B", department_code: "BM" }] }),
    "POST /v1/advising/previews": () => recordPreview(), "POST /v1/advising/previews/pv-1:confirm": () => ({ message: "" }) });
  show(<AdvisingHome />);
  fireEvent.click(await screen.findByRole("button", { name: /Đổi cố vấn/ }));
  fireEvent.change(screen.getByLabelText("Giảng viên"), { target: { value: "g2" } });
  fireEvent.click(screen.getByRole("button", { name: "Phân công" }));
  expect(screen.getByRole("alert").textContent).toContain("lý do");
  fireEvent.change(screen.getByLabelText(/^Lý do/), { target: { value: "Cô A đi công tác" } });
  fireEvent.click(screen.getByRole("button", { name: "Phân công" }));
  await confirm("Phân công");
  await waitFor(() => expect(last(api.calls, "/v1/advising/previews").payload).toEqual({ class_code: "66IT1", subject_id: "g2", reason: "Cô A đi công tác" }));
  cleanup();
  here.roles = ["LECTURER"];
  fakeApi({ "GET /v1/advising/classes": () => ({ items: [], can_assign: false, all_classes: false, lecturers: [] }) });
  show(<AdvisingHome />);
  expect(await screen.findByText(/chưa được phân công làm cố vấn/)).toBeTruthy();
});

const head = { id: "a1", section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", title: "Bài 1", due_at: "2030-01-05T16:00:00+00:00", late_until: null, late_penalty_pct: 0, status: "OPEN" as const, status_label: "Đang giao", phase: "ON_TIME" as const,
  component_key: "qt", weight: 1, revision: 3 };
const task = (over: Partial<Assignment> = {}): Assignment => ({ ...head, instructions: "Câu 1\nCâu 2", max_attempts: 3, accepts_text: true, accepts_files: true, opened_at: null, note: "", limits: { files: 2, file_bytes: 1000, text: 20000, kinds: "PDF" },
  can: { manage: false, submit: true }, why_not: null, waiting_files: [], submissions: [], mark: null, mine: { attempts: 0, submitted_at: null, late: false, score_x10: null, returned_at: null }, ...over });
const student = classDetail({ relation: "STUDIES", can: { assignments: true } });
const teacher = classDetail({ can: { assignments: true, set_assignments: true, enter_grades: true } });

it("hands in text and a scanned file, refuses an empty hand-in and a file that is too large", async () => {
  const kept = { id: "f1", filename: "bai.pdf", media_type: "application/pdf", byte_size: 9, created_at: "", download_url: "/v1/assignments/files/f1" };
  const api = fakeApi({ "GET /v1/assignments/a1": () => task(), "POST /v1/assignments/a1/files": () => kept, "POST /v1/assignments/previews": () => recordPreview(), "POST /v1/assignments/previews/pv-1:confirm": () => ({ message: "" }) });
  show(<AssignmentsPanel section={student} open="a1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Nộp bài" }));
  expect(screen.getByRole("alert").textContent).toContain("Gõ bài làm hoặc thêm");
  const input = screen.getByLabelText("Tệp bài làm");
  fireEvent.change(input, { target: { files: [new File(["x".repeat(2000)], "to.pdf")] } });
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("to.pdf lớn hơn"));
  fireEvent.change(input, { target: { files: [new File(["%PDF bai"], "bài.pdf")] } });
  expect(await screen.findByText("bai.pdf")).toBeTruthy();
  expect(api.calls.find(c => c.path.endsWith("/files"))!.headers["X-File-Name"]).toBe(encodeURIComponent("bài.pdf"));
  fireEvent.change(screen.getByLabelText("Bài làm"), { target: { value: "Lời giải" } });
  fireEvent.click(screen.getByRole("button", { name: "Nộp bài" }));
  await confirm("Nộp bài");
  await waitFor(() => expect(last(api.calls, "/v1/assignments/previews")).toEqual({ action: "assignment.submit", payload: { assignment_id: "a1", body: "Lời giải", file_ids: ["f1"] } }));
});

it("shows the mark only when the work came back, with what was taken off", async () => {
  fakeApi({ "GET /v1/assignments/a1": () => task({ can: { manage: false, submit: false }, late_penalty_pct: 20, late_until: head.due_at, mark: { score_x10: 72, before_penalty_x10: 90, feedback: "Tốt", attempt: 1, returned_at: "2026-12-20T03:00:00+00:00" } }) });
  show(<AssignmentsPanel section={student} open="a1" />);
  expect(await screen.findByText("7,2")).toBeTruthy();
  expect(screen.getByText(/9,0 trước khi trừ 20%/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Nộp bài" })).toBeNull();
  cleanup();
  fakeApi({ "GET /v1/assignments/a1": () => task() }); // the server sends no mark before that
  show(<AssignmentsPanel section={student} open="a1" />);
  expect(await screen.findByRole("button", { name: "Nộp bài" })).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Kết quả" })).toBeNull();
});

it("shows what was handed in before the form that hands it in once more, and keeps that form folded", async () => {
  const sent = [{ attempt: 1, body: "Lời giải", submitted_at: "2026-12-27T01:00:00+00:00", late: false, files: [] }];
  fakeApi({ "GET /v1/assignments/a1": () => task({ submissions: sent }) });
  show(<AssignmentsPanel section={student} open="a1" />);
  const handed = await screen.findByText("Lời giải"), again = screen.getByText("Nộp lại");
  expect(handed.compareDocumentPosition(again) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const fold = again.closest("details")!;
  expect(fold.open).toBe(false);
  expect(fold).toHaveTextContent("Đã nộp 1/3 lần.");
});

const submissions = (over: Partial<Submissions> = {}): Submissions => ({ ...head, counts: { students: 2, submitted: 1, marked: 0, returned: 0, to_mark: 1 }, components: [{ key: "qt", label: "Điểm quá trình", weight_pct: 40 }], items: [
  { no: 1, student_code: "SIM-1", display_name: "Sinh viên 1", class_code: "66", attempts: 2, submission: { attempt: 2, body: "Bài làm", submitted_at: "2026-12-20T03:00:00+00:00", late: false, files: [] }, score_x10: null, counted_x10: null, feedback: "", returned_at: null, newer: false },
  { no: 2, student_code: "SIM-2", display_name: "Sinh viên 2", class_code: "66", attempts: 0, submission: null, score_x10: null, counted_x10: null, feedback: "", returned_at: null, newer: false }], ...over });

it("saves marks with the attempt that was read, and keeps what was typed when the API refuses", async () => {
  const problem = recordPreview({ can_confirm: false, problems: [{ code: "NEWER_ATTEMPT", ref: "SIM-1", message: "SIM-1: vừa nộp lại lần 3." }] });
  const api = fakeApi({ "GET /v1/assignments/a1": () => task({ can: { manage: true, submit: false } }), "GET /v1/assignments/a1/submissions": () => submissions(), "GET /v1/grades/sections/s1": () => markSheet(), "POST /v1/assignments/previews": () => problem });
  show(<AssignmentsPanel section={teacher} open="a1" />);
  const mark = await screen.findByLabelText("Điểm của Sinh viên 1");
  expect(screen.queryByLabelText("Điểm của Sinh viên 2")).toBeNull(); // the ones to mark come first
  expect(screen.getByRole("group", { name: "Lưu điểm và trả bài" }).textContent).toBe("1 bài đang chờ chấm."); // not that all is marked and returned
  fireEvent.change(mark, { target: { value: "8.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(last(api.calls, "/v1/assignments/previews")).toEqual({ action: "assignment.mark", payload: { id: "a1", revision: 3, marks: [{ student_code: "SIM-1", value: "8.5", feedback: "", attempt: 2 }] } }));
  expect((await screen.findAllByText(/vừa nộp lại lần 3/)).length).toBeGreaterThan(0);
  expect((screen.getByLabelText("Điểm của Sinh viên 1") as HTMLInputElement).value).toBe("8.5");
});

it("keeps what was typed for another student while the marks were being saved", async () => {
  let stored = submissions(), go = () => {};
  const api = fakeApi({ "GET /v1/assignments/a1": () => task({ can: { manage: true, submit: false } }), "GET /v1/assignments/a1/submissions": () => stored, "GET /v1/grades/sections/s1": () => markSheet(),
    "POST /v1/assignments/previews": () => recordPreview(), "POST /v1/assignments/previews/pv-1:confirm": () => { stored = submissions({ revision: 4, items: stored.items.map((row, n) => n ? row : { ...row, score_x10: 80, counted_x10: 80 }) }); return { message: "" }; } });
  const answered = api.spy.getMockImplementation()!, held = new Promise<void>(resolve => { go = resolve; });
  api.spy.mockImplementation(async (input, init) => { if (String(input).includes(":confirm")) await held; return answered(input, init); });
  show(<AssignmentsPanel section={teacher} open="a1" />);
  fireEvent.change(await screen.findByLabelText("Điểm của Sinh viên 1"), { target: { value: "8" } });
  fireEvent.click(screen.getByRole("button", { name: /^Cả lớp/ }));
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(api.spy.mock.calls.some(([input]) => String(input).includes(":confirm"))).toBe(true));
  fireEvent.change(screen.getByLabelText("Nhận xét cho Sinh viên 2"), { target: { value: "Nhắc nộp bài" } });
  go();
  await screen.findByText("1 điểm hoặc nhận xét chưa lưu.");
  expect((screen.getByLabelText("Nhận xét cho Sinh viên 2") as HTMLTextAreaElement).value).toBe("Nhắc nộp bài");
  expect((screen.getByLabelText("Điểm của Sinh viên 1") as HTMLInputElement).value).toBe("8,0");
});

it("takes over what somebody else saved, except what was typed here, and never moves a mark to another attempt", async () => {
  const fresh = submissions();
  const [first, ...rest] = fresh.items;
  let saved = false;
  const api = fakeApi({ "GET /v1/assignments/a1": () => task({ can: { manage: true, submit: false } }), "GET /v1/grades/sections/s1": () => markSheet(),
    "GET /v1/assignments/a1/submissions": () => saved ? { ...fresh, revision: 4, items: [{ ...first, feedback: "Lưu ở nơi khác", submission: { ...first.submission!, attempt: 3 } }, ...rest] } : fresh,
    "POST /v1/assignments/previews": () => ({ status: 409, body: { status: 409, code: "STALE_ASSIGNMENT", detail: "Điểm bài tập vừa được lưu ở nơi khác." } }) });
  show(<AssignmentsPanel section={teacher} open="a1" />);
  fireEvent.change(await screen.findByLabelText("Điểm của Sinh viên 1"), { target: { value: "6" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  saved = true;
  fireEvent.click(await screen.findByRole("button", { name: /Tải bài và điểm mới/ }));
  await waitFor(() => expect((screen.getByLabelText("Nhận xét cho Sinh viên 1") as HTMLTextAreaElement).value).toBe("Lưu ở nơi khác"));
  expect((screen.getByLabelText("Điểm của Sinh viên 1") as HTMLInputElement).value).toBe("6");
  fireEvent.click(screen.getByRole("button", { name: "Lưu điểm" }));
  await waitFor(() => expect(last(api.calls, "/v1/assignments/previews").payload).toEqual({ id: "a1", revision: 4, marks: [{ student_code: "SIM-1", value: "6", feedback: "Lưu ở nơi khác", attempt: 2 }] }));
});

it("sends the average to the mark sheet as a preview of the mark sheet", async () => {
  const api = fakeApi({ "GET /v1/assignments/a1": () => task({ can: { manage: true, submit: false } }), "GET /v1/assignments/a1/submissions": () => submissions(), "GET /v1/grades/sections/s1": () => markSheet(),
    "POST /v1/assignments/sections/s1:marks-preview": () => recordPreview(), "POST /v1/grades/previews/pv-1:confirm": () => ({ message: "" }) });
  show(<AssignmentsPanel section={teacher} open="a1" />);
  const send = await screen.findByRole("button", { name: "Xem trước và đưa vào" });
  await waitFor(() => expect((send as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByLabelText(/Tính 0 điểm/));
  fireEvent.click(send);
  await confirm("Đưa vào bảng điểm");
  await screen.findByText("Đã lưu vào bảng điểm nháp.");
  expect(api.calls.find(c => c.path.endsWith(":marks-preview"))!.body).toEqual({ component_key: "qt", revision: 4, missing_as_zero: true });
});

const exam = (over: Partial<ExamList> = {}): ExamList => ({ exam_id: "x1", section_id: "s1", section_code: "PM-01", course_code: "PM", course_name: "Nhập môn phần mềm", term_id: "t1", term_name: "Học kỳ 1", year_code: "2026-2027", kind: "FINAL", kind_label: "Thi cuối kỳ",
  starts_at: "2026-12-24T01:00:00+00:00", ends_at: "2026-12-24T02:30:00+00:00", note: "", status: "PUBLISHED", status_label: "Đã công bố", revision: 2, sort: "NAME", prefix: "", stale: [], students: 2, sorts: { NAME: "Theo tên" }, duties: { CHIEF: "Giám thị 1" },
  proctors_wanted: 2, limit_pct: 20, lecturers: [], can: { arrange: false, record: true }, why_not: null, rooms: [{ room_code: "H3-201", seats: 40, revision: 2, recorded_at: null, proctors: [], items: [
    { candidate_no: "001", student_code: "SIM-1", display_name: "Sinh viên 1", class_code: "66", over_limit: true, presence: null, note: "" }, { candidate_no: "002", student_code: "SIM-2", display_name: "Sinh viên 2", class_code: "66", over_limit: false, presence: null, note: "" }] }], ...over });

it("lets a proctor write who did not come, with codes beside every name", async () => {
  here.roles = ["LECTURER"]; here.query = "id=x1";
  const api = fakeApi({ "GET /v1/exam-lists/x1": () => exam(), "POST /v1/exam-lists/previews": () => recordPreview(), "POST /v1/exam-lists/previews/pv-1:confirm": () => ({ message: "" }) });
  show(<ExamsHome />);
  expect((await screen.findByRole("rowheader", { name: /Sinh viên 1/ })).closest("tr")!.textContent).toMatch(/001.*SIM-1.*Vắng quá 20%/);
  fireEvent.click(screen.getByRole("button", { name: "Ghi người vắng thi" }));
  fireEvent.click(screen.getByLabelText("Vắng thi, Sinh viên 2"));
  fireEvent.click(screen.getByRole("button", { name: "Lưu vắng thi" }));
  await confirm("Lưu");
  await waitFor(() => expect(last(api.calls, "/v1/exam-lists/previews")).toEqual({ action: "exam_list.presence", payload: { exam_id: "x1", room_code: "H3-201", revision: 2, absent: [{ student_code: "SIM-2", note: "" }] } }));
  expect(screen.queryByRole("button", { name: "Phân công giám thị" })).toBeNull();
});

it("prints for the door only what a candidate needs to find the seat, and the rest for the proctors", async () => {
  here.roles = ["LECTURER"]; here.query = "id=x1";
  const deferred = exam(); deferred.rooms[0].items[1] = { ...deferred.rooms[0].items[1], deferred: true, note: "Đến muộn" };
  fakeApi({ "GET /v1/exam-lists/x1": () => deferred });
  const { container } = show(<ExamsHome />);
  await screen.findByText("Sinh viên 1");
  const print = vi.spyOn(window, "print").mockImplementation(() => { printed.push(container.querySelector(".rec-print-head")!.getAttribute("data-copy")!); });
  const printed: string[] = [];
  fireEvent.click(screen.getByRole("button", { name: "In bản dán cửa phòng" }));
  fireEvent.click(screen.getByRole("button", { name: "In bản cho giám thị" }));
  fireEvent(window, new Event("afterprint"));
  expect(printed).toEqual(["door", "proctors"]);
  expect(container.querySelector(".rec-print-head")!.getAttribute("data-copy")).toBe("door");
  const onDoor = container.querySelector(".rec-candidates")!.cloneNode(true) as HTMLElement; // as records.css prints it
  onDoor.querySelectorAll(".rec-not-on-door, .rec-sign").forEach(part => part.remove());
  expect(onDoor.textContent).toBe("Số báo danhHọ và tênLớp001Sinh viên 166002Sinh viên 266");
  print.mockRestore();
});

it("shows a student the number and room, and what is missing before the list is published", async () => {
  const mine = { ...exam(), past: false, published: true, candidate_no: "012", room_code: "H3-201", rooms: ["H3-201"] };
  fakeApi({ "GET /v1/exam-lists/me": () => ({ items: [mine, { ...mine, exam_id: "x2", course_name: "Triết học", published: false, candidate_no: null, room_code: null }] }) });
  show(<ExamsHome />);
  expect(await screen.findByText("012")).toBeTruthy();
  expect(screen.getByText(/Chưa có số báo danh. Phòng dự kiến: H3-201/)).toBeTruthy();
});

const appeal = (over: object = {}) => ({ ticket_code: "HS-1", created_at: "2026-12-20T03:00:00+00:00", student_code: "SIM-1", display_name: "Sinh viên 1", written: "", section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", lecturer_name: "Cô A", enrolment_id: "e1", score_x10: 76, letter: "B",
  step: "OPEN", answer: null, can_answer: false, can_confirm: false, can_return: false, examiner_name: null, examines: false, can_assign: false, candidates: [], exam: [], change_id: null, ...over });
const appeals = (...items: object[]) => fakeApi({ "GET /v1/grades/appeals": () => ({ items, all: false }), "POST /v1/grades/previews": () => recordPreview(), "POST /v1/grades/previews/pv-1:confirm": () => ({ message: "" }) });

it("lets the head name an examiner, and asks why when another one takes over", async () => {
  const candidates = [{ subject_id: "p2", display_name: "Thầy B", department_code: "KHMT" }];
  const api = appeals(appeal({ can_assign: true, candidates }));
  show(<AppealsPanel />);
  fireEvent.click(await screen.findByRole("button", { name: /^Phân công người chấm/ }));
  expect(screen.queryByLabelText(/^Vì sao đổi/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Phân công" }));
  expect(api.writes()).toHaveLength(0); // nobody chosen yet
  fireEvent.change(screen.getByLabelText(/^Người chấm phúc khảo/), { target: { value: "p2" } });
  fireEvent.click(screen.getByRole("button", { name: "Phân công" }));
  await confirm("Phân công");
  await waitFor(() => expect(last(api.calls, "/v1/grades/previews")).toEqual({ action: "grades.appeal_assign", payload: { ticket_code: "HS-1", examiner_subject_id: "p2" } }));
  cleanup();
  appeals(appeal({ step: "ASSIGNED", examiner_name: "Cô C", can_assign: true, candidates }), appeal({ ticket_code: "HS-2", can_assign: true }));
  show(<AppealsPanel />);
  fireEvent.click(await screen.findByRole("button", { name: /^Đổi người chấm/ }));
  expect(screen.getByLabelText(/^Vì sao đổi người chấm/)).toBeTruthy();
  expect(screen.getByText("Người chấm phúc khảo: Cô C")).toBeTruthy();
  expect(screen.getByText(/Chưa có giảng viên nào khác/)).toBeTruthy();
});

it("shows the examiner the exam mark to give again, and nothing to answer beside the marks of the class", async () => {
  const mine = appeal({ step: "ASSIGNED", examines: true, can_answer: true, exam: [{ key: "thi", label: "Thi cuối kỳ", score_x10: 80 }] });
  const api = appeals(mine, appeal({ ticket_code: "HS-2", step: "ASSIGNED" }));
  show(<AppealsPanel mine />);
  expect(await screen.findByRole("heading", { name: "1 bài phúc khảo bạn chấm lại" })).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull(); // the page of the class is not open to the examiner
  fireEvent.click(screen.getByRole("button", { name: /^Đề nghị sửa điểm/ }));
  fireEvent.change(screen.getByLabelText(/^Thi cuối kỳ \(đang là 8/), { target: { value: "8,5" } });
  fireEvent.change(screen.getByLabelText(/^Vì sao sửa/), { target: { value: "Chấm sót câu ba" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi đề nghị" }));
  await confirm("Gửi đề nghị");
  await waitFor(() => expect(last(api.calls, "/v1/grades/previews")).toEqual({ action: "grades.appeal_change", payload: { ticket_code: "HS-1", marks: [{ component_key: "thi", value: "8,5" }], reason: "Chấm sót câu ba" } }));
  cleanup();
  const keep = appeals(mine);
  show(<AppealsPanel mine />);
  fireEvent.click(await screen.findByRole("button", { name: /^Giữ nguyên điểm/ }));
  fireEvent.change(screen.getByLabelText(/^Vì sao giữ nguyên/), { target: { value: "Chấm lại không đổi" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi đề nghị" }));
  await confirm("Gửi đề nghị");
  await waitFor(() => expect(last(keep.calls, "/v1/grades/previews")).toEqual({ action: "grades.appeal_keep", payload: { ticket_code: "HS-1", reason: "Chấm lại không đổi" } }));
  cleanup();
  const back = appeals(appeal({ step: "CHANGE", examines: true, change_id: "c1" }));
  show(<AppealsPanel mine />);
  fireEvent.click(await screen.findByRole("button", { name: /^Rút đề nghị/ }));
  await confirm("Rút đề nghị");
  await waitFor(() => expect(last(back.calls, "/v1/grades/previews")).toEqual({ action: "grades.change_withdraw", payload: { id: "c1" } }));
  cleanup();
  appeals(appeal(), appeal({ ticket_code: "HS-3", section_id: "s2" }));
  show(<AppealsPanel sectionId="s1" />);
  expect(await screen.findByText(/do một giảng viên khác chấm lại/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("offers the office the confirmation of a mark that stays", async () => {
  const office = appeals(appeal({ step: "KEEP", can_confirm: true, can_return: true, answer: { id: "k1", reason: "Chấm lại không đổi", status: "PROPOSED", note: "" } }));
  show(<AppealsPanel />);
  fireEvent.click(await screen.findByRole("button", { name: /^Xác nhận/ }));
  expect(screen.queryByRole("button", { name: /Đề nghị sửa điểm|Giữ nguyên điểm/ })).toBeNull();
  await confirm("Xác nhận");
  await waitFor(() => expect(last(office.calls, "/v1/grades/previews")).toEqual({ action: "grades.appeal_confirm", payload: { id: "k1", approve: true } }));
});

it("offers only the return of an answer that is not the appointed examiner's, and says why", async () => {
  appeals(appeal({ step: "KEEP", can_confirm: false, can_return: true, answer: { id: "k1", reason: "Chấm lại không đổi", status: "PROPOSED", note: "" } }));
  show(<AppealsPanel />);
  expect(await screen.findByRole("button", { name: /^Trả lại/ })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Xác nhận/ })).toBeNull();
  expect(screen.getByText(/không phải của người được phân công chấm phúc khảo/)).toBeTruthy();
});

const slot = (day: string) => ({ starts_at: `${day}T00:30:00+00:00`, ends_at: `${day}T03:10:00+00:00`, room_code: "H3-201" });
const taught = { meeting_id: "m1", week: 5, section_id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", term_id: "t1", capacity: 60, lecturer_name: "Cô A", planned: slot("2030-01-07"), held: slot("2030-01-07"), made_up: false, reason: "" };
const terms = [{ id: "t1", name: "Học kỳ 1", starts_on: "2030-01-07", ends_on: "2030-05-20", periods: [{ no: 1, starts: "07:30", ends: "08:20" }, { no: 2, starts: "08:25", ends: "09:15" }, { no: 3, starts: "09:20", ends: "10:10" }] }];

it("asks for a session off with a make-up session of the same length", async () => {
  here.roles = ["LECTURER"];
  const api = fakeApi({ "GET /v1/training/teaching-requests": () => ({ items: [], to_make_up: [], made_up: [], mine: [taught], can_decide: false, can_ask: true, terms }), "POST /v1/training/teaching-requests": () => preview(), "POST /v1/training/previews/pv-1:confirm": () => ({ id: "r1" }) });
  show(<TeachingChanges />);
  fireEvent.click(await screen.findByRole("button", { name: "Xin nghỉ dạy một buổi" }));
  fireEvent.change(screen.getByLabelText("Buổi xin nghỉ"), { target: { value: "m1|5" } });
  fireEvent.change(screen.getByLabelText(/^Lý do/), { target: { value: "Đi hội thảo khoa học" } });
  fireEvent.change(screen.getByLabelText("Ngày dạy bù"), { target: { value: "2030-01-12" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi đơn" }));
  await confirm("Gửi đơn");
  await waitFor(() => expect(api.calls.find(c => c.method === "POST" && c.path.endsWith("/teaching-requests"))!.body).toEqual({ meeting_id: "m1", week: 5, reason: "Đi hội thảo khoa học", makeup: { day: "2030-01-12", period_from: 1, period_to: 3 } }));
});

it("calls the four long slots of a day \"Ca\", as the timetable does", async () => {
  here.roles = ["LECTURER"];
  const long = [{ ...terms[0], periods: [{ no: 1, starts: "07:00", ends: "09:25" }, { no: 2, starts: "09:35", ends: "11:55" }] }];
  fakeApi({ "GET /v1/training/teaching-requests": () => ({ items: [], to_make_up: [], made_up: [], mine: [taught], can_decide: false, can_ask: true, terms: long }) });
  show(<TeachingChanges />);
  fireEvent.click(await screen.findByRole("button", { name: "Xin nghỉ dạy một buổi" }));
  fireEvent.change(screen.getByLabelText("Buổi xin nghỉ"), { target: { value: "m1|5" } });
  expect(within(screen.getByLabelText("Từ")).getAllByRole("option").map(o => o.textContent)).toEqual(["Ca 1 (07:00)", "Ca 2 (09:35)"]);
});

it("does not say there is nothing to teach when every session has a request waiting", async () => {
  here.roles = ["LECTURER"];
  const waiting = { ...taught, id: "r1", ask_reason: "Đi hội thảo khoa học", status: "PENDING", status_label: "Chờ trả lời", note: "", created_at: "2030-01-02T00:00:00+00:00", decided_at: null, mine: true, lecturer_changed: false, proposed: null };
  const answer = (items: unknown[]) => fakeApi({ "GET /v1/training/teaching-requests": () => ({ items, to_make_up: [], made_up: [], mine: [], can_decide: false, can_ask: true, terms }) });
  answer([waiting]);
  show(<TeachingChanges />);
  expect(await screen.findByText("Mọi buổi dạy của bạn trong 8 tuần tới đều đã có đơn chờ trả lời.")).toBeTruthy();
  cleanup();
  answer([]);
  show(<TeachingChanges />);
  expect(await screen.findByText("Bạn không có buổi dạy nào trong 8 tuần tới.")).toBeTruthy();
});

it("tells the board numbers and hides a small number of students", async () => {
  here.roles = ["ACADEMIC_BOARD"];
  fakeApi({ "GET /v1/overview/week": () => ({ from: "2026-12-21", to: "2026-12-27", term: { id: "t1", name: "Học kỳ 1", year_code: "2026-2027" }, departments: [{ department_code: "BM", department_name: "Bộ môn A", classes: 3, planned: 4, held: 2, cancelled: 1, not_taken: 1, sheets: { DRAFT: 2, PUBLISHED: 1 }, overdue: 1 }],
    totals: { classes: 3, planned: 4, held: 2, cancelled: 1, not_taken: 1, overdue: 1 }, to_make_up: 2, sheet_states: { DRAFT: "Đang nhập", PUBLISHED: "Đã công bố" }, attendance: true, grades: true, exams: null, warnings: { touched: { count: null, fewer_than: 5 }, clear: { count: 40, fewer_than: null }, waiting: { count: 0, fewer_than: null }, unknown: { count: null, fewer_than: null }, basis: "QĐ 1486 Điều 11.1" }, cases: null }) });
  show(<BoardWeek />);
  expect(await screen.findByText("dưới 5")).toBeTruthy();
  expect(screen.getByText("không ghi số")).toBeTruthy(); // held back, so that the small group cannot be worked out
  expect(screen.getByRole("rowheader", { name: "Bộ môn A" }).closest("tr")!.textContent).toMatch(/đang nhập 2, đã công bố 1.*1 lớp quá hạn/);
});

it("lets go of a file that is gone, by the cross or by handing in, and keeps the words", async () => {
  const file = (id: string) => ({ id, filename: `${id}.pdf`, media_type: "application/pdf", byte_size: 9, created_at: "", download_url: "" });
  let there = [file("f1"), file("f2")];
  const gone = () => ({ status: 404, body: { code: "NOT_FOUND", detail: "Không tìm thấy tệp." } });
  fakeApi({ "GET /v1/assignments/a1": () => task({ waiting_files: there }), "DELETE /v1/assignments/files/f1": gone,
    "POST /v1/assignments/previews": () => ({ status: 409, body: { code: "FILE_GONE", detail: "Có tệp không còn trên hệ thống." } }) });
  show(<AssignmentsPanel section={student} open="a1" />);
  fireEvent.change(await screen.findByLabelText("Bài làm"), { target: { value: "Lời giải dài" } });
  fireEvent.click(screen.getByRole("button", { name: "Bỏ tệp f1.pdf" }));
  await waitFor(() => expect(screen.queryByText("f1.pdf")).toBeNull());
  there = [];
  fireEvent.click(screen.getByRole("button", { name: "Nộp bài" }));
  expect(await screen.findByText("Có tệp không còn trên hệ thống.")).toBeTruthy();
  await waitFor(() => expect(screen.queryByText("f2.pdf")).toBeNull());
  expect(screen.getByText(/Không còn giữ tệp f2.pdf/)).toBeTruthy();
  expect(screen.getByLabelText("Bài làm")).toHaveValue("Lời giải dài");
});

it("finds the attempt that arrived although nobody answered, and does not hand it in again without its file", async () => {
  const file = { id: "f1", filename: "bai.pdf", media_type: "application/pdf", byte_size: 9, created_at: "", download_url: "" };
  let arrived = false;
  const api = fakeApi({ "GET /v1/assignments/a1": () => task(arrived ? { submissions: [{ attempt: 1, body: "Lời giải", submitted_at: "2026-12-27T01:00:00+00:00", late: false, files: [file] }] } : { waiting_files: [file] }),
    "POST /v1/assignments/previews": () => recordPreview(), "POST /v1/assignments/previews/pv-1:confirm": () => { arrived = true; throw new TypeError("Failed to fetch"); } });
  show(<AssignmentsPanel section={student} open="a1" />);
  fireEvent.change(await screen.findByLabelText("Bài làm"), { target: { value: " Lời giải " } });
  fireEvent.click(screen.getByRole("button", { name: "Nộp bài" }));
  await confirm("Nộp bài");
  expect(await screen.findByText(/Bài nộp lần 1 đã tới nơi/)).toBeTruthy();
  expect(await screen.findByRole("region", { name: "Bài đã nộp" })).toBeTruthy();
  expect(screen.getByLabelText("Bài làm")).toHaveValue("");
  expect(screen.queryByText(/chưa rõ đã ghi/)).toBeNull();
  expect(api.calls.filter(c => c.path === "/v1/assignments/previews")).toHaveLength(1);
});
