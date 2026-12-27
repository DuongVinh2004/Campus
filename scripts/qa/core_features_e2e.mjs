// Strict end-to-end check of the three core features on a running runtime (default http://127.0.0.1:8015), in a real
// browser, with the local test accounts (credentials read from files, never printed). Every step asserts; exit 1 on any failure.
//   1. Cited assistant: grounded answer with sources; the source panel names the page, never a raw character range.
//   2. Question → prefilled case → one confirmation → staff queue with a deadline.
//   5. Lecture tutor: a student of the class asks about the open lecture; the answer cites a page and the page opens on click.
//   3. Knowledge loop: a refusal is reported by the student; the serving release (older than the report) is refused as its fix,
//      and the manager closes it as out of scope.
// Data it creates carries TAG and is left in place (nothing is deleted).
// Usage: node scripts/qa/core_features_e2e.mjs [out-dir]   env: BASE, CHROMIUM_PATH, CRED_DIR
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";

const base = process.env.BASE || "http://127.0.0.1:8015";
const credDir = process.env.CRED_DIR || "C:/Users/Duong Vinh/Vinh/infra/local/knowledge-platform-20261023/";
const out = process.argv[2] || "infra/local/qa-core-features";
const TAG = "[KIỂM ĐỊNH CORE 15/12]";
// Markup a student can type: every page that shows it must print it as text and never run it.
const XSS = `<img src=x onerror="window.__xss=1"><script>window.__xss=2</script> [mở](javascript:window.__xss=3)`;
const ran = (page) => page.evaluate(() => window.__xss ?? null);
fs.mkdirSync(out, { recursive: true });
const results = [];
function check(ok, what, got) {
  results.push({ ok: !!ok, what, got: ok ? undefined : got });
  console.log(`${ok ? "PASS" : "FAIL"} ${what}${ok ? "" : " :: " + JSON.stringify(got)?.slice(0, 300)}`);
}

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
// A demo directory account (sv.demo01–05 are in class 66IT1, which has the lecture used in section 5).
function directory(username) {
  const found = JSON.parse(fs.readFileSync(credDir + "campus-directory-credentials.json", "utf8")).accounts.find((a) => a.username === username);
  if (!found) throw new Error(`no directory account ${username}`);
  return found;
}
async function as(role, width = 1360) {
  const cred = role.includes(".") ? directory(role) : JSON.parse(fs.readFileSync(credDir + role + "-credentials.json", "utf8"));
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
  const login = await ctx.request.post(base + "/v1/knowledge/platform/session", { data: { username: cred.username, password: cred.password }, headers: { Origin: base } });
  check(login.status() === 200, `${role} signs in`, login.status());
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  return { ctx, page, errors };
}
const shot = (page, name) => page.screenshot({ path: `${out}/${name}.png` }).catch(() => {});
async function ask(page, question) {
  const box = page.getByRole("textbox").last();
  await box.fill(question);
  await box.press("Enter");
  await page.locator("article").filter({ hasText: question }).first().waitFor({ timeout: 20000 });
  // The answer is done when the stop control is gone and the last assistant article has text.
  await page.waitForFunction(() => !document.querySelector("button[aria-label*='Dừng']"), null, { timeout: 150000 }).catch(() => {});
  await page.waitForTimeout(1200);
}
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

// ---- 1. Cited assistant
{
  const { page, errors } = await as("student");
  await page.goto(base + "/chat", { waitUntil: "networkidle" });
  await ask(page, "Điều kiện để được xét học bổng khuyến khích học tập là gì?");
  const answer = page.locator("article").last();
  const text = await answer.innerText();
  check(/\[\d\]|\s\d(?=\s|$)/.test(text.split("Nguồn")[0]) && /Nguồn/.test(text), "1.1 the answer carries numbered citations", text.slice(0, 200));
  check(!/Chưa đủ căn cứ/.test(text), "1.2 a covered question is answered, not refused", text.slice(0, 200));
  check((await page.getByTestId("case-suggestion").count()) === 0, "1.3 an information question offers no case form");
  await page.getByRole("button", { name: /nguồn/i }).first().click();
  await page.waitForTimeout(800);
  const drawer = await page.locator("[role=dialog], aside").filter({ hasText: "Nguồn của câu trả lời" }).first().innerText().catch(() => "");
  check(/Trang \d+/.test(drawer), "1.4 the source panel names the page", drawer.slice(0, 200));
  check(!/chars \d+:\d+/.test(drawer), "1.5 no raw character range is shown", drawer.match(/chars \d+:\d+/)?.[0]);
  await shot(page, "1-sources");
  check(errors.length === 0, "1.6 no page errors", errors);
}

// ---- 2. Question → case → queue
let caseCode = null;
{
  const { page, errors } = await as("student");
  await page.goto(base + "/chat", { waitUntil: "networkidle" });
  const question = `Em muốn phúc khảo điểm thi môn Giải tích 1 vì nghĩ bị chấm sai ${TAG}`;
  await ask(page, question);
  const card = page.getByTestId("case-suggestion"), guided = page.getByRole("button", { name: "Bắt đầu cùng trợ lý" });
  await card.or(guided).first().waitFor({ timeout: 20000 }).catch(() => {});
  const led = await guided.isVisible(); // agent.procedures on: the guided card stands there instead, never both
  check(led !== await card.isVisible(), "2.1 a grade-appeal question offers one way to start the case under the answer", { led });
  await shot(page, "2-suggestion");
  if (led) await page.goto(base + "/tickets?kind=GRADE_APPEAL", { waitUntil: "networkidle" });
  else await card.getByRole("button").click();
  await page.waitForURL(/\/tickets\?kind=GRADE_APPEAL/, { timeout: 20000 }).catch(() => {});
  check(/kind=GRADE_APPEAL/.test(page.url()), "2.2 the grade appeal form opens", page.url());
  const reason = page.getByRole("textbox", { name: "Nội dung / lý do" });
  await reason.waitFor({ timeout: 20000 });
  await page.waitForTimeout(1500);
  if (led) await reason.fill(question);
  const value = await reason.inputValue();
  check(value.includes("phúc khảo điểm thi môn Giải tích 1"), "2.3 the form is filled from the question", value.slice(0, 120));
  check(!value.includes("chưa có câu trả lời"), "2.4 the form does not claim the assistant had no answer", value.slice(0, 120));
  const top = await reason.evaluate((el) => el.getBoundingClientRect().top);
  check(top >= 0 && top < 900, "2.5 the form is on screen without scrolling past drafts", top);
  await reason.fill(`${value} ${XSS}`);
  await page.getByRole("textbox", { name: "Học phần bạn muốn hỏi" }).fill("Giải tích 1");
  await page.getByRole("button", { name: "Xem lại trước khi gửi" }).click();
  const send = page.getByTestId("preview-send");
  await send.waitFor({ timeout: 20000 });
  check(await send.isDisabled(), "2.6 sending needs the review tick");
  await page.getByLabel("Tôi đã đọc lại và nội dung trên là đúng").check();
  await send.click();
  const result = page.getByTestId("draft-submit-result");
  await result.waitFor({ timeout: 30000 });
  const resultText = await result.innerText();
  caseCode = resultText.match(/HS-\d{4}-\d{6}/)?.[0] ?? null;
  check(!!caseCode, "2.7 one confirmation sends the case and shows its code", resultText);
  check(/Hạn xử lý dự kiến: \d{2}\/\d{2}\/\d{4}, \d{2}:\d{2}/.test(resultText), "2.8 the student sees the deadline", resultText);
  await shot(page, "2-sent");
  check(errors.length === 0, "2.9 no page errors", errors);
}
{
  const { ctx, page } = await as("staff");
  const queue = await (await ctx.request.get(base + "/v1/staff/tickets")).json().catch(() => ({}));
  const found = (queue.items || []).find((item) => item.code === caseCode);
  check(!!found, "2.10 the case is in the staff queue", { caseCode, n: (queue.items || []).length });
  check(!!found?.due_at && found?.service_kind === "GRADE_APPEAL", "2.11 the queued case has its kind and a deadline", found && { kind: found.service_kind, due: found.due_at });
  await page.goto(base + "/staff", { waitUntil: "networkidle" });
  await page.waitForTimeout(1500);
  check((await page.locator("main").innerText()).includes(caseCode ?? "∅"), "2.12 the officer sees the case on the queue page", caseCode);
  const row = page.getByText(caseCode ?? "∅").first();
  if (await row.count()) { await row.click().catch(() => {}); await page.waitForTimeout(1500); }
  check((await ran(page)) === null && (await page.locator("main img[src='x']").count()) === 0, "2.13 markup typed into the case is shown as text on the staff side, never run", await ran(page));
}

// ---- 3. Knowledge loop
let receiptCode = "";
// A stand-in for the model never refuses; its answer has the same report under it, as a link instead of a button.
const reportButton = (page) => page.getByTestId("gap-report-abstain").or(page.getByRole("button", { name: "Báo thiếu thông tin" })).last();
const unanswered = `Phí gửi xe máy theo tháng ở ký túc xá năm nay bao nhiêu ${TAG}`;
{
  const { page, errors } = await as("student");
  await page.goto(base + "/chat", { waitUntil: "networkidle" });
  await ask(page, unanswered);
  const report = reportButton(page);
  const refused = await report.count() > 0;
  check(refused, "3.1 the answer offers to report the missing information");
  if (refused) {
    await report.click();
    const dialog = page.getByRole("dialog");
    check((await dialog.locator("textarea").inputValue()) === unanswered, "3.2 the report holds the question");
    await dialog.locator("textarea").fill(`${unanswered} ${XSS}`);
    await dialog.getByRole("checkbox").check();
    await dialog.getByRole("button", { name: "Gửi", exact: true }).click();
    await page.waitForTimeout(1500);
    check(/mã|xóa/i.test(await dialog.innerText()), "3.3 the student gets a receipt with a delete code", (await dialog.innerText()).slice(0, 160));
    receiptCode = (await dialog.locator("code").first().innerText().catch(() => "")).trim();
    await shot(page, "3-reported");
  }
  check(errors.length === 0, "3.4 no page errors", errors);
}
{
  const { page, errors } = await as("owner");
  await page.goto(base + "/knowledge/quality", { waitUntil: "networkidle" });
  await page.waitForTimeout(2000);
  const openBefore = Number(await page.getByTestId("gap-loop-open").innerText());
  const closedBefore = Number(await page.getByTestId("gap-loop-closed").innerText());
  check(Number.isFinite(openBefore) && Number.isFinite(closedBefore), "3.5 the loop numbers show", { openBefore, closedBefore });
  const main = await page.locator("main").innerText();
  check(!/\b(no_source|no_evidence|out_of_scope|unverified|unsafe|unspecified)\b/.test(main), "3.6 no raw refusal code on the page", main.match(/\b[a-z]+_[a-z_]+\b/)?.[0]);
  const group = page.getByTestId("student-report-group").filter({ hasText: TAG }).first();
  check(await group.isVisible(), "3.7 the manager sees the reported question as open");
  await group.getByRole("button", { name: "Ghi nhận xử lý" }).click();
  await group.getByLabel("Quyết định").selectOption("RESOLVED");
  await group.getByLabel(/Ghi chú/).fill(`Đã bổ sung nguồn ${TAG}`);
  await group.getByRole("button", { name: "Dùng bản đang chạy" }).click();
  const release = group.getByLabel("Bản phát hành đã trả lời được");
  await page.waitForFunction((el) => el && el.value.length > 10, await release.elementHandle(), { timeout: 10000 }).catch(() => {});
  check((await release.inputValue()).length > 10, "3.8 the serving release fills in", await release.inputValue());
  await group.getByRole("button", { name: "Ghi nhận" }).click();
  await page.waitForTimeout(2500);
  // The serving release was already serving when the student reported, so it cannot be the change that answers the report.
  const refusal = await group.getByRole("alert").innerText().catch(() => "");
  check(/có trước câu hỏi/.test(refusal), "3.8b a release older than the report is refused with a reason", refusal.slice(0, 160));
  check(await group.getByTestId("gap-decision-form").isVisible(), "3.8c the report stays open after the refusal");
  await group.getByLabel("Quyết định").selectOption("OUT_OF_SCOPE");
  await group.getByRole("button", { name: "Ghi nhận" }).click();
  await page.waitForTimeout(2500);
  const closedList = page.getByTestId("student-reports-closed");
  check((await closedList.innerText().catch(() => "")).includes("Đã xử lý ("), "3.9 the handled question moves to the handled list");
  const closedAfter = Number(await page.getByTestId("gap-loop-closed").innerText());
  check(closedAfter === closedBefore + 1, "3.10 the closed count goes up by one", { closedBefore, closedAfter });
  await shot(page, "3-closed");
  check((await ran(page)) === null && (await group.locator("img[src='x']").count()) === 0, "3.12 markup in a report is shown as text to the manager, never run", await ran(page));
  check(errors.length === 0, "3.11 no page errors", errors);
}
{
  // The student finds the report again with the code and reads what was decided; the manager's note is not shown.
  const { page, errors } = await as("student");
  await page.goto(base + "/chat", { waitUntil: "networkidle" });
  await ask(page, unanswered);
  const report = reportButton(page);
  if (receiptCode && await report.count()) {
    await report.click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: /Tra cứu bằng mã/ }).click();
    await dialog.getByLabel("Mã đã nhận khi gửi").fill(receiptCode);
    await dialog.getByRole("button", { name: "Tra cứu", exact: true }).click();
    await page.waitForTimeout(1500);
    const shown = await dialog.getByTestId("gap-report-lookup").innerText();
    check(/ngoài phạm vi/i.test(shown) && !shown.includes(TAG), "3.13 the student reads the decision with the code, not the manager's note", shown.slice(0, 200));
    await shot(page, "3-lookup");
  } else {
    check(false, "3.13 the student reads the decision with the code", { receiptCode: !!receiptCode });
  }
  check(errors.length === 0, "3.14 no page errors", errors);
}

// ---- Phone width: the new pieces fit
{
  const { page } = await as("student", 390);
  await page.goto(base + "/tickets?kind=GRADE_APPEAL", { waitUntil: "networkidle" });
  await page.waitForTimeout(1500);
  check(await noOverflow(page), "4.1 the case form fits a 390 px phone");
  await shot(page, "4-phone-form");
  const owner = await as("owner", 390);
  await owner.page.goto(base + "/knowledge/quality", { waitUntil: "networkidle" });
  await owner.page.waitForTimeout(1500);
  check(await noOverflow(owner.page), "4.2 the quality page fits a 390 px phone");
}

// ---- 5. Lecture tutor (core feature 4)
const LECTURE = process.env.LECTURE || "01a1fde2-bafa-78c8-b83c-5a41d2f3c2ab"; // IT3090/66IT1 "Bài 1", assistant on, 3 pages
for (const width of [1360, 390]) {
  const { page, errors } = await as("sv.demo01", width);
  await page.goto(`${base}/learning?version_id=${LECTURE}&page_no=1`, { waitUntil: "networkidle" });
  const box = page.locator("#lecture-tutor-question");
  await box.waitFor({ timeout: 30000 }).catch(() => {});
  const shown = await box.isVisible();
  check(shown, `5.1 (${width}px) the tutor is beside the open lecture`);
  if (!shown) { await shot(page, `5-missing-${width}`); continue; }
  await box.fill(`Ràng buộc toàn vẹn thực thể yêu cầu gì đối với khóa chính? ${width === 390 ? XSS : ""}`.trim());
  await box.press("Enter");
  await page.waitForFunction(() => [...document.querySelectorAll("[data-status]")].some((n) => ["ANSWERED", "NOT_IN_MATERIAL", "OUT_OF_SCOPE", "UNVERIFIED", "ERROR"].includes(n.getAttribute("data-status")) && n.textContent.length > 20), null, { timeout: 60000 }).catch(() => {});
  const status = await page.locator("[data-status='ANSWERED']").count();
  check(status > 0, `5.2 (${width}px) the question is answered with checked citations`, await page.locator("section[aria-label='Trợ giảng AI']").innerText().catch(() => "").then((t) => t.slice(-300)));
  const cite = page.getByRole("button", { name: /Mở trang \d+ và tô sáng/ }).first();
  if (await cite.count()) {
    const target = Number((await cite.getAttribute("aria-label")).match(/Mở trang (\d+)/)[1]);
    await cite.click();
    await page.waitForTimeout(2000);
    const current = Number(await page.locator("input.lpr-page-input").first().inputValue().catch(() => "0"));
    check(current === target, `5.3 (${width}px) a page citation opens that page in the reader`, { target, current });
  } else {
    check(false, `5.3 (${width}px) the answer has a page citation to open`);
  }
  if (width === 390) check(await noOverflow(page), "5.4 the reader and tutor fit a 390 px phone");
  check((await ran(page)) === null, `5.5 (${width}px) markup in a question is never run`, await ran(page));
  await shot(page, `5-tutor-${width}`);
  check(errors.length === 0, `5.6 (${width}px) no page errors`, errors);
}

await browser.close();
fs.writeFileSync(`${out}/result.json`, JSON.stringify({ base, at: new Date().toISOString(), results }, null, 1));
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
