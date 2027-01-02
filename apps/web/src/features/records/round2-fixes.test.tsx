import React, { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { CheckedForm, Field } from "@/components/shared/fields";
import { serverText } from "@/lib/server-text";
import type { OwnExam, Programme, StudyWarning } from "@/lib/study-api";
import { fakeApi } from "../training/test-api";
import { AdvisingHome } from "./Advising";
import { AppealsPanel } from "./Appeals";
import { ExamsHome } from "./ExamsHome";
import { ProgrammeView } from "./ProgrammeView";
import { KeepTyped, useRecordWrite } from "./shared";
import { recordPreview } from "./test-data";

const here = vi.hoisted(() => ({ query: "", roles: ["STUDENT"] }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), usePathname: () => "/", useSearchParams: () => new URLSearchParams(here.query) }));
vi.mock("@/lib/shell-actor", async original => ({ ...(await original<object>()), useShellActor: () => ({ roles: here.roles, loaded: true }) }));
vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useFeature: () => true }));
beforeEach(() => { Object.assign(here, { query: "", roles: ["STUDENT"] }); });
afterEach(() => { cleanup(); document.documentElement.lang = "vi"; vi.restoreAllMocks(); });
const show = (node: React.ReactNode) => render(<ConfirmProvider>{node}</ConfirmProvider>);

const warning = (over: Partial<StudyWarning>): StudyWarning => ({ status: "UNKNOWN", term_name: "Học kỳ 1", year_code: "2026-2027", waiting: 0, registered_credits: 17, failed_credits: 0, debt_credits: 0, term_average_x100: 150,
  total_average_x100: 150, year_level: null, first_term: false, basis: "QĐ 1486 Điều 11.1", conditions: [], ...over });
const programme = (over: Partial<Programme>): Programme => ({ programme: { name: "Chương trình thử", cohort: "K70", semesters: 9, total_credits: 150, simulated: false }, earned_credits: 30, total_credits: 150, percent: 20, required_left: 110,
  average_x100: 150, rank: null, year_level: null, semester_now: 1, failed: 0, behind: 0, outside: [], warning: warning({}), advisor: null, semesters: [], ...over });

it.each([["NO_RULE", /Quy tắc cảnh báo học tập chưa được công bố/], ["HISTORY", /nên chưa kết luận được/], ["NO_PROGRAMME", /Chưa có chương trình đào tạo của khóa/],
  ["OTHER_COHORT", /áp dụng cho khóa tuyển sinh từ năm 2022/], ["NO_COHORT", /Tài khoản chưa ghi khóa/]] as const)("says why nothing can be concluded: %s", (why, text) => {
  show(<ProgrammeView data={programme({ warning: warning({ why }), since: why === "HISTORY" ? { term_name: "Học kỳ 1", year_code: "2026-2027" } : null })} own />);
  expect(screen.getByText("Chưa xét được")).toBeTruthy();
  expect(screen.getByText(text)).toBeTruthy();
  expect(!!screen.queryByText(/Chỉ tính kết quả từ/)).toBe(why === "HISTORY");
});

it("calls nobody fine whose figures were not compared", async () => {
  Object.assign(here, { query: "class=66IT1", roles: ["LECTURER"] });
  const row = (n: number, status: string | null) => ({ student_code: `SV${n}`, display_name: `Sinh viên ${n}`, class_code: "66IT1", average_x100: 250, earned_credits: 9, total_credits: 150, failed: 0, behind: 0, absent_over: 0, warning: status, conditions: [], attention: 0 });
  fakeApi({ "GET /v1/advising/classes/66IT1": () => ({ class_code: "66IT1", items: [row(1, "CLEAR"), row(2, "OPEN"), row(3, "UNKNOWN"), row(4, null)], advisor: null, can_edit_contact: false, basis: "Điều 11.1" }) });
  show(<AdvisingHome />);
  const said = async (name: string) => (await screen.findByRole("rowheader", { name })).closest("tr")!.textContent;
  expect(await said("Sinh viên 1")).toContain("Không chạm điều kiện");
  expect(await said("Sinh viên 2")).toContain("Chưa đủ kết quả để xét");
  expect(await said("Sinh viên 3")).toContain("Chưa xét được");
  expect(await said("Sinh viên 4")).toContain("Chưa có kết quả");
});

it("sends no student to a room the exam has left", async () => {
  const exam = (over: Partial<OwnExam>): OwnExam => ({ exam_id: "e1", section_id: "s1", section_code: "A-01", course_code: "A", course_name: "Giải tích", term_id: "t", term_name: "Học kỳ 1", year_code: "2026-2027", kind: "FINAL", kind_label: "Thi cuối kỳ",
    starts_at: "2099-01-08T06:30:00+00:00", ends_at: "2099-01-08T08:00:00+00:00", note: "", published: true, candidate_no: "007", room_code: null, moved: true, rooms: ["H3-202"], past: false, ...over });
  fakeApi({ "GET /v1/exam-lists/me": () => ({ items: [exam({})] }) });
  show(<ExamsHome />);
  expect(await screen.findByText(/Phòng thi vừa đổi.*H3-202/)).toBeTruthy();
  expect(screen.getByText("007")).toBeTruthy();
  expect(screen.queryByText("Phòng thi")).toBeNull();
});

it("tells a student that an exam was put off for them instead of a room and a number", async () => {
  fakeApi({ "GET /v1/exam-lists/me": () => ({ items: [{ exam_id: "e1", section_id: "s1", section_code: "A-01", course_code: "A", course_name: "Giải tích", term_id: "t", term_name: "Học kỳ 1", year_code: "2026-2027", kind: "FINAL", kind_label: "Thi cuối kỳ",
    starts_at: "2099-01-08T06:30:00+00:00", ends_at: "2099-01-08T08:00:00+00:00", note: "", published: true, candidate_no: "007", room_code: "H3-202", moved: false, deferred: true, rooms: ["H3-202"], past: false }] }) });
  show(<ExamsHome />);
  expect(await screen.findByText("Đã được hoãn thi")).toBeTruthy();
  expect(screen.getByText(/sẽ báo lịch thi khác/)).toBeTruthy();
  expect(screen.queryByText("007")).toBeNull();
});

it("puts what the office can answer first and folds requests without a course", async () => {
  here.roles = ["TRAINING_OFFICER"];
  const item = (code: string, over: object) => ({ ticket_code: code, created_at: "2026-12-20T00:00:00+00:00", student_code: code, display_name: `Tên ${code}`, written: "môn gì đó", section_id: null, section_code: null, course_name: null, lecturer_name: null, enrolment_id: null, score_x10: null,
    letter: null, step: "OPEN", answer: null, can_answer: false, can_confirm: false, can_return: false, ...over });
  const known = { section_id: "s", section_code: "A-01", course_name: "Giải tích", enrolment_id: "e", score_x10: 70, letter: "B" };
  fakeApi({ "GET /v1/grades/appeals": () => ({ items: [item("L1", {}), item("K1", known), item("K2", { ...known, step: "KEEP", can_confirm: true, can_return: true, answer: { id: "a", reason: "Đã chấm lại", status: "PROPOSED", note: "" } })] }) });
  show(<AppealsPanel />);
  expect(await screen.findByRole("heading", { name: "2 hồ sơ phúc khảo, 1 hồ sơ chờ bạn" })).toBeTruthy();
  expect(screen.getByText("Chờ trưởng bộ môn phân công")).toBeTruthy(); // the other one is not for the office to do
  const order = screen.getAllByText(/^Tên [KL]\d · [KL]\d$/).map(node => node.textContent!.slice(-2));
  expect(order).toEqual(["K2", "K1", "L1"]);
  expect(screen.getByText(/^Tên L1/).closest("details")!.open).toBe(false);
});

function Reason() {
  const write = useRecordWrite();
  const [round, setRound] = useState(0);
  return (
    <section aria-label="Đơn" key={round}>
      <CheckedForm label="Đơn" submit="Gửi" onSubmit={() => void write.run({ preview: async () => recordPreview() as never, confirm: async () => ({}) as never }, { title: "Gửi?", confirmLabel: "Đồng ý" }).then(done => { if (done) setRound(1); })}>
        <Field label="Lý do"><textarea name="reason" /></Field><KeepTyped />
      </CheckedForm>
      <a href="/khac">Trang khác</a>
    </section>
  );
}

it("asks before a typed reason is left behind, and only then", async () => {
  show(<Reason />);
  const link = screen.getByRole("link", { name: "Trang khác" });
  link.addEventListener("click", event => event.preventDefault());
  fireEvent.click(link);
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.input(screen.getByLabelText("Lý do"), { target: { value: "Em bị ốm" } });
  await act(async () => {});
  fireEvent.click(link);
  expect(await screen.findByRole("dialog")).toBeTruthy();
});

it("keeps focus in the panel that is drawn anew after a write", async () => {
  show(<Reason />);
  const send = screen.getByRole("button", { name: "Gửi" });
  send.focus();
  fireEvent.click(send);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Đồng ý" }));
  await waitFor(() => expect(send.isConnected).toBe(false));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("region", { name: "Đơn" })));
});

it("says in English what the server wrote to a student, and leaves the rest as it came", () => {
  const text = "Nộp bài “Bài 1, phần 2”, lần 2 trong 3 lần, gồm 1 tệp.";
  expect(serverText(text)).toBe(text);
  document.documentElement.lang = "en";
  expect(serverText(text)).toBe("Hand in “Bài 1, phần 2”, attempt 2 of 3, with 1 file.");
  expect(serverText("Gửi đơn xin hoãn thi cuối kỳ Giải tích (A-01), 13:30–15:00 ngày 08/01/2027, tới Phòng Đào tạo.")).toBe("Ask the Training Office to postpone your final exam Giải tích (A-01), 13:30–15:00 on 08/01/2027.");
  expect(serverText("Đã quá hạn nộp: bài bị ghi là nộp muộn và trừ 20% số điểm.")).toContain("loses 20%");
  expect(serverText("Đơn này không còn chờ trả lời (được hoãn thi).")).toContain("(approved)");
  expect(serverText("Chỉ nhận tệp PDF, Word (.docx), ZIP, PNG hoặc JPG.")).toBe("Only these files are accepted: PDF, Word (.docx), ZIP, PNG or JPG.");
  expect(serverText("Một câu không có trong danh sách.")).toBe("Một câu không có trong danh sách.");
});

it("keeps the line in which a reason is being written, whatever class is searched for", async () => {
  Object.assign(here, { roles: ["TRAINING_OFFICER"] });
  const advisor = { subject_id: "g1", display_name: "Cô A", active: true, contact: "", since: "2026-09-01T00:00:00+00:00", mine: false };
  fakeApi({ "GET /v1/advising/classes": () => ({ items: Array.from({ length: 9 }, (_, n) => ({ class_code: `66IT${n + 1}`, students: 40, program_code: "CNTT", cohort: "K66", advisor })), can_assign: true, all_classes: true, lecturers: [] }) });
  show(<AdvisingHome />);
  fireEvent.click(await screen.findByRole("button", { name: /Thôi phân công lớp 66IT3/ }));
  fireEvent.change(screen.getByLabelText(/^Lý do/), { target: { value: "Cô A nghỉ" } });
  fireEvent.change(screen.getByRole("searchbox", { name: "Tìm lớp" }), { target: { value: "66IT7" } });
  expect((screen.getByLabelText(/^Lý do/) as HTMLTextAreaElement).value).toBe("Cô A nghỉ");
  expect(screen.getAllByRole("link", { name: /^Lớp 66IT/ }).map(link => link.textContent)).toEqual(["Lớp 66IT3", "Lớp 66IT7"]);
  fireEvent.click(screen.getByRole("button", { name: "Đóng" }));
  expect(screen.getAllByRole("link", { name: /^Lớp 66IT/ })).toHaveLength(1);
});
