import { expect, test, type Browser, type Page } from "@playwright/test";

// The throwaway accounts of scripts/ci/deployed_app.py; they exist only in the folder of one run.
const PASSWORD = "only-for-this-throwaway-folder";

async function signIn(page: Page, username: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Tài khoản").fill(username);
  await page.locator("input[name=password]").fill(password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
}

async function as(browser: Browser, username: string, path: string) {
  const page = await (await browser.newContext()).newPage();
  await signIn(page, username);
  await page.waitForURL(url => !url.pathname.startsWith("/login"));
  await page.goto(path);
  await expect(page.locator("h1").first()).toBeVisible();
  return page;
}

test.afterEach(async ({ browser }) => {
  for (const context of browser.contexts()) await context.close();
});

test("a wrong password is refused, and the way to help and privacy is open without an account", async ({ page }) => {
  await signIn(page, "student", "not-this-one");
  await expect(page.getByRole("alert").filter({ hasText: "không đúng" })).toBeVisible();
  await page.getByRole("link", { name: "Trợ giúp" }).click();
  await expect(page.getByRole("heading", { name: "Trợ giúp", level: 1 })).toBeVisible();
  await expect(page.getByText("Quên mật khẩu")).toBeVisible();
  await page.goto("/privacy");
  await expect(page.getByRole("heading", { name: "Câu hỏi của bạn đi đâu" })).toBeVisible();
});

test("a student asks for a certificate and the office answers", async ({ browser }) => {
  const student = await as(browser, "student", "/services");
  await student.locator("main").getByRole("button", { name: /Giấy xác nhận sinh viên/ }).first().click();
  await student.getByLabel("Mục đích sử dụng").fill("Vay vốn ngân hàng");
  await student.getByLabel("Đơn vị nhận").fill("Ngân hàng");
  await student.getByLabel("Nội dung / lý do").fill("Em cần giấy xác nhận để vay vốn.");
  await student.getByRole("button", { name: "Xem lại trước khi gửi" }).click();
  await student.getByLabel("Tôi đã đọc lại và nội dung trên là đúng").check();
  await student.getByTestId("preview-save").click();
  await expect(student.getByTestId("preview-save")).toBeHidden();
  await student.goto("/tickets");
  await student.locator("[data-testid^=draft-submit-]").first().click();
  await student.getByRole("button", { name: "Xác nhận gửi" }).click();
  await expect(student.getByTestId("draft-submit-result")).toContainText(/HS-\d{4}-\d{6}/);
  const code = (await student.getByTestId("draft-submit-result").innerText()).match(/HS-\d{4}-\d{6}/)![0];

  const officer = await as(browser, "officer", "/staff");
  await expect(officer.getByText(code).first()).toBeVisible();
  const outsider = await as(browser, "student-two", "/tickets");
  await expect(outsider.getByText(code)).toHaveCount(0);
});

test("a student books a room, sees it and cancels it", async ({ browser }) => {
  const page = await as(browser, "student", "/rooms");
  await page.locator("[data-testid^=room-book-]").first().click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("textarea").fill("Họp nhóm đồ án");
  await dialog.locator("input[type=number]").fill("2");
  await dialog.getByTestId("booking-preview-button").click();
  await dialog.getByTestId("booking-confirm-button").click();
  await expect(dialog.getByRole("heading", { name: /Đã đặt|Đã gửi/ })).toBeVisible();
  await page.goto("/rooms");
  await page.getByRole("button", { name: /^Lượt đặt của tôi/ }).click();
  const mine = page.getByTestId("my-bookings").locator("li").filter({ hasText: "Họp nhóm đồ án" }).first();
  await mine.getByRole("button", { name: /Hủy/ }).click();
  await page.locator("[role=dialog],[role=alertdialog]").getByRole("button", { name: /Hủy/ }).click();
  await page.getByTestId("my-bookings").locator("details > summary").click();
  await expect(page.getByTestId("my-bookings").getByText("Đã hủy").first()).toBeVisible();
});

test("when no answer can be written the assistant says so, and the question is not lost", async ({ browser }) => {
  const page = await as(browser, "student", "/chat");
  const box = page.getByRole("textbox", { name: "Đặt câu hỏi", exact: true });
  await box.fill("Cảnh báo học tập bao nhiêu lần thì buộc thôi học?");
  await box.press("Enter");
  await expect(page.getByText("Cảnh báo học tập bao nhiêu lần thì buộc thôi học?").first()).toBeVisible();
  await expect(page.getByRole("log")).toContainText("Trợ lý đang phản hồi chậm hoặc tạm ngừng", { timeout: 30_000 });
  await expect(page.getByRole("log").getByRole("button", { name: "Thử lại" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link", { name: "Cảnh báo học tập bao nhiêu lần thì buộc thôi học?" })).toBeVisible();
});

test("each account sees its own menu, and a page of another role is closed", async ({ browser }) => {
  const student = await as(browser, "student", "/");
  await expect(student.getByRole("link", { name: "Hàng đợi hồ sơ" })).toHaveCount(0);
  await student.goto("/admin");
  await expect(student.locator("main")).not.toContainText("Khóa tài khoản");
  await expect(student.locator("main")).toContainText(/không có quyền|chỉ dành cho|Không mở được|dành cho quản trị/i);
  const training = await as(browser, "training", "/training");
  await expect(training.getByRole("link", { name: "Phòng Đào tạo" }).first()).toBeVisible();
});

test("signing out closes the pages of the account", async ({ browser }) => {
  const page = await as(browser, "student", "/tickets");
  await page.getByRole("button", { name: /Mở mục tài khoản|Tài khoản:/ }).first().click();
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await page.waitForURL("**/login");
  await page.goto("/tickets");
  await expect(page.getByRole("link", { name: "Đăng nhập" }).first()).toBeVisible();
  expect((await page.request.get("/v1/tickets")).status()).toBe(401);
});
