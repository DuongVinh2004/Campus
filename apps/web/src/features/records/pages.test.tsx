import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import type { CourseScheme, OwnMarks, Relation, Transcript, TranscriptRow } from "@/lib/records-api";
import { fakeApi, type Routes } from "../training/test-api";
import { ChangeForm } from "./ChangeForm";
import { ClassDetail } from "./ClassDetail";
import { MyMarks } from "./MyMarks";
import { SchemePanel } from "./SchemePanel";
import { StudentRecords } from "./StudentRecords";
import { TranscriptView } from "./TranscriptView";
import { away, classDetail, markSheet, recordPreview } from "./test-data";

const here = vi.hoisted(() => ({ query: "", went: [] as string[], roles: ["TRAINING_OFFICER"], id: "u-1" }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: (to: string) => here.went.push(to) }), usePathname: () => "/student-records", useSearchParams: () => new URLSearchParams(here.query) }));
vi.mock("@/lib/shell-actor", async original => ({ ...(await original<object>()), useShellActor: () => ({ id: here.id, roles: here.roles, loaded: true }) }));
vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useNavEnabled: () => () => true }));
beforeEach(() => { Object.assign(here, { query: "", went: [], roles: ["TRAINING_OFFICER"] }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const WRITE = { "POST /v1/grades/previews": () => recordPreview(), "POST /v1/grades/previews/pv-1:confirm": () => ({ message: "" }) };
const confirm = async (name: string) => fireEvent.click(within(await screen.findByRole("dialog", { name: /\?$/ })).getByRole("button", { name }));

const row = (over: Partial<TranscriptRow> = {}): TranscriptRow => ({ section_id: "s1", section_code: "PM-01", course_code: "PM1001", course_name: "Nhập môn phần mềm", credits: 3, score_x10: 76, letter: "B", points_x10: 30,
  passed: true, counts: true, official: true, note: "", note_code: "", standing: "NORMAL", standing_label: "", version: 1, published_at: "2026-12-20T03:00:00+00:00", ...over });
const transcript = (items: TranscriptRow[]): Transcript => ({ terms: [{ term_id: "t1", term_name: "Học kỳ 1", year_code: "2026-2027", items, average_x100: 300 }], average_x100: 267, rank: "Khá", earned_credits: 6, since: null, basis: "QĐ 1486" });

it("finds a student from three characters on, and opens the record under its own address", async () => {
  const { rerender } = render(<StudentRecords />);
  const send = (words: string) => { fireEvent.change(screen.getByRole("searchbox"), { target: { value: words } }); fireEvent.submit(screen.getByRole("search")); };
  send(" 02 ");
  expect(screen.getByRole("alert").textContent).toContain("ít nhất 3 ký tự");
  send("0212");
  expect(here.went).toEqual(["/student-records?q=0212"]);
  const api = fakeApi({ "GET /v1/student-records\\?q=0212": () => ({ items: [{ student_code: "0212367", display_name: "Sinh viên thử", class_code: "66PM1" }], more: true, limit: 20, all_students: true }) });
  here.query = "q=0212";
  rerender(<StudentRecords />);
  expect((await screen.findByRole("link", { name: /Sinh viên thử\s*0212367/ })).getAttribute("href")).toBe("/student-records?code=0212367&q=0212");
  expect(screen.getByText(/Chỉ hiện 20 người đầu tiên/)).toBeTruthy();
  expect(api.calls).toHaveLength(1);
});

it("shows an officer of another office no marks, and says whose contact details they are", async () => {
  here.query = "code=0212367&q=0212";
  here.roles = ["SUPPORT_OFFICER"];
  fakeApi({ "GET /v1/student-records/0212367": () => ({ person: { student_code: "0212367", display_name: "Sinh viên thử", class_code: "66PM1", program_code: null, cohort: null }, contact: { phone: "0900000000" },
    classes: [{ id: "s1", section_code: "PM-01", course_name: "Nhập môn phần mềm", credits: 3, term_name: "Học kỳ 1", lecturer_name: null, absence: null }], transcript: null }) });
  render(<StudentRecords />);
  await screen.findByRole("heading", { name: "Sinh viên thử" });
  expect(screen.getByText("0900000000")).toBeTruthy();
  expect(screen.queryByText("Địa chỉ liên hệ")).toBeNull(); // not sent, so not shown as missing
  expect(screen.getByText(/do sinh viên tự khai/)).toBeTruthy();
  expect(screen.queryByText("Kết quả học tập")).toBeNull();
  expect(screen.getByRole("link", { name: "Tìm sinh viên khác" }).getAttribute("href")).toBe("/student-records?q=0212");
});

it("offers the lectures only to the people of the class, never to a head who would be refused there", async () => {
  const open = async (relations: Relation[]) => {
    fakeApi({ "GET /v1/classes/s1": () => classDetail({ relation: relations[0], relations, learning_offering_id: "o1" }), "GET /v1/classes/s1/students": () => ({ items: [] }) });
    render(<ConfirmProvider><ClassDetail id="s1" tab="students" session={null} /></ConfirmProvider>);
    await screen.findByText(/PM-01/);
    const link = screen.queryByRole("link", { name: "Đọc bài giảng, hỏi AI" });
    cleanup();
    return link !== null;
  };
  expect(await open(["HEADS"])).toBe(false);
  expect(await open(["TEACHES", "HEADS"])).toBe(true);
});

it("says that a class is not there without offering to load it again, which is for a failure", async () => {
  fakeApi({ "GET /v1/classes/s1": () => ({ status: 404, body: { status: 404, code: "NOT_FOUND", detail: "Không tìm thấy lớp học phần." } }) });
  render(<ConfirmProvider><ClassDetail id="s1" tab="students" session={null} /></ConfirmProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy lớp học phần.");
  expect(screen.queryByRole("button", { name: /Thử lại/ })).toBeNull();
  expect(screen.getByRole("link", { name: "Tất cả các lớp" })).toBeVisible();
  cleanup();
  fakeApi({ "GET /v1/classes/s1": () => ({ status: 503, body: { status: 503, code: "DOWN", detail: "Hệ thống đang bận." } }) });
  render(<ConfirmProvider><ClassDetail id="s1" tab="students" session={null} /></ConfirmProvider>);
  expect(await screen.findByRole("button", { name: /Thử lại/ })).toBeVisible();
});

it("asks nothing for a person who may not open records", () => {
  here.roles = ["LECTURER"];
  const api = fakeApi({});
  render(<StudentRecords />);
  expect(screen.queryByRole("search")).toBeNull();
  expect(api.calls).toHaveLength(0);
});

it("says for each result whether it was passed, still waits, or no longer counts", () => {
  render(<TranscriptView data={transcript([row(), row({ section_id: "s2", course_name: "Kiểm thử", letter: "I", score_x10: null, passed: false, standing: "DEFERRED" }),
    row({ section_id: "s3", course_name: "Cơ sở dữ liệu", letter: "F", score_x10: 32, passed: false, official: false, note_code: "RETAKEN", version: 2 })])} who={{ name: "Sinh viên thử", code: "0212367" }} />);
  const line = (name: string) => screen.getByRole("rowheader", { name: new RegExp(name) }).closest("tr")!;
  const pill = (name: string) => line(name).querySelector<HTMLElement>(".campus-pill")!;
  expect([pill("Nhập môn").dataset.tone, pill("Kiểm thử").dataset.tone, pill("Cơ sở").dataset.tone]).toEqual(["success", "warning", "danger"]);
  expect([line("Nhập môn").dataset.old, line("Cơ sở").dataset.old]).toEqual([undefined, "true"]);
  expect(within(line("Kiểm thử")).getAllByRole("cell")[1].textContent).toBe("–");
  expect(within(line("Nhập môn")).getAllByRole("cell")[1].textContent).toBe("7,6");
  expect(screen.getByText("2,67")).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull(); // only the student's own page leads to the class
  expect(screen.getByText(/0212367/)).toBeTruthy(); // the printed page names whose it is
});

const own = (over: Partial<OwnMarks>): OwnMarks => ({ status: "WAITING", in_progress: true, scheme: markSheet().scheme, marks: { qt: null, thi: null }, result: null, appeal: null, versions: [], ...over });

it("shows a student only what was shown to them, and the appeal while it is open", async () => {
  const result = { score_x10: 76, letter: "B", standing: "NORMAL" as const, standing_label: "", published_at: "2026-12-20T03:00:00+00:00", version: 1 };
  let now = own({ status: "SHARED", marks: { qt: 80, thi: null } });
  fakeApi({ "GET /v1/grades/sections/s1/me": () => now });
  render(<MyMarks sectionId="s1" courseName="Toán & Lý" />);
  expect((await screen.findByRole("row", { name: /Điểm quá trình/ })).textContent).toContain("8,0");
  expect(screen.getByRole("row", { name: /Thi cuối kỳ/ }).textContent).toContain("–");
  expect(screen.queryByRole("link")).toBeNull();
  cleanup();
  now = own({ status: "PUBLISHED", marks: { qt: 80, thi: 73 }, result, appeal: { open: true, code: "OPEN", until: "2027-01-06", why: "" } });
  render(<MyMarks sectionId="s1" courseName="Toán & Lý" />);
  expect((await screen.findByRole("link")).getAttribute("href")).toBe("/services?kind=GRADE_APPEAL&course=To%C3%A1n%20%26%20L%C3%BD");
  cleanup();
  now = { ...now, appeal: { open: false, code: "CLOSED", until: "2027-01-06", why: "" } };
  render(<MyMarks sectionId="s1" courseName="Toán & Lý" />);
  expect(await screen.findByText(/06\/01\/2027|6\/1\/2027/)).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull();
});

const course = (over: Partial<CourseScheme> = {}): CourseScheme => ({ course_code: "PM1001", course_name: "Nhập môn phần mềm", credits: 3, department_code: "CNPM", sections: ["PM-01"], scheme: null, has_marks: false, ...over });
const schemes = (items: CourseScheme[], routes: Routes = {}) => fakeApi({ ...WRITE, "GET /v1/grades/schemes": () => ({ terms: [], term_id: "t1", items, basis: "QĐ 1486 Điều 9.1", exam_forms: { WRITTEN: "Tự luận", ORAL: "Vấn đáp" },
  sample: { grading: "LETTER", components: [{ key: "QT", label: "Điểm quá trình", kind: "PROCESS", weight_pct: 40, exam_form: "", online: false }, { key: "CK", label: "Thi cuối kỳ", kind: "EXAM", weight_pct: 60, exam_form: "WRITTEN", online: false }] } }), ...routes });

it("adds up the weights while they are typed and saves the scheme for the course and the term", async () => {
  const api = schemes([course()]);
  render(<ConfirmProvider><SchemePanel office={false} /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /Đặt cơ cấu/ }));
  const form = screen.getByRole("form", { name: /Cơ cấu điểm của Nhập môn/ });
  const weights = within(form).getAllByLabelText("Trọng số (%)");
  fireEvent.change(weights[0], { target: { value: "30%" } });
  expect(form.querySelector(".rec-total")!.textContent).toContain("90%, cần đủ 100%");
  fireEvent.change(weights[1], { target: { value: "70" } });
  expect(form.querySelector(".rec-total")!.textContent).toBe("Tổng trọng số: 100%");
  fireEvent.submit(form);
  await confirm("Lưu cơ cấu");
  await waitFor(() => expect(api.writes()).toHaveLength(2));
  const { action, payload } = api.writes()[0].body as { action: string; payload: { components: { weight_pct: number }[] } };
  expect([action, payload.components.map(c => c.weight_pct)]).toEqual(["grades.scheme", [30, 70]]);
  expect(payload).toMatchObject({ course_code: "PM1001", term_id: "t1", grading: "LETTER" });
  expect(payload).not.toHaveProperty("reason");
});

it("leaves a course with marks to the training office, which gives a reason", async () => {
  const marked = course({ has_marks: true, scheme: markSheet().scheme });
  schemes([marked]);
  render(<ConfirmProvider><SchemePanel office={false} /></ConfirmProvider>);
  expect(await screen.findByText(/chỉ Phòng Đào tạo mở lại được/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  cleanup();
  render(<ConfirmProvider><SchemePanel office /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /Sửa/ }));
  expect(screen.getByLabelText(/Lý do mở lại cơ cấu/)).toBeTruthy();
});

it("tells of a request for a new marking that was sent instead of offering another, and offers one again after the answer", async () => {
  const result = { score_x10: 73, letter: "B", standing: "NORMAL" as const, standing_label: "", published_at: "2026-12-26T00:00:00Z", version: 1 };
  const sent = { id: "t-9", code: "HS-2027-000009", status: "SUBMITTED" as const, open: true };
  let now = own({ status: "PUBLISHED", marks: { qt: 80, thi: 73 }, result, appeal: { open: true, code: "OPEN", until: "2027-01-06", why: "" }, appeal_case: sent });
  fakeApi({ "GET /v1/grades/sections/s1/me": () => now });
  render(<MyMarks sectionId="s1" courseName="Toán & Lý" />);
  expect((await screen.findByRole("link", { name: "Xem hồ sơ phúc khảo" })).getAttribute("href")).toBe("/tickets?id=t-9");
  expect(screen.queryByRole("link", { name: "Xin phúc khảo" })).toBeNull();
  cleanup();
  now = { ...now, appeal_case: { ...sent, status: "REJECTED", open: false } };
  render(<MyMarks sectionId="s1" courseName="Toán & Lý" />);
  expect(await screen.findByRole("link", { name: "Xin phúc khảo" })).toBeTruthy();
  expect(screen.getByText(/đã có kết quả/)).toBeTruthy();
});

it("asks to correct only the marks that were changed, with the case number for an appeal", async () => {
  const api = fakeApi(WRITE);
  const sheet = markSheet({ status: "PUBLISHED" });
  const result = { ...sheet.items[0], marks: { qt: 80, thi: 73 }, score_x10: 76, letter: "B", absence: away() };
  const done = vi.fn();
  render(<ConfirmProvider><ChangeForm sheet={sheet} row={result} onClose={() => {}} onDone={done} /></ConfirmProvider>);
  const states = within(screen.getByLabelText("Tình trạng")).getAllByRole("option").map(o => (o as HTMLOptionElement).value);
  expect(states).not.toContain("RECOGNISED"); // the office records that
  expect(states).not.toContain("ABSENCE_F"); // the student is not over the limit
  fireEvent.change(screen.getByLabelText(/Thi cuối kỳ/), { target: { value: "8,5" } });
  fireEvent.change(screen.getByLabelText("Vì sao sửa"), { target: { value: "APPEAL" } });
  fireEvent.change(screen.getByLabelText(/Giải thích/), { target: { value: "Chấm lại câu ba" } });
  const form = screen.getByRole("form", { name: "Đề nghị sửa điểm" });
  fireEvent.submit(form);
  expect(api.writes()).toHaveLength(0); // no case number yet
  fireEvent.change(screen.getByLabelText(/Mã hồ sơ phúc khảo/), { target: { value: " HS-12 " } });
  fireEvent.submit(form);
  await confirm("Gửi đề nghị");
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(api.writes()[0].body).toEqual({ action: "grades.change_propose", payload: { section_id: "s1", enrolment_id: "e1", marks: [{ component_key: "thi", value: "8,5" }],
    reason: "Chấm lại câu ba", origin: "APPEAL", ticket_code: "HS-12" } });
});

it("keeps the course whose scheme is being written while another one is searched for", async () => {
  schemes(Array.from({ length: 9 }, (_, n) => course({ course_code: `PM100${n}`, course_name: `Học phần số ${n}` })));
  render(<ConfirmProvider><SchemePanel office={false} /></ConfirmProvider>);
  fireEvent.click((await screen.findAllByRole("button", { name: /Đặt cơ cấu/ }))[2]);
  fireEvent.change(within(screen.getByRole("form")).getAllByLabelText("Trọng số (%)")[0], { target: { value: "35" } });
  fireEvent.change(screen.getByRole("searchbox", { name: "Tìm học phần" }), { target: { value: "PM1007" } });
  expect((within(screen.getByRole("form")).getAllByLabelText("Trọng số (%)")[0] as HTMLInputElement).value).toBe("35");
  expect(screen.getAllByText(/^Học phần số/).map(name => name.textContent)).toEqual(["Học phần số 2", "Học phần số 7"]);
});

it("offers the records this person opened since the page was loaded, and none of anybody else", async () => {
  const person = (code: string, name: string) => ({ person: { student_code: code, display_name: name, class_code: "66PM1", program_code: null, cohort: null }, contact: {}, classes: [], transcript: null });
  fakeApi({ "GET /v1/student-records/0212367": () => person("0212367", "Nguyễn An"), "GET /v1/student-records/0212368": () => person("0212368", "Trần Bình") });
  for (const [code, name] of [["0212367", "Nguyễn An"], ["0212368", "Trần Bình"], ["0212367", "Nguyễn An"]]) {
    here.query = `code=${code}`;
    render(<StudentRecords />);
    await screen.findByRole("heading", { name });
    cleanup();
  }
  here.query = "";
  render(<StudentRecords />);
  expect(screen.getAllByRole("link", { name: /Mở hồ sơ/ }).map(link => link.getAttribute("href"))).toEqual(["/student-records?code=0212367", "/student-records?code=0212368"]);
  cleanup();
  here.id = "u-2";
  render(<StudentRecords />);
  expect(screen.queryByText("Bạn vừa mở")).toBeNull();
  here.id = "u-1";
});
