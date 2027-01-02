// "Hôm nay", the page behind "/" on the running platform: what each kind of person sees first.
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { ShellActorContext, ShellRoleContext } from "@/lib/shell-actor";
import { scheduleApi, staffApi, ticketsApi, type ScheduleItem, type Ticket } from "@/lib/campus-ops-api";
import { classesApi, gradesApi } from "@/lib/records-api";
import { examsApi, overviewApi, teachingApi } from "@/lib/study-api";
import { trainingApi } from "@/lib/training-api";
import { answerQualityApi } from "@/lib/answer-quality-api";
import { TodayHome } from "./TodayHome";

const shell = vi.hoisted(() => ({ role: "student", actor: { loaded: true, roles: ["STUDENT"], displayName: "Trịnh Quang Thắng" as string | undefined } }));
vi.mock("../../components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => (
  <ShellRoleContext.Provider value={shell.role}><ShellActorContext.Provider value={shell.actor}>{children}</ShellActorContext.Provider></ShellRoleContext.Provider>
) }));
const flags = vi.hoisted(() => ({ loaded: true, closed: "" }));
vi.mock("../../lib/features", async original => ({ ...(await original<object>()),
  FeatureGate: ({ children, fallback }: { children: React.ReactNode; fallback?: React.ReactNode }) => <>{flags.loaded ? children : fallback}</>,
  useNavEnabled: () => () => true, useFeaturesLoaded: () => flags.loaded, usePageOpen: () => (href: string) => !flags.closed || !href.startsWith(flags.closed),
}));
vi.mock("../proactive/TodayTasks", () => ({ TodayTasks: () => <h2>Việc cần làm</h2> }));
vi.mock("../announcements/AnnouncementsHomeCard", () => ({ AnnouncementsHomeCard: () => null }));
vi.mock("@/lib/training-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/training-api")>()), trainingApi: { approvals: vi.fn(), years: vi.fn(), withdrawals: vi.fn() },
}));
vi.mock("@/lib/records-api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/records-api")>()), classesApi: { waiting: vi.fn() } }));
vi.mock("@/lib/study-api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/study-api")>()), overviewApi: { week: vi.fn() } }));
vi.mock("@/lib/answer-quality-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/answer-quality-api")>()), answerQualityApi: { report: vi.fn(), studentReports: vi.fn() },
}));
vi.mock("@/lib/campus-ops-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/campus-ops-api")>()),
  scheduleApi: { list: vi.fn() }, ticketsApi: { mine: vi.fn() }, staffApi: { queue: vi.fn() },
}));

const item = (id: string, kind: ScheduleItem["kind"], name: string, starts: string, ends: string): ScheduleItem => ({
  id, kind, course_code: "IT3090", course_name: name, starts_at: starts, ends_at: ends, location_label: "H3-204",
  instructor_display_name: "", note: "", source_system: "LOCAL_SYNTHETIC", editable: false,
});
const schedule = (...items: ScheduleItem[]) => vi.mocked(scheduleApi.list).mockResolvedValue({ items, page: { next_cursor: null, has_more: false, limit: 2000 }, sources: ["LOCAL_SYNTHETIC"], view: "STUDY" as const });
const EXAM = item("exam", "EXAM", "Thi cuối kỳ Cơ sở dữ liệu", "2027-01-05T07:30:00+07:00", "2027-01-05T09:00:00+07:00");
const LESSON = item("lesson", "CLASS", "Mạng máy tính", "2026-12-21T13:30:00+07:00", "2026-12-21T15:55:00+07:00");
const ticket = (id: string, status: string, title: string) => ({ id, code: id.toUpperCase(), title, status, updated_at: "2026-12-20T03:00:00Z" }) as unknown as Ticket;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-21T03:00:00Z")); // Monday 21/12/2026, 10:00 in Hanoi
  vi.clearAllMocks();
  window.sessionStorage.clear(); flags.loaded = true;
  shell.role = "student"; shell.actor = { loaded: true, roles: ["STUDENT"], displayName: "Trịnh Quang Thắng" };
  schedule(EXAM, LESSON);
  vi.mocked(classesApi.waiting).mockResolvedValue([]); vi.mocked(overviewApi.week).mockRejectedValue(new Error("off"));
  vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [ticket("a", "RESOLVED", "Đã xong"), ticket("b", "SUBMITTED", "Xin bảng điểm"), ticket("c", "NEED_INFO", "Hoãn thi")] } as never);
});
afterEach(() => { vi.useRealTimers(); cleanup(); });

it("greets a student by given name and says when and where the first lesson of today is", async () => {
  render(<TodayHome />);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Chào Thắng");
  expect(await screen.findByText("Hôm nay bạn có 1 buổi. Buổi đầu lúc 13:30, phòng H3-204.")).toBeVisible();
  const next = screen.getByRole("region", { name: "Sắp tới" });
  expect(within(next).getAllByRole("listitem").map(row => row.querySelector(".today-what strong")!.textContent)).toEqual(["Mạng máy tính", "Thi cuối kỳ Cơ sở dữ liệu"]);
  expect(screen.getByTestId("today-next-exam")).toHaveTextContent("Còn 15 ngày");
  expect(next).toHaveTextContent("Lịch này là mô phỏng");
});

it("puts the next exam in the first sentence, above today's tasks, once lessons are over", async () => {
  schedule(EXAM);
  render(<TodayHome />);
  const summary = await screen.findByText("Hôm nay bạn không có buổi học. Môn thi gần nhất còn 15 ngày.");
  expect(summary.compareDocumentPosition(screen.getByRole("heading", { name: "Việc cần làm" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it("speaks of teaching and of watching to a lecturer whose next entry is an exam they watch", async () => {
  shell.role = "lecturer"; shell.actor = { loaded: true, roles: ["LECTURER"], displayName: "Nguyễn Văn Bình" };
  schedule({ ...EXAM, course_name: "Coi thi — Cơ sở dữ liệu" });
  render(<TodayHome />);
  expect(await screen.findByText("Hôm nay bạn không có buổi dạy. Buổi coi thi gần nhất còn 15 ngày.")).toBeVisible();
  expect(screen.queryByText(/Môn thi gần nhất/)).toBeNull();
});

it("lists the cases still open, the one waiting for the student first", async () => {
  render(<TodayHome />);
  const cases = await screen.findByRole("region", { name: "Hồ sơ đang xử lý" });
  await within(cases).findByText("Hoãn thi");
  expect(within(cases).getAllByRole("listitem").map(row => row.querySelector("strong")!.textContent)).toEqual(["Hoãn thi", "Xin bảng điểm"]);
  expect(within(cases).getByRole("link", { name: /Hoãn thi/ })).toHaveAttribute("href", "/tickets?id=c");
});

it("offers to load the timetable again when it failed", async () => {
  vi.mocked(scheduleApi.list).mockRejectedValueOnce(new Error("down"));
  render(<TodayHome />);
  const next = await screen.findByRole("region", { name: "Sắp tới" });
  await within(next).findByText("Chưa tải được lịch.");
  fireEvent.click(within(next).getByRole("button", { name: "Thử lại" }));
  expect(await within(next).findByText("Mạng máy tính")).toBeVisible();
});

it("asks nothing private of the server for a visitor and invites them to sign in", async () => {
  shell.role = "guest"; shell.actor = { loaded: true, roles: [], displayName: undefined };
  render(<TodayHome />);
  expect(await screen.findByRole("heading", { name: "Đăng nhập để xem phần của bạn" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Sắp tới" })).toBeNull();
  expect(scheduleApi.list).not.toHaveBeenCalled(); expect(ticketsApi.mine).not.toHaveBeenCalled(); expect(staffApi.queue).not.toHaveBeenCalled();
});

it("shows the queue to a support officer, and does not ask for it as a knowledge administrator", async () => {
  vi.mocked(staffApi.queue).mockResolvedValue({ items: [], counts: { SUBMITTED: 4, IN_REVIEW: 2, NEED_INFO: 1 }, overdue: 3 } as never);
  shell.role = "staff"; shell.actor = { loaded: true, roles: ["SUPPORT_OFFICER"], displayName: "Phòng Công tác sinh viên" };
  const first = render(<TodayHome />);
  expect(await screen.findByText("Có 6 hồ sơ đang chờ, trong đó 3 hồ sơ quá hạn.")).toBeVisible();
  expect(scheduleApi.list).not.toHaveBeenCalled();
  first.unmount(); vi.mocked(staffApi.queue).mockClear();
  shell.role = "admin"; shell.actor = { loaded: true, roles: ["KNOWLEDGE_ADMIN"], displayName: "Quản trị nguồn" };
  vi.mocked(answerQualityApi.report).mockRejectedValue(new Error("off"));
  vi.mocked(answerQualityApi.studentReports).mockResolvedValue({ groups: [{ question: "Học phí?", count: 2, ids: ["a"], last_at: "2026-12-20T03:00:00Z", decision: null, open: true }], samples: [] } as never);
  render(<TodayHome />);
  await waitFor(() => expect(screen.getByRole("link", { name: /^Nguồn tài liệu/ })).toBeVisible());
  expect(await screen.findByText("Có 1 câu hỏi trợ lý chưa trả lời được vì thiếu văn bản.")).toBeVisible();
  expect(staffApi.queue).not.toHaveBeenCalled();
});

it("tells the board how many year plans wait for them, and the training office which requests do", async () => {
  vi.mocked(trainingApi.years).mockResolvedValue([{ status: "APPROVED" }, { status: "SUBMITTED" }] as never);
  vi.mocked(trainingApi.approvals).mockResolvedValue([{ id: "y", code: "2026", name: "Năm học 2026–2027", status: "SUBMITTED" }] as never);
  vi.mocked(trainingApi.withdrawals).mockResolvedValue([] as never);
  shell.role = "board"; shell.actor = { loaded: true, roles: ["ACADEMIC_BOARD"], displayName: "PGS.TS. Hà Quang Hưng" };
  const board = render(<TodayHome />);
  expect(await screen.findByText("Có 1 kế hoạch năm học đang chờ bạn duyệt.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Mở phê duyệt" })).toHaveAttribute("href", "/training/approvals");
  expect(trainingApi.withdrawals).not.toHaveBeenCalled();
  board.unmount(); vi.mocked(trainingApi.approvals).mockClear();
  shell.role = "training"; shell.actor = { loaded: true, roles: ["TRAINING_OFFICER"], displayName: "Đặng Thu Trang" };
  render(<TodayHome />);
  expect(await screen.findByText("Không có việc nào đang chờ Phòng Đào tạo.")).toBeVisible();
  expect(trainingApi.approvals).not.toHaveBeenCalled();
  expect(screen.queryByRole("heading", { name: "Yêu cầu rút bớt học phần" })).toBeNull(); // the blue card says it
});

it("counts what waits for the training office on the blue card, each number where it is answered, and nothing that is zero", async () => {
  vi.mocked(trainingApi.withdrawals).mockResolvedValue([] as never);
  vi.mocked(classesApi.waiting).mockResolvedValue([{ kind: "TO_PUBLISH", count: 2 }, { kind: "APPEALS_OFFICE", count: 2 }, { kind: "DEFERRALS", count: 1 }]);
  shell.role = "training"; shell.actor = { loaded: true, roles: ["TRAINING_OFFICER"], displayName: "Đặng Thu Trang" };
  render(<TodayHome />);
  expect(await screen.findByText("Có 5 việc đang chờ Phòng Đào tạo.")).toBeVisible();
  const side = screen.getByRole("complementary", { name: "Việc của Phòng Đào tạo" });
  expect(within(side).getAllByRole("link").map(link => [link.textContent, link.getAttribute("href")])).toEqual([
    ["2Bảng điểm chờ duyệt, công bố", "/grades/approvals"], ["2Hồ sơ phúc khảo", "/grades/approvals"], ["1Đơn xin hoãn thi", "/exams?tab=requests"]]);
  expect(screen.queryByRole("heading", { name: "Việc ở lớp học" })).toBeNull(); // not the same things a second time
});

it("names what waits for the training office, each row opening the thing itself, and asks only for the kinds that wait", async () => {
  vi.mocked(trainingApi.withdrawals).mockResolvedValue([{ id: "w1", course_code: "IT3090", student_code: "SV01", reason: "Trùng lịch làm", created_at: "2026-12-20T02:00:00Z" }] as never);
  vi.mocked(classesApi.waiting).mockResolvedValue([{ kind: "TO_PUBLISH", count: 4 }, { kind: "APPEALS_OFFICE", count: 1 }, { kind: "DEFERRALS", count: 1 }]);
  const sheet = (n: number) => ({ id: `s${n}`, section_code: `EN2010-0${n}`, course_name: `Tiếng Anh ${n}`, overdue: n === 1, due_on: "2027-01-05" });
  const queue = vi.spyOn(gradesApi, "queue").mockResolvedValue({ to_approve: [], to_publish: [1, 2, 3, 4].map(sheet), changes: [], can_publish: true } as never);
  const appeals = vi.spyOn(gradesApi, "appeals").mockResolvedValue({ items: [{ ticket_code: "HS-1", section_id: "k1", student_code: "SV02", display_name: "Lý Hữu Sơn", course_name: "Kinh tế xây dựng", step: "KEEP", can_return: true, created_at: "2026-12-26T02:00:00Z" },
    { ticket_code: "HS-2", section_id: "k1", student_code: "SV03", display_name: "Chờ bộ môn", course_name: "Kinh tế xây dựng", step: "OPEN", can_assign: false, created_at: "2026-12-26T02:00:00Z" }] } as never);
  const later = vi.spyOn(examsApi, "requests").mockRejectedValue(new Error("off")), teaching = vi.spyOn(teachingApi, "all");
  shell.role = "training"; shell.actor = { loaded: true, roles: ["TRAINING_OFFICER"], displayName: "Đặng Thu Trang" };
  render(<TodayHome />);
  const list = (await screen.findByRole("heading", { name: "Việc chờ xử lý" })).closest("section")!;
  const rows = within(within(list).getByRole("list")).getAllByRole("link");
  expect(rows.map(row => row.getAttribute("href"))).toEqual(["/classes?id=s1&tab=grades", "/classes?id=s2&tab=grades", "/classes?id=s3&tab=grades", "/grades/approvals", "/training?tab=queues"]); // three of a kind at most
  expect(rows[0]).toHaveTextContent(/Tiếng Anh 1.*Bảng điểm chờ công bố · EN2010-01.*Quá hạn/);
  expect(rows[3]).toHaveTextContent(/Lý Hữu Sơn.*Phúc khảo · Kinh tế xây dựng/); // the one that waits for the department is not work for the office
  expect(screen.getByText("Có 7 việc đang chờ Phòng Đào tạo.")).toBeVisible(); // a list that could not be read takes nothing from the number
  expect(queue).toHaveBeenCalledTimes(1); expect(teaching).not.toHaveBeenCalled();
  for (const spy of [queue, appeals, later, teaching]) spy.mockRestore();
});

it("does not say a second time, as work of the classes, which exams a lecturer watches", async () => {
  vi.mocked(classesApi.waiting).mockResolvedValue([{ kind: "EXAM_WATCH", exam_id: "e1", section_id: "s1", section_code: "MI-1", course_name: "Hình học họa hình", room_code: "H6-201", starts_at: "2027-01-05T06:30:00Z" }]);
  shell.role = "lecturer"; shell.actor = { loaded: true, roles: ["LECTURER"], displayName: "ThS. Đỗ Anh Tuấn" };
  const { container } = render(<TodayHome />);
  await waitFor(() => expect(container.querySelector("[data-tile=cases] [data-hold]")).toBeNull());
  expect(screen.queryByRole("heading", { name: "Việc ở lớp học" })).toBeNull();
});

it("counts every kind of work of the training office, also when more than four wait", async () => {
  vi.mocked(trainingApi.withdrawals).mockResolvedValue([] as never);
  vi.mocked(classesApi.waiting).mockResolvedValue([{ kind: "TO_PUBLISH", count: 1 }, { kind: "TO_CORRECT", count: 1 }, { kind: "APPEALS_OFFICE", count: 1 }, { kind: "DEFERRALS", count: 1 }, { kind: "TEACHING_REQUESTS", count: 3 }]);
  shell.role = "training"; shell.actor = { loaded: true, roles: ["TRAINING_OFFICER"], displayName: "Đặng Thu Trang" };
  render(<TodayHome />);
  expect(await screen.findByText("Có 7 việc đang chờ Phòng Đào tạo.")).toBeVisible();
  expect(within(screen.getByRole("complementary", { name: "Việc của Phòng Đào tạo" })).getAllByRole("link")).toHaveLength(5);
});

it("does not tell the training office that nothing waits when that could not be read", async () => {
  vi.mocked(trainingApi.withdrawals).mockResolvedValue([] as never);
  vi.mocked(classesApi.waiting).mockRejectedValue(new Error("off"));
  shell.role = "training"; shell.actor = { loaded: true, roles: ["TRAINING_OFFICER"], displayName: "Đặng Thu Trang" };
  render(<TodayHome />);
  expect(await screen.findByRole("button", { name: /Thử lại/ })).toBeVisible();
  expect(screen.queryByText("Không có việc nào đang chờ Phòng Đào tạo.")).toBeNull();
});

it("shows the board what is late this week beside the plans, and only the plans when the week is not switched on", async () => {
  vi.mocked(trainingApi.approvals).mockResolvedValue([] as never);
  vi.mocked(overviewApi.week).mockResolvedValue({ cases: { open: 90, overdue: 61, new_in_7_days: 3 }, grades: true, totals: { overdue: 4 }, to_make_up: 2 } as never);
  shell.role = "board"; shell.actor = { loaded: true, roles: ["ACADEMIC_BOARD"], displayName: "PGS.TS. Hà Quang Hưng" };
  const first = render(<TodayHome />);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/^Chào Hà Quang Hưng$/);
  const late = await screen.findByRole("link", { name: /61\s*Hồ sơ thủ tục quá hạn/ });
  expect(late).toHaveAttribute("href", "/overview"); expect(late).toHaveAttribute("data-late");
  expect(screen.getByText("Không có kế hoạch nào chờ duyệt. Có 61 hồ sơ thủ tục đã quá hạn.")).toBeVisible();
  first.unmount(); vi.mocked(overviewApi.week).mockRejectedValue(new Error("off"));
  render(<TodayHome />);
  const side = await screen.findByRole("complementary", { name: "Kế hoạch năm học" });
  await waitFor(() => expect(within(side).getAllByRole("link").map(link => link.textContent)).toEqual(["0Kế hoạch chờ bạn duyệt"]));
});

it("calls a case overdue on the first page as the page of the cases does, after what the student has to do", async () => {
  vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [ticket("b", "IN_REVIEW", "Xin bảng điểm"), { ...ticket("d", "SUBMITTED", "Giấy xác nhận"), overdue: true }, { ...ticket("c", "NEED_INFO", "Hoãn thi"), overdue: true }] } as never);
  render(<TodayHome />);
  const cases = await screen.findByRole("region", { name: "Hồ sơ đang xử lý" });
  const rows = await within(cases).findAllByRole("listitem");
  expect(rows.map(row => [row.querySelector("strong")!.textContent, row.querySelector(".campus-pill")!.textContent])).toEqual([
    ["Hoãn thi", "Cần bổ sung thông tin"], ["Giấy xác nhận", "Quá hạn"], ["Xin bảng điểm", "Đang xử lý"]]);
});

it("names the next entry and this week on the blue card, lessons already over included", async () => {
  schedule(item("past", "CLASS", "Đại số", "2026-12-21T07:00:00+07:00", "2026-12-21T09:25:00+07:00"), LESSON, EXAM);
  render(<TodayHome />);
  const side = await screen.findByRole("complementary", { name: "Tiếp theo" });
  await within(side).findByText("Mạng máy tính");
  expect(side).toHaveTextContent("Còn 3 giờ"); expect(side).toHaveTextContent("Thứ Hai 21/12, 13:30 –\u2060 15:55");
  const week = within(side).getByRole("list", { name: "Tuần này" });
  expect(within(week).getAllByRole("listitem")).toHaveLength(7);
  expect(within(week).getByRole("listitem", { name: "Thứ Hai 21/12, 2 lịch" })).toHaveAttribute("data-today");
  expect(within(screen.getByRole("region", { name: "Sắp tới" })).queryByText("Đại số")).toBeNull();
});

it("lists what an officer should start with, the oldest deadline first, without the cases that wait for a student", async () => {
  const due = (id: string, status: string, at: string) => ({ ...ticket(id, status, `Hồ sơ ${id}`), owner_display: "An", due_at: at });
  vi.mocked(staffApi.queue).mockResolvedValue({ items: [due("a", "SUBMITTED", "2026-12-23T03:00:00Z"), due("b", "NEED_INFO", "2026-12-01T03:00:00Z"), due("c", "IN_REVIEW", "2026-12-18T03:00:00Z"), due("d", "RESOLVED", "2026-12-01T03:00:00Z")], counts: { SUBMITTED: 1, IN_REVIEW: 1, NEED_INFO: 1 }, overdue: 1 } as never);
  shell.role = "staff"; shell.actor = { loaded: true, roles: ["SUPPORT_OFFICER"], displayName: "Phòng Công tác sinh viên" };
  render(<TodayHome />);
  const list = await screen.findByRole("region", { name: "Làm trước" });
  await within(list).findByText("Hồ sơ c");
  expect(within(list).getAllByRole("listitem").map(row => row.textContent)).toEqual(["Hồ sơ cAn · CQuá hạn 3 ngày", "Hồ sơ aAn · ACòn 2 ngày"]);
  expect(within(list).getByRole("link", { name: /Hồ sơ c/ })).toHaveAttribute("href", "/staff?id=c");
});

it("offers another try when the numbers of a desk cannot be read", async () => {
  vi.mocked(staffApi.queue).mockRejectedValueOnce(new Error("down")).mockResolvedValueOnce({ items: [], counts: {}, overdue: 0 } as never);
  shell.role = "staff"; shell.actor = { loaded: true, roles: ["SUPPORT_OFFICER"], displayName: "Phòng Công tác sinh viên" };
  render(<TodayHome />);
  fireEvent.click(await screen.findByRole("button", { name: "Thử lại" }));
  expect(await screen.findByText("Không có hồ sơ nào đang chờ xử lý.")).toBeVisible();
});

it("marks a question asked here so the chat sends it once", () => {
  render(<TodayHome />);
  const form = screen.getByRole("search", { name: "Đặt câu hỏi cho trợ lý học vụ" });
  form.addEventListener("submit", event => event.preventDefault());
  fireEvent.change(within(form).getByRole("textbox"), { target: { value: "  Học phí bao nhiêu?  " } });
  fireEvent.submit(form);
  expect(window.sessionStorage.getItem("campus247_ask")).toBe("Học phí bao nhiêu?");
});

it("has no box and no ready questions for the assistant while the assistant is switched off", () => {
  flags.closed = "/chat";
  const { container } = render(<TodayHome />);
  flags.closed = "";
  expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
  expect(container.querySelector('[action="/chat"], a[href^="/chat"]')).toBeNull();
});

it("shows nothing a guest or a student would see while the shell still asks who is signed in", () => {
  shell.role = null as unknown as string; shell.actor = { loaded: false, roles: [], displayName: undefined };
  render(<TodayHome />);
  expect(screen.queryByRole("navigation", { name: "Mở nhanh" })).toBeNull();
  expect(screen.queryByText("Đăng nhập để xem phần của bạn")).toBeNull();
  expect(screen.queryByText("Bạn muốn làm việc gì hôm nay?")).toBeNull();
  expect(scheduleApi.list).not.toHaveBeenCalled();
});

it("holds the place of a card until it is known whether it is switched on, so the page does not jump", () => {
  flags.loaded = false;
  const { container, rerender } = render(<TodayHome />);
  expect(container.querySelector("[data-tile=tasks] .today-held")).not.toBeNull();
  expect(screen.queryByRole("heading", { name: "Việc cần làm" })).toBeNull();
  flags.loaded = true;
  rerender(<TodayHome />);
  expect(container.querySelector("[data-tile=tasks] .today-held:not([data-hold])")).toBeNull(); // [data-hold] is the work of the classes, still loading
  expect(screen.getByRole("heading", { name: "Việc cần làm" })).toBeVisible();
});
