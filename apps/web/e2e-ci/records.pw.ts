import { expect, test, type Page } from "@playwright/test";
import { as, PASSWORD, signIn } from "./sign-in";

// One class from the first attendance to the mark a student reads (docs/ACADEMIC_RECORDS_PLAN_20261224.md, section 12.1), each step
// done by the account it belongs to. The class, its 50 students and its sessions come from scripts/ci/sample_classes.py.
const COURSE = "Nhập môn phần mềm (dữ liệu thử)";
const PHONE = { viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true };
test.describe.configure({ mode: "serial" });
test.afterEach(async ({ browser }) => { for (const context of browser.contexts()) await context.close(); });

const openClass = async (page: Page, part: string) => {
  await page.getByRole("link", { name: COURSE }).filter({ hasText: "PM-01" }).first().click();
  await page.getByRole("navigation", { name: "Các phần của lớp" }).getByRole("link", { name: part, exact: true }).click();
};
const agree = (page: Page, name: string) => page.getByRole("dialog").getByRole("button", { name, exact: true }).click();
/** The page fits the screen: nothing makes it scroll sideways. */
const fits = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);

test("a lecturer records a class of 50 on a phone: one tap for each absent student and two to save", async ({ browser }) => {
  const page = await as(browser, "lecturer", "/classes", PHONE);
  await expect(page.getByRole("link", { name: /PM-02/ })).toHaveCount(0); // taught by somebody else
  await openClass(page, "Sinh viên");
  await expect(page.getByRole("heading", { name: "50 sinh viên" })).toBeVisible();
  await expect(page.locator("tr").filter({ hasText: "Tài khoản thử student-two" })).toContainText(/SIM-\d{4}/); // the code goes with the name
  await fits(page);
  await page.getByRole("link", { name: "Điểm danh", exact: true }).click();
  await page.locator(".rec-sessions a").filter({ hasNotText: "cần ghi lý do" }).first().click();
  await expect(page.getByRole("button", { name: "Lưu điểm danh" })).toBeVisible();
  await fits(page);
  let taps = 0;
  const tap = async (target: ReturnType<Page["getByRole"]>) => { taps += 1; await target.tap(); };
  const away = ["Tài khoản thử student-two", "Sinh viên thử 03", "Sinh viên thử 40"];
  for (const name of away) await tap(page.getByRole("group", { name }).getByText("Vắng", { exact: true }));
  await expect(page.getByRole("group", { name: "Lưu điểm danh" })).toContainText("47 có mặt");
  await tap(page.getByRole("button", { name: "Lưu điểm danh" }));
  await tap(page.getByRole("dialog").getByRole("button", { name: "Lưu điểm danh" }));
  await expect(page.getByText(/47 có mặt, 3 không phép/)).toBeHidden(); // back at the sessions that still wait
  expect(taps).toBe(away.length + 2);
  await page.getByRole("button", { name: /Đã điểm danh/ }).click();
  await expect(page.getByText(/47 có mặt, 3 không phép/)).toBeVisible();
  await page.getByText("Bảng điểm danh cả học kỳ", { exact: true }).click(); // the wide table scrolls inside its card
  const table = await page.getByRole("region", { name: /Bảng điểm danh/ }).last().boundingBox();
  expect(table!.x + table!.width).toBeLessThanOrEqual(360);
});

test("a student sees their own attendance, asks leave, and the lecturer answers", async ({ browser }) => {
  const absent = await as(browser, "student-two", "/classes");
  await openClass(absent, "Điểm danh");
  await expect(absent.getByText("Vắng không phép").first()).toBeVisible();
  const student = await as(browser, "student", "/classes");
  await openClass(student, "Sinh viên");
  await expect(student.getByText("Tài khoản thử student-two")).toBeVisible();
  await expect(student.locator("main")).not.toContainText("6,6%"); // nothing about how often a classmate was away
  await student.getByRole("link", { name: "Xin nghỉ", exact: true }).click();
  await student.getByRole("button", { name: "Xin nghỉ buổi học" }).click();
  await student.getByRole("checkbox").first().check();
  await student.getByLabel(/^Lý do/).fill("Em đi khám bệnh theo lịch hẹn");
  await student.getByRole("button", { name: "Gửi đơn" }).click();
  await agree(student, "Gửi đơn");
  await expect(student.getByText("Chờ trả lời")).toBeVisible();

  const lecturer = await as(browser, "lecturer", "/");
  await lecturer.getByRole("link", { name: /đơn xin nghỉ/ }).first().click();
  await expect(lecturer.getByText(/^SIM-\d{4} Tài khoản thử student$/)).toBeVisible();
  await lecturer.getByRole("button", { name: /^Duyệt/ }).click();
  await agree(lecturer, "Duyệt đơn");
  await expect(lecturer.getByText("Đã duyệt", { exact: true })).toBeVisible();
  await student.reload();
  await expect(student.getByText("Đã duyệt", { exact: true })).toBeVisible();
});

test("marks go from the lecturer to the head of department and back, then to the office and to the student", async ({ browser }) => {
  test.setTimeout(150_000);
  const head = await as(browser, "head", "/grades/approvals?tab=schemes");
  await head.getByRole("button", { name: /^Đặt cơ cấu/ }).click();
  await head.getByRole("button", { name: "Lưu cơ cấu" }).click();
  await agree(head, "Lưu cơ cấu");
  await expect(head.getByRole("heading", { name: "Mọi học phần đã có cơ cấu điểm" })).toBeVisible();

  const lecturer = await as(browser, "lecturer", "/classes");
  await openClass(lecturer, "Điểm");
  const cells = lecturer.locator("input[data-column]");
  await expect(cells).toHaveCount(100);
  // Two columns copied from a spreadsheet, the last student without the mark of the exam.
  const block = Array.from({ length: 50 }, (_, n) => `${6 + n % 4},5\t${n === 49 ? "" : 7 + n % 3}`).join("\n");
  // Copied and pasted with the keyboard: Firefox gives a page's own paste event an empty clipboard.
  await lecturer.evaluate(text => {
    const area = document.body.appendChild(document.createElement("textarea"));
    area.id = "copied"; area.value = text; area.focus(); area.select();
  }, block);
  await lecturer.keyboard.press("ControlOrMeta+C");
  await lecturer.evaluate(() => document.getElementById("copied")?.remove());
  await cells.first().focus();
  await lecturer.keyboard.press("ControlOrMeta+V");
  await lecturer.getByRole("button", { name: "Lưu điểm", exact: true }).click();
  await agree(lecturer, "Lưu điểm");
  await expect(lecturer.getByRole("heading", { name: "49/50 sinh viên đã đủ điểm" })).toBeVisible();
  await lecturer.getByRole("button", { name: "Gửi duyệt" }).click();
  const last = lecturer.getByRole("row").last();
  await expect(last.locator(".campus-field-error")).toBeVisible(); // said next to the student it is about
  await last.locator("input[data-column]").last().fill("8");
  await lecturer.getByRole("button", { name: "Lưu điểm", exact: true }).click();
  await agree(lecturer, "Lưu điểm");
  await lecturer.getByRole("button", { name: "Gửi duyệt" }).click();
  await agree(lecturer, "Gửi duyệt");
  await expect(lecturer.getByText("Chờ duyệt")).toBeVisible();

  const student = await as(browser, "student", "/classes");
  await openClass(student, "Điểm");
  await expect(student.getByRole("heading", { name: "Chưa có điểm" })).toBeVisible();

  await head.goto("/grades/approvals");
  await head.locator("main").getByRole("link", { name: /PM-01/ }).first().click();
  await head.getByRole("button", { name: "Trả lại để sửa" }).click();
  await head.getByLabel(/^Lý do trả lại/).fill("Kiểm tra lại điểm thi của sinh viên cuối danh sách");
  await head.getByRole("button", { name: "Trả lại bảng điểm" }).click();
  await agree(head, "Trả lại");
  await expect(head.getByText("Bị trả lại")).toBeVisible();

  await lecturer.reload();
  await expect(lecturer.getByText("Kiểm tra lại điểm thi của sinh viên cuối danh sách")).toBeVisible();
  await lecturer.getByRole("row").last().locator("input[data-column]").last().fill("9");
  await lecturer.getByRole("button", { name: "Lưu điểm", exact: true }).click();
  await agree(lecturer, "Lưu điểm");
  await lecturer.getByRole("button", { name: "Gửi duyệt" }).click();
  await agree(lecturer, "Gửi duyệt");
  await expect(lecturer.getByText("Chờ duyệt")).toBeVisible();
  await head.reload();
  await head.getByRole("button", { name: "Duyệt bảng điểm" }).click();
  await agree(head, "Duyệt bảng điểm");
  await expect(head.getByText("Chờ công bố")).toBeVisible();

  const office = await as(browser, "training", "/grades/approvals");
  await office.locator("main").getByRole("link", { name: /PM-01/ }).first().click();
  await office.getByRole("button", { name: "Công bố điểm" }).click();
  await agree(office, "Công bố điểm");
  await expect(office.getByText("Đã công bố", { exact: true })).toBeVisible();

  await student.goto("/grades");
  // 40% of 6,5 and 60% of 7.
  const line = student.getByRole("row", { name: COURSE });
  await expect(line).toContainText("6,8");
  await expect(line).toContainText("Đạt");
  await student.goto("/grades/approvals");
  await expect(student.locator("main")).toContainText(/dành cho|không có quyền/i);
  const admin = await as(browser, "sysadmin", "/classes");
  await expect(admin.locator("main")).toContainText(/dành cho|không có quyền/i); // the servers' administrator has no business with marks
});

test("a new account signs in with its temporary password and can do nothing before changing it", async ({ browser }) => {
  const admin = await as(browser, "sysadmin", "/admin?tab=accounts");
  await admin.getByRole("button", { name: "Tạo tài khoản", exact: true }).click();
  const form = admin.getByRole("form", { name: "Tạo tài khoản" });
  await form.getByLabel("Họ và tên").fill("Sinh viên thử mới");
  await form.getByLabel(/^Tên đăng nhập/).fill("sv.moi");
  await form.getByLabel("Mã sinh viên").fill("SIM-3001");
  await form.getByRole("button", { name: "Tạo tài khoản" }).click();
  await admin.getByRole("dialog").filter({ hasText: "Tạo tài khoản này?" }).getByRole("button", { name: "Tạo tài khoản" }).click();
  const temporary = await admin.getByTestId("temporary-passwords").locator("code").innerText();
  await admin.getByRole("button", { name: "Đã lưu, đóng" }).click();

  const page = await (await browser.newContext()).newPage();
  await signIn(page, "sv.moi", temporary);
  await page.waitForURL("**/account");
  await page.goto("/classes");
  await page.waitForURL("**/account");
  expect((await page.request.get("/v1/classes")).status()).toBe(403);
  await page.locator("input[name=current]").fill(temporary);
  await page.locator("input[name=next]").fill(`Rieng-${PASSWORD}-2`);
  await page.locator("input[name=again]").fill(`Rieng-${PASSWORD}-2`);
  await page.getByRole("button", { name: "Đổi mật khẩu" }).click();
  await page.waitForURL(url => url.pathname === "/");
  await page.goto("/account");
  await expect(page.getByText("SIM-3001")).toBeVisible();
  await expect(page.getByText("Thông tin liên hệ").first()).toBeVisible();
});
