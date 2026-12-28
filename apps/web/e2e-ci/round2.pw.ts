import { expect, test, type Page } from "@playwright/test";
import { as } from "./sign-in";

// Round 2 of the class records (docs/ACADEMIC_RECORDS_ROUND2_PLAN_20261225.md), after records.pw.ts published the marks of PM-01. Each step is
// done by the account it belongs to; nothing scans files in this application, so a file is refused.
const COURSE = "Nhập môn phần mềm (dữ liệu thử)";
const PHONE = { viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true };
test.describe.configure({ mode: "serial" });
test.afterEach(async ({ browser }) => { for (const context of browser.contexts()) await context.close(); });
const agree = (page: Page, name: string) => page.getByRole("dialog").getByRole("button", { name, exact: true }).click();
const fits = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
const openPart = async (page: Page, part: string) => {
  await page.getByRole("link", { name: COURSE }).filter({ hasText: "PM-01" }).first().click();
  await page.getByRole("navigation", { name: "Các phần của lớp" }).getByRole("link", { name: part, exact: true }).click();
};

test("coursework: set, handed in on a phone, marked, given back", async ({ browser }) => {
  const lecturer = await as(browser, "lecturer", "/classes");
  await openPart(lecturer, "Bài tập");
  await lecturer.getByRole("button", { name: "Giao bài tập" }).click();
  await lecturer.getByLabel("Tên bài tập").fill("Bài tập chương 1");
  await lecturer.getByLabel("Đề bài").fill("Câu 1.\nCâu 2.");
  await lecturer.getByRole("button", { name: "Giao bài", exact: true }).click();
  await agree(lecturer, "Giao bài");
  await expect(lecturer.getByRole("link", { name: /Bài tập chương 1/ })).toContainText("0/50 đã nộp");

  const student = await as(browser, "student", "/", PHONE);
  await student.getByRole("link", { name: /Bài tập chưa nộp/ }).click();
  await expect(student.getByRole("heading", { name: "Bài tập chương 1" })).toBeVisible();
  await fits(student);
  await student.getByLabel("Tệp bài làm").setInputFiles({ name: "bai.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 bai") });
  await expect(student.getByRole("alert").filter({ hasText: "quét mã độc" })).toBeVisible(); // no scanner, no file
  await student.getByLabel("Bài làm", { exact: true }).fill("Lời giải của em");
  await student.getByRole("button", { name: "Nộp bài", exact: true }).click();
  await agree(student, "Nộp bài");
  await expect(student.getByRole("heading", { name: "Bài đã nộp" })).toBeVisible();

  await lecturer.reload();
  await lecturer.getByRole("link", { name: /Bài tập chương 1/ }).click();
  await expect(lecturer.getByText("Lời giải của em")).toBeVisible();
  await lecturer.getByLabel("Điểm của Tài khoản thử student", { exact: true }).fill("8,5");
  await lecturer.getByLabel("Nhận xét cho Tài khoản thử student", { exact: true }).fill("Trình bày tốt");
  await lecturer.getByRole("button", { name: "Lưu điểm" }).click();
  await agree(lecturer, "Lưu điểm");
  await student.reload();
  await expect(student.getByRole("heading", { name: "Bài đã nộp" })).toBeVisible();
  await expect(student.locator("main")).not.toContainText("8,5"); // not before it is given back
  await lecturer.getByRole("button", { name: /^Trả bài cho 1/ }).click();
  await agree(lecturer, "Trả bài");
  await expect(lecturer.getByText(/1 đã trả bài/)).toBeVisible();
  await student.reload();
  await expect(student.getByRole("region", { name: "Kết quả" })).toContainText("8,5");
  await expect(student.getByText("Trình bày tốt")).toBeVisible();
});

test("an advisor sees the class while assigned, and nothing the moment it ends", async ({ browser }) => {
  const office = await as(browser, "training", "/advising");
  await office.getByRole("button", { name: /^Phân công/ }).click();
  await office.getByLabel("Giảng viên").selectOption({ label: "Tài khoản thử lecturer (CNPM)" });
  await office.getByRole("button", { name: "Phân công", exact: true }).click();
  await agree(office, "Phân công");
  await expect(office.getByText("Cố vấn: Tài khoản thử lecturer")).toBeVisible();

  const advisor = await as(browser, "lecturer", "/advising", PHONE);
  await advisor.getByRole("link", { name: "Lớp 66PM1" }).click();
  await expect(advisor.getByRole("row", { name: /SIM-\d{4} Tài khoản thử student / })).toBeVisible();
  await fits(advisor);
  await advisor.getByRole("link", { name: "Tài khoản thử student", exact: true }).click();
  await expect(advisor.getByRole("heading", { name: "Kết quả học tập" })).toBeVisible();
  await fits(advisor);
  const address = advisor.url();

  const student = await as(browser, "student", "/programme");
  await expect(student.getByText("Tài khoản thử lecturer")).toBeVisible();
  await expect(student.getByText(/quyết định cảnh báo học tập là của trường/)).toBeVisible();
  const head = await as(browser, "head", address);
  await expect(head.getByText("Không tìm thấy sinh viên")).toBeVisible(); // another lecturer

  await office.getByRole("button", { name: /^Thôi phân công/ }).click();
  await office.getByLabel(/^Lý do/).fill("Kết thúc nhiệm kỳ cố vấn");
  await office.getByRole("form", { name: "Thôi phân công" }).getByRole("button", { name: "Thôi phân công" }).click();
  await agree(office, "Thôi phân công");
  await expect(office.getByText("Chưa có cố vấn")).toBeVisible();
  await advisor.reload();
  await expect(advisor.getByText("Không tìm thấy sinh viên")).toBeVisible();
});

test("an exam list: made, proctors named, published, and the student reads number and room", async ({ browser }) => {
  const office = await as(browser, "training", "/exams");
  await office.getByRole("checkbox", { name: /PM-01/ }).check();
  await office.getByRole("button", { name: "Lập 1 danh sách" }).click();
  await agree(office, "Lập danh sách");
  const student = await as(browser, "student", "/exams", PHONE);
  await expect(student.getByText(/Chưa có số báo danh/)).toBeVisible(); // a draft is the office's own
  await office.getByRole("link", { name: /PM-01/ }).click();
  await expect(office.getByRole("region", { name: /^Phòng H1-/ })).toHaveCount(2);
  // On paper nothing scrolls: the page is as long as its last room, so that no candidate is left out of the print.
  await office.emulateMedia({ media: "print" });
  expect(await office.evaluate(() => document.documentElement.scrollHeight - [...document.querySelectorAll(".rec-exam-room")].at(-1)!.getBoundingClientRect().bottom - scrollY)).toBeGreaterThanOrEqual(-1);
  await office.emulateMedia({ media: null });
  await office.getByRole("button", { name: "Phân công giám thị" }).click();
  await office.getByLabel("Phòng H1-101, giám thị 1").selectOption({ label: "Tài khoản thử head (CNPM)" });
  await office.getByRole("button", { name: "Lưu phân công" }).click();
  await agree(office, "Lưu phân công");
  await expect(office.getByText("Giám thị 1: Tài khoản thử head")).toBeVisible();
  await office.goto("/exams");
  await office.getByRole("checkbox", { name: /PM-01/ }).check();
  await office.getByRole("button", { name: "Công bố 1 danh sách" }).click();
  await agree(office, "Công bố");
  await expect(office.getByText("1/1 kỳ thi sắp tới đã công bố danh sách")).toBeVisible();
  await student.reload();
  await expect(student.getByText(/^\d{3}$/)).toBeVisible();
  await expect(student.getByText(/^H1-10[12]$/)).toBeVisible();
  await fits(student);
  const proctor = await as(browser, "head", "/exams", PHONE);
  await proctor.getByRole("link", { name: /Phòng H1-101/ }).click();
  await expect(proctor.getByRole("region", { name: /^Phòng H1-/ })).toHaveCount(1); // their own room only
  await expect(proctor.getByText(/Chưa đến giờ thi/)).toBeVisible();
  await fits(proctor);
});

test("a request to sit the exam later goes to the training office", async ({ browser }) => {
  const student = await as(browser, "student-two", "/exams?tab=requests");
  await expect(student.getByText("Chưa có đơn nào")).toBeVisible();
  const office = await as(browser, "training", "/exams?tab=requests");
  await expect(office.getByText("Không có đơn nào đang chờ")).toBeVisible();
  await student.getByRole("button", { name: "Xin hoãn thi" }).click(); // the marks are out, but the exam is still to come: the right to ask stays
  await student.getByLabel(/^Lý do/).fill("Em nằm viện đúng ngày thi");
  await student.getByRole("button", { name: "Gửi đơn", exact: true }).click();
  await agree(student, "Gửi đơn");
  await expect(student.getByText("Chờ trả lời")).toBeVisible();
  await office.reload();
  await expect(office.getByText("1 đơn hoãn thi chờ trả lời")).toBeVisible();
  await office.getByRole("button", { name: /^Không cho/ }).click();
  await office.getByLabel(/^Lý do/).fill("Thiếu giấy xác nhận của bệnh viện");
  await office.getByRole("form", { name: "Không cho hoãn thi" }).getByRole("button", { name: "Không cho hoãn" }).click();
  await agree(office, "Không cho hoãn");
  await student.reload();
  await expect(student.getByText(/Thiếu giấy xác nhận của bệnh viện/)).toBeVisible();
});

test("a session is called off and made up, and the class sees the new day", async ({ browser }) => {
  const lecturer = await as(browser, "lecturer", "/teaching");
  await lecturer.getByRole("button", { name: "Xin nghỉ dạy một buổi" }).click();
  await lecturer.getByLabel("Buổi xin nghỉ").selectOption({ index: 1 });
  await lecturer.getByLabel(/^Lý do/).fill("Đi hội thảo khoa học");
  await lecturer.getByLabel("Đề xuất luôn buổi dạy bù").uncheck();
  await lecturer.getByRole("button", { name: "Gửi đơn", exact: true }).click();
  await agree(lecturer, "Gửi đơn");
  await expect(lecturer.getByText("Chờ Phòng Đào tạo")).toBeVisible();

  const office = await as(browser, "training", "/teaching");
  await office.getByRole("button", { name: /^Duyệt/ }).click();
  await office.getByLabel("Xếp ngày, giờ hoặc phòng khác").check();
  const day = await office.evaluate(() => { // the classes of the sample meet on yesterday's weekday: any other day but Sunday is free
    const now = Date.now() + 7 * 3600000, taken = [0, new Date(now - 86400000).getUTCDay()], d = new Date(now + 20 * 86400000);
    while (taken.includes(d.getUTCDay())) d.setUTCDate(d.getUTCDate() + 1);
    return d.toISOString().slice(0, 10); });
  await office.getByLabel("Ngày dạy bù").fill(day);
  await office.getByLabel("Phòng", { exact: true }).selectOption({ index: 1 });
  await office.getByRole("form", { name: "Duyệt đơn" }).getByRole("button", { name: "Duyệt đơn" }).click();
  await agree(office, "Duyệt đơn");
  await expect(office.getByRole("heading", { name: "Buổi dạy bù đã xếp" })).toBeVisible();
  const student = await as(browser, "student", "/classes", PHONE);
  await openPart(student, "Lịch học");
  await expect(student.getByText(new RegExp(`Thứ .*${day.slice(8)}/${day.slice(5, 7)}`, "i"))).toBeVisible();
});

test("an appeal is marked again by somebody else, agreed to by the office, and closes the case", async ({ browser }) => {
  test.setTimeout(150_000);
  const student = await as(browser, "student", "/tickets");
  // The desk takes a few cases a minute from one person, and the journeys before this one have sent some: the same key is sent again until it is taken.
  await expect.poll(() => student.evaluate(async course => {
    const r = await fetch("/v1/tickets", { method: "POST", credentials: "include", headers: { "Content-Type": "application/json", "Idempotency-Key": "appeal-1" }, body: JSON.stringify({ service_kind: "GRADE_APPEAL", title: "Phúc khảo", summary: "Em xin chấm lại bài thi cuối kỳ", fields: { course } }) });
    return r.ok;
  }, COURSE), { timeout: 75_000, intervals: [5_000] }).toBe(true);
  // The lecturer of the class reads that there is a case and can answer nothing.
  const lecturer = await as(browser, "lecturer", "/classes");
  await openPart(lecturer, "Điểm");
  await expect(lecturer.getByText("Bài thi do một giảng viên khác chấm lại")).toBeVisible();
  await expect(lecturer.getByRole("button", { name: /^Giữ nguyên điểm/ })).toHaveCount(0);
  const head = await as(browser, "head", "/grades/approvals");
  await head.getByRole("button", { name: /^Phân công người chấm/ }).click();
  const examiner = head.getByLabel("Người chấm phúc khảo");
  await expect(examiner.getByRole("option", { name: "Tài khoản thử lecturer (CNPM)", exact: true })).toHaveCount(0);
  await examiner.selectOption({ label: "Tài khoản thử lecturer-two (CNPM)" });
  await head.getByRole("form", { name: "Phân công người chấm" }).getByRole("button", { name: "Phân công", exact: true }).click();
  await agree(head, "Phân công");
  await expect(head.getByText("Người chấm phúc khảo: Tài khoản thử lecturer-two")).toBeVisible();
  const second = await as(browser, "lecturer-two", "/classes");
  await second.getByRole("button", { name: /^Giữ nguyên điểm/ }).click();
  await second.getByLabel(/^Vì sao giữ nguyên/).fill("Đã chấm lại, tổng điểm từng câu không đổi");
  await second.getByRole("button", { name: "Gửi đề nghị", exact: true }).click();
  await agree(second, "Gửi đề nghị");
  await expect(second.getByText("Chờ xác nhận giữ nguyên điểm")).toBeVisible();
  const office = await as(browser, "training", "/grades/approvals");
  await office.getByRole("button", { name: /^Xác nhận/ }).click();
  await agree(office, "Xác nhận");
  await expect(office.getByRole("button", { name: /^Xác nhận/ })).toHaveCount(0);
  await student.reload();
  await expect(student.getByText("Đã giải quyết").first()).toBeVisible();
});

test("the board reads numbers and no name", async ({ browser }) => {
  const board = await as(browser, "board", "/overview", PHONE);
  await expect(board.getByRole("heading", { name: "Theo bộ môn" })).toBeVisible();
  await expect(board.locator("main")).not.toContainText(/Tài khoản thử|SIM-/);
  await fits(board);
  const student = await as(browser, "student", "/overview");
  await expect(student.locator("main")).toContainText(/dành cho|không có quyền/i);
});
