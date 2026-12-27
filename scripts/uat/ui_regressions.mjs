// The faults the independent reviewer of 26/12/2026 found in the browser, done again as a person does them on the running copy (8015).
// Reads mostly; writes nothing but one question to the assistant (fake gateway). Usage: node scripts/uat/ui_regressions.mjs <outdir>
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
import { pick } from "./pick.mjs";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/regressions"; fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const results = [];
const signIn = async (ctx, user) => { const r = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } }); if (r.status() !== 200) throw new Error(`sign in ${user}: ${r.status()}`); };
const person = async (user, options = {}) => { const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh", ...options }); await signIn(ctx, user); return ctx; };
const open = async (ctx, where) => { const page = await ctx.newPage(); await page.goto(base + where, { waitUntil: "domcontentloaded" }); await page.locator("h1").first().waitFor({ timeout: 20000 }); await page.waitForLoadState("networkidle").catch(() => {}); return page; };
const check = (name, ok, detail = "") => results.push({ name, ok: !!ok, detail });
const only = pick(process.argv[3]); // node … <outdir> "CG-38|CG-39"
// Eight people at a time: all of them at once is a load test of this computer, and a slow page then reads as a fault.
let free = Number(process.env.UAT_TOGETHER || 8); const line = [];
const part = async (name, run) => { if (only && !only.test(name)) return; if (free > 0) free--; else await new Promise(go => line.push(go));
  await run().catch(error => check(name, false, String(error).split("\n").slice(0, 4).join(" "))); if (line.length) line.shift()(); else free++; };

await Promise.all([
  part("CG-14", async () => { // on a screen 450 px high every stop of the Tab key is seen above the bottom bar
    const ctx = await person("sv.demo01", { viewport: { width: 640, height: 450 } });
    for (const where of ["/classes", "/schedule", "/exams"]) { const page = await open(ctx, where); let hidden = 0, stops = 0;
      for (let i = 0; i < 40; i++) { await page.keyboard.press("Tab"); await page.waitForTimeout(40);
        const s = await page.evaluate(() => { const el = document.activeElement, bar = document.querySelector(".campus-tabbar")?.getBoundingClientRect(); if (!el || el === document.body || !bar?.height || el.closest(".campus-tabbar")) return null; const b = el.getBoundingClientRect(); return b.top >= bar.top - 2 && b.height > 0; });
        if (s !== null) { stops++; if (s) hidden++; } }
      check(`CG-14 ${where}`, stops > 3 && !hidden, `${hidden}/${stops} hidden`); await page.close(); } await ctx.close(); }),
  part("CG-21", async () => { // the browser now belongs to someone else: the form of the first person writes nothing
    const ctx = await person("sv.demo02"), page = await open(ctx, "/privacy"); await signIn(ctx, "sv.demo03");
    const answer = await page.evaluate(async () => { const r = await fetch("/v1/students/me/schedule/events", { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: "không được ghi", starts_at: "2027-01-05T08:00:00+07:00", ends_at: "2027-01-05T09:00:00+07:00" }) }); return [r.status, (await r.json()).code]; });
    check("CG-21 the server refuses", answer[0] === 409 && answer[1] === "ACCOUNT_CHANGED", answer.join(" "));
    const two = await ctx.newPage(); await two.goto(base + "/login"); await two.locator("button.campus-login-submit:not([disabled])").waitFor();
    await two.fill("input[name=username]", "sv.demo04"); await two.fill("input[name=password]", found.get("sv.demo04")); await two.click("button.campus-login-submit");
    await page.getByText("Tài khoản đăng nhập đã thay đổi").waitFor({ timeout: 8000 }); check("CG-21 the old page hides itself", true);
    await two.waitForURL(u => !String(u).includes("/login")); await two.waitForLoadState("networkidle").catch(() => {}); const third = await open(ctx, "/schedule");
    await two.getByRole("button", { name: /Tài khoản|sv\.demo|Sinh viên/ }).last().click().catch(() => {}); const leave = two.getByRole("button", { name: "Đăng xuất" }).or(two.getByRole("menuitem", { name: "Đăng xuất" })).first();
    await leave.click({ timeout: 5000 }); await third.getByText("Phiên đăng nhập đã hết hạn").waitFor({ timeout: 8000 }); check("CG-21 a sign-out hides the other tabs", await third.getByRole("link", { name: "Đăng nhập trong tab mới" }).isVisible()); await ctx.close(); }),
  part("CG-22", async () => { // reload while the assistant is still writing
    const ctx = await person("sv.demo05"), page = await open(ctx, "/chat"); await page.locator("#chat-input").fill("Thi cuối kỳ được mang tài liệu gì?"); await page.keyboard.press("Enter");
    await page.waitForURL(/conversation_id=/, { timeout: 15000 }); await page.waitForTimeout(400); await page.reload(); await page.locator(".chat-turn").first().waitFor({ timeout: 15000 }); await page.waitForTimeout(800);
    const told = await page.getByText("Câu này chưa có câu trả lời").count(), answered = await page.locator('.chat-turn[data-from="assistant"]').count();
    check("CG-22 an unanswered question says so", answered >= 1, told ? "told, with a way to ask again" : "answer was already saved"); if (told) { await page.getByRole("button", { name: /^Hỏi lại/ }).click(); await page.waitForTimeout(500); check("CG-22 asks again", await page.locator('.chat-turn[data-from="user"], .campus-user-message').count() >= 2); } await ctx.close(); }),
  part("CG-23", async () => { // the name of a holiday does not cover what is planned that day
    const ctx = await person("sv.demo37"), page = await open(ctx, "/schedule");
    for (let i = 0; i < 3 && !(await page.locator(".week-holiday").count()); i++) { await page.getByRole("button", { name: "Tuần trước" }).first().click(); await page.waitForTimeout(300); await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(300); }
    const seen = await page.evaluate(() => { const h = document.querySelector(".week-holiday"); if (!h) return null; const a = h.getBoundingClientRect(); return [...h.closest(".week-day").querySelectorAll(".week-event")].map(e => { const b = e.getBoundingClientRect(); return b.top >= a.bottom - 1; }).concat(a.bottom <= h.closest("h2").getBoundingClientRect().bottom + 1); });
    await page.screenshot({ path: path.join(out, "holiday.png") }); check("CG-23 holiday above the hours", seen && seen.every(Boolean), JSON.stringify(seen)); await ctx.close(); }),
  part("CG-24", async () => { // what was typed is asked about before it is lost, or is still there
    const ctx = await person("sv.demo06"), page = await open(ctx, "/privacy"); const box = page.locator("textarea").first();
    if (!(await box.isVisible().catch(() => false))) await page.getByRole("button", { name: /Gửi yêu cầu|Tạo yêu cầu|yêu cầu/i }).first().click().catch(() => {});
    await box.fill("Em muốn xin bản sao dữ liệu"); await page.locator('nav a[href="/schedule"]').first().click(); const dialog = page.getByRole("dialog");
    await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); check("CG-24 asks, and staying keeps the words", (await box.inputValue()) === "Em muốn xin bản sao dữ liệu" && page.url().includes("/privacy"));
    await page.locator('nav a[href="/schedule"]').first().click(); await dialog.getByRole("button", { name: "Rời trang" }).click(); await page.waitForURL(/schedule/, { timeout: 8000 }); check("CG-24 leaves on yes", true); await ctx.close(); }),
  part("CG-39", async () => { // a page chosen in the search asks; a step back asks once, and the next page still guards what is typed there
    const ctx = await person("sv.demo33"), page = await open(ctx, "/schedule"), box = page.locator("textarea").first(), dialog = page.getByRole("dialog");
    const write = async words => { await page.locator(".campus-account").first().click(); await page.locator('a[href="/privacy"]').last().click(); await page.waitForURL(/privacy/); await page.waitForTimeout(1200);
      if (!(await box.isVisible().catch(() => false))) await page.getByRole("button", { name: /yêu cầu/i }).first().click().catch(() => {}); await box.fill(words); };
    await write("Đang viết dở"); await page.keyboard.press("Control+k"); await page.keyboard.type("Lịch học"); await page.getByRole("option", { name: /Lịch học/ }).first().click();
    await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); await dialog.waitFor({ state: "hidden" }); check("CG-40 a page chosen in the search asks too", (await box.inputValue()) === "Đang viết dở");
    await page.goBack(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Rời trang" }).click(); await page.waitForURL(/schedule/, { timeout: 6000 }); await page.waitForTimeout(1200); check("CG-39 a step back asks once", !(await dialog.isVisible()), page.url());
    await write("Viết lại từ đầu"); await page.locator('nav a[href="/schedule"]').first().click(); await dialog.waitFor({ timeout: 4000 }); check("CG-36 still asks after a step back", true); await ctx.close(); }),
  part("CG-41", async () => { // a question being typed to the lecture assistant
    const ctx = await person("sv.demo01"), page = await open(ctx, "/learning"); await page.getByRole("button", { name: "Đọc bài giảng" }).first().click();
    const box = page.locator("#lecture-tutor-question"); await box.waitFor({ timeout: 15000 }); await box.fill("Vì sao trang này quan trọng"); await page.locator('nav a[href="/schedule"]').first().click();
    await page.getByRole("dialog").waitFor({ timeout: 4000 }); check("CG-41 a question to the lecture assistant is asked about", true); await ctx.close(); }),
  part("D-31", async () => { // a notice opens another document: the question half written beside the open one is asked about
    const ctx = await person("gv.demo01"), page = await open(ctx, "/learning"), dialog = page.getByRole("dialog"); await page.getByRole("button", { name: "Đọc bài giảng" }).first().click();
    const box = page.locator("#lecture-tutor-question"), words = "Vì sao trang này quan trọng"; await box.waitFor({ timeout: 15000 }); const where = new URL(page.url()).searchParams.get("version_id");
    await page.locator("main details").evaluateAll(list => list.forEach(d => { d.open = true; })); await box.fill(words);
    const notices = page.getByRole("button", { name: /^Mở (trang câu hỏi|bài giảng|lời giải chung)$/ }); let asked = false; // the first notice about another document
    for (let i = 0; i < Math.min(await notices.count(), 8) && !asked; i++) { await notices.nth(i).click(); await page.waitForTimeout(400); await dialog.or(page.getByRole("button", { name: /^Mở (trang câu hỏi|bài giảng|lời giải chung)$/, disabled: false })).first().waitFor({ timeout: 20000 }); /* marked as read first */ await page.waitForTimeout(1500); asked = await dialog.count() > 0; if (!asked && !(await box.inputValue().catch(() => ""))) break; }
    check("D-31 a notice asks", asked); if (asked) await dialog.getByRole("button", { name: "Ở lại" }).click(); await page.waitForTimeout(400);
    check("D-31 staying keeps the words", (await box.inputValue()) === words && new URL(page.url()).searchParams.get("version_id") === where); await ctx.close(); }),
  part("CG-108", async () => { // the name of a bookmark being typed: asked about, and still there after another part of the side panel
    const ctx = await person("sv.demo01"), page = await open(ctx, "/learning"), dialog = page.getByRole("dialog"); await page.getByRole("button", { name: "Đọc bài giảng" }).first().click();
    await page.getByRole("button", { name: "Điều hướng tài liệu" }).first().click(); await page.getByRole("button", { name: "Đánh dấu", exact: true }).last().click(); const box = page.getByLabel("Nhãn đánh dấu"); await box.fill("Công thức cần nhớ");
    await page.getByRole("button", { name: "Mục lục", exact: true }).first().click().catch(() => {}); await page.locator('nav a[href="/schedule"]').first().click(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click();
    check("CG-108 a bookmark being named is asked about", (await box.inputValue()) === "Công thức cần nhớ"); await ctx.close(); }),
  part("CG-109", async () => { // a day without bookings: no room is called free, none is called taken
    const ctx = await person("sv.demo05"), page = await open(ctx, "/rooms"), box = page.locator("#date-input"); await box.fill("2027-01-01"); await page.getByTestId("rooms-day-closed").waitFor({ timeout: 10000 }); const text = await page.locator(".rooms-results").innerText();
    check("CG-109 a closed day", text.includes("Không nhận đặt") && !text.includes("Đang trống") && !text.includes("Đang bận hoặc bảo trì") && text.includes("Các phòng")); await ctx.close(); }),
  part("CG-110", async () => { // a day that cannot be read, or is still on its way, is not a day of free rooms
    const ctx = await person("sv.demo05"); let how = "fail"; await ctx.route("**/v1/rooms/availability*", async route => { if (how === "fail") return route.fulfill({ status: 500, contentType: "application/json", body: "{}" }); if (how === "slow") await new Promise(go => setTimeout(go, 2500)); return route.continue(); });
    const page = await open(ctx, "/rooms"), books = page.locator("[data-testid^=room-book-]"), alert = page.getByTestId("rooms-day-unread"); await alert.waitFor({ timeout: 15000 });
    check("CG-110 a day not read", await books.count() === 0 && !(await page.locator(".rooms-results").innerText()).includes("Đang trống")); how = "ok"; await alert.getByRole("button", { name: "Thử lại" }).click(); await books.first().waitFor({ timeout: 15000 });
    how = "slow"; await page.locator("#date-input").fill("2027-01-01"); await page.waitForTimeout(600); const early = await books.evaluateAll(list => list.filter(b => !b.disabled).length); await page.getByTestId("rooms-day-closed").waitFor({ timeout: 15000 });
    check("CG-110 a day on its way", early === 0 && await books.count() === 0, `${early} nút`); await ctx.close(); }),
  part("CG-111", async () => { // a kind of thing this page has not heard of yet is passed over
    const ctx = await person("gv.demo05"); await ctx.route("**/v1/classes/to-do", async route => { const answer = await route.fetch(), body = await answer.json(), key = Array.isArray(body) ? null : Object.keys(body).find(k => Array.isArray(body[k])), odd = { kind: "SOMETHING_NEW", count: 2 };
      return route.fulfill({ response: answer, json: key ? { ...body, [key]: [odd, ...body[key]] } : [odd, ...body] }); });
    const page = await open(ctx, "/"); await page.waitForLoadState("networkidle"); check("CG-111 a new kind of thing", !(await page.locator("body").innerText()).includes("Trang này gặp lỗi") && await page.locator("main h1").count() > 0); await ctx.close(); }),
  part("CG-112", async () => { // the name of a bookmark stands still while it is being saved: nothing is taken that would be wiped with it
    const ctx = await person("sv.demo01"); await ctx.route("**/v1/learning/me/bookmarks", async route => { if (route.request().method() !== "POST") return route.continue(); await new Promise(go => setTimeout(go, 1500)); return route.fulfill({ status: 200, contentType: "application/json", body: "{}" }); });
    const page = await open(ctx, "/learning"); await page.getByRole("button", { name: "Đọc bài giảng" }).first().click(); await page.getByRole("button", { name: "Điều hướng tài liệu" }).first().click(); await page.getByRole("button", { name: "Đánh dấu", exact: true }).last().click();
    const box = page.getByLabel("Nhãn đánh dấu"), save = page.getByRole("button", { name: "Lưu đánh dấu" }); await box.fill("Định nghĩa"); await save.click(); await box.pressSequentially(" thêm"); const during = await box.inputValue(); await page.waitForFunction(() => !document.querySelector(".learning-reader-bookmark-form input").value, null, { timeout: 8000 });
    await page.waitForTimeout(400); await box.pressSequentially("Trang sau"); check("CG-112 nothing typed while saving is lost", during === "Định nghĩa" && await box.inputValue() === "Trang sau", during); await ctx.close(); }),
  part("D-32", async () => { // the first words typed while the page is still busy (a slow computer) stay in the box
    const ctx = await person("sv.demo01"), page = await open(ctx, "/learning"), box = page.locator("#lecture-tutor-question"), words = "Vì sao trang này quan trọng";
    await (await ctx.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: 12 }); await page.getByRole("button", { name: "Đọc bài giảng" }).first().click();
    await box.waitFor({ timeout: 60000 }); await box.fill(words); await page.waitForTimeout(3000); check("D-32 the first words stay", (await box.inputValue()) === words); await ctx.close(); }),
  part("CG-38", async () => { // a draft that was saved is not unsaved
    const ctx = await person("nv.demo04"), page = await open(ctx, "/announcements/manage"); if (!(await page.locator("#ann-body-input").count())) await page.getByRole("button", { name: /Soạn|Tạo/ }).first().click().catch(() => {});
    await page.locator("#ann-body-input").fill("Thông báo thử, không gửi.\nDòng thứ hai."); await page.locator("#ann-title-input").fill("Bản nháp thử, sẽ xóa"); await page.locator("#ann-classes").fill("66IT1"); await page.getByRole("button", { name: "1 tuần nữa" }).click(); await page.getByRole("button", { name: /Lưu (bản )?nháp/ }).first().click(); await page.getByText(/Đã lưu bản nháp/).first().waitFor({ timeout: 8000 });
    await page.locator('nav a[href="/schedule"], nav a[href="/rooms"], nav a[href="/chat"]').first().click(); await page.waitForURL(url => !url.pathname.includes("manage"), { timeout: 15000, waitUntil: "commit" }).catch(() => {}); check("CG-38 a saved draft is not asked about", !(await page.getByRole("dialog").isVisible()) && !page.url().includes("manage"), page.url()); await ctx.close(); }),
  part("CG-45", async () => { // words on a tab that is not on show are still unsaved
    const ctx = await person("gv.demo21"), page = await open(ctx, "/announcements/manage"); await page.locator("main textarea").first().fill("Soạn dở rồi xem thẻ khác"); await page.getByRole("tab", { name: /Đã soạn/ }).click();
    await page.locator('nav a[href="/schedule"]').first().click(); await page.getByRole("dialog").waitFor({ timeout: 4000 }); check("CG-45 a tab that is not on show keeps its words", true); await ctx.close(); }),
  part("CG-56", async () => { // a double click opens the question and leaves it open; a double tap on its answer opens nothing behind it
    const ctx = await person("nv.demo04", { viewport: { width: 375, height: 812 } }), page = await open(ctx, "/staff"), box = page.locator("#staff-reply-input"), dialog = page.getByRole("dialog"), words = "Phòng đã nhận câu hỏi của bạn, đang tra lại.";
    const twice = async (button, gap) => { await button.scrollIntoViewIfNeeded(); const b = await button.boundingBox(), x = b.x + b.width / 2, y = b.y + b.height / 2; await page.mouse.click(x, y); await page.waitForTimeout(gap); await page.mouse.click(x, y); };
    await page.locator("main").getByText("Của tôi", { exact: true }).first().click(); await page.waitForTimeout(1500); await page.locator(".case-row", { hasText: "Đang xử lý" }).first().click(); await box.waitFor({ timeout: 15000 }); await box.fill(words); const send = page.getByRole("button", { name: "Gửi trả lời" }), where = page.url();
    for (const gap of [60, 150, 300]) {
      await twice(send, gap); await page.waitForTimeout(500); check(`CG-56 the card stays after a double click, ${gap} ms`, await dialog.isVisible());
      await twice(dialog.getByRole("button", { name: "Quay lại" }), gap); await page.waitForTimeout(700); check(`CG-52 nothing behind the card opens, ${gap} ms`, !(await dialog.isVisible()) && page.url() === where, page.url()); }
    check("CG-56 the words are still there", (await box.inputValue()) === words); await box.fill(""); await ctx.close(); }),
  part("CG-59", async () => { // another tab, a term or an arrow key asks before it takes the place of a reason half written; an empty one does not
    const ctx = await person("qldt.demo01"), page = await open(ctx, "/training?tab=year"), dialog = page.getByRole("dialog"), tab = name => page.getByRole("tab", { name, exact: true });
    await tab("Các đợt").click(); check("CG-59 nothing typed", !(await dialog.count()) && page.url().includes("tab=rounds")); await tab("Năm học").click();
    await page.getByRole("button", { name: "Điều chỉnh kế hoạch" }).first().click(); const box = page.locator("main textarea").first(); await box.pressSequentially("Thêm đợt rút bớt"); const year = page.locator(".tr-context select").first(), was = await year.inputValue();
    for (const [name, go] of [["tab", () => tab("Các đợt").click()], ["arrow key", async () => { await tab("Năm học").focus(); await page.keyboard.press("ArrowRight"); }], ["year", () => year.selectOption("__new__")]]) {
      await go(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); await page.waitForTimeout(300); check(`CG-59 ${name}`, (await box.inputValue()) === "Thêm đợt rút bớt" && (await year.inputValue()) === was); }
    await tab("Các đợt").click(); await dialog.getByRole("button", { name: "Rời trang" }).click(); await page.waitForTimeout(500); check("CG-59 yes goes there, once", !(await dialog.count()) && await tab("Các đợt").getAttribute("aria-selected") === "true"); await ctx.close(); }),
  part("CG-61", async () => { // a search leaves the line in which something is being written where it is
    const ctx = await person("qldt.demo01"); await ctx.route("**/v1/**", route => route.request().method() === "GET" ? route.continue() : route.abort());
    // No term of the sample data is still being planned: the page is told that this one is.
    await ctx.route("**/v1/training/years**", async route => { const answer = await route.fetch(); await route.fulfill({ response: answer, body: (await answer.text()).replaceAll('"FINALIZED"', '"PLANNING"') }); });
    for (const [where, press, find] of [["/advising", /^Thôi phân công/, "Tìm lớp"], ["/grades/approvals?tab=schemes", /^(Sửa|Đặt cơ cấu)/, "Tìm học phần"], ["/training?tab=sections", /^Hủy lớp/, "Tìm lớp"]]) {
      const page = await open(ctx, where), line = page.locator("main button").filter({ hasText: press }).first(), search = page.getByRole("searchbox", { name: find }); await line.click();
      const box = page.locator("main form textarea, main form input[name]:not([type=radio], [type=checkbox])").first(); await box.fill("Lý do đang gõ dở"); await search.fill("zzz"); await page.waitForTimeout(600);
      check(`CG-61 ${where}`, await box.isVisible() && (await box.inputValue()) === "Lý do đang gõ dở"); await page.close(); } await ctx.close(); }),
  part("CG-62", async () => { // the words are still asked about after their box was drawn anew
    const ctx = await person("knowledge-owner"), page = await open(ctx, "/knowledge/documents"), dialog = page.getByRole("dialog"), search = page.getByRole("searchbox", { name: "Tìm trong danh sách" }); await ctx.route("**/v1/**", route => route.request().method() === "GET" ? route.continue() : route.abort());
    await page.locator("main button").filter({ hasText: /^Từ chối/ }).first().click(); await page.locator("main textarea").last().fill("Lý do từ chối tài liệu"); await search.fill("zzz"); await page.waitForTimeout(1200); await search.fill(""); await page.waitForTimeout(1200);
    await page.locator("nav a[href^='/']:visible").filter({ hasNotText: /Tài liệu/ }).nth(2).click(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); check("CG-62 documents", (await page.locator("main textarea").last().inputValue()) === "Lý do từ chối tài liệu"); await ctx.close();
    const teacher = await person("gv.demo01"), lesson = await open(teacher, "/learning"), asked = []; lesson.on("dialog", d => { asked.push(d.type()); void d.accept(); }); await teacher.route("**/v1/**", route => route.request().method() === "GET" ? route.continue() : route.abort());
    const note = lesson.getByLabel("Nội dung ghi chú"), parts = lesson.locator("main nav button"), here = await parts.evaluateAll(list => list.findIndex(b => b.getAttribute("aria-pressed") === "true" || b.getAttribute("aria-current")));
    if (!(await note.count())) await lesson.locator("main").getByRole("button", { name: /^(Mở|Đọc|Học|Xem)/ }).first().click(); await note.fill("Ghi chú đang gõ dở"); await lesson.waitForTimeout(600);
    await parts.nth(here ? 0 : 1).click(); await lesson.waitForTimeout(2500); const gone = !(await note.count()); await parts.nth(Math.max(here, 0)).click(); await lesson.waitForTimeout(2500); if (!(await note.count())) await lesson.locator("main").getByRole("button", { name: /^(Mở|Đọc|Học|Xem)/ }).first().click(); await lesson.waitForTimeout(2500);
    check("CG-62 the note is there again", gone && (await note.inputValue()) === "Ghi chú đang gõ dở"); await lesson.reload(); check("CG-62 a reload asks about it", asked.join() === "beforeunload", asked.join()); await teacher.close(); }),
  part("CG-63", async () => { // another year begins with no form open; the same tab, or a term that changes nothing here, asks nothing
    const ctx = await person("qldt.demo01"), page = await open(ctx, "/training?tab=year"), dialog = page.getByRole("dialog"), select = page.locator(".tr-context select"), forms = page.locator("main form textarea");
    await page.getByRole("button", { name: "Điều chỉnh kế hoạch" }).first().click(); await forms.first().fill("Lý do của năm này"); await page.getByRole("tab", { name: "Năm học", exact: true }).click(); await page.waitForTimeout(400); const asked = [await dialog.count()];
    const other = box => box.evaluate(s => [...s.options].find(o => o.value !== s.value && !o.value.startsWith("__"))?.value); const term = await other(select.nth(1)).catch(() => null); if (term) { await select.nth(1).selectOption(term); await page.waitForTimeout(600); asked.push(await dialog.count()); }
    check("CG-64 nothing is asked when nothing goes", asked.every(n => !n) && (await forms.first().inputValue()) === "Lý do của năm này", asked.join());
    await select.first().selectOption(await other(select.first())); await dialog.getByRole("button", { name: "Rời trang" }).click(); await page.waitForTimeout(1200); check("CG-63 the other year has no form open", !(await forms.count())); await ctx.close(); }),
  part("CG-65", async () => { // on a phone what is opened over a list has its own address: Back returns to the list, one more leaves, and a reload shows the same
    const phone = { viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true };
    for (const [who, where, row, inside] of [["sv.demo38", "/tickets", "main .case-row", "main .case-back"], ["nv.demo02", "/staff", "main .case-row", "main .case-back"], ["sv.demo38", "/services", "main .service-row, main .campus-entries button, main li button", "main form textarea"],
      ["sv.demo38", "/policy/simulator", "main .rule-topics button", "main .rule form"], ["knowledge-owner", "/knowledge/sources", "main .kb-list li button", "main .kb-back"], ["sv.demo01", "/learning", "main button:text-matches('^(Đọc|Mở) ', 'i')", "#learning-reader"]]) {
      const ctx = await person(who, phone), page = await open(ctx, "/privacy"); await page.goto(base + where); const first = page.locator(row).filter({ visible: true }).first(), item = page.locator(inside).filter({ visible: true }).first(); await first.waitFor({ timeout: 20000 });
      const path = () => page.evaluate(() => location.pathname + location.search); await first.click(); await item.waitFor({ timeout: 15000 }); await page.waitForTimeout(500); const named = await path();
      await page.reload(); await item.waitFor({ timeout: 20000 }); await page.waitForTimeout(800); const again = await path(); await page.goBack(); await first.waitFor({ timeout: 8000 }); await page.waitForTimeout(500); const list = await path(), closed = !(await item.count());
      await first.click(); await item.waitFor({ timeout: 15000 }); await page.waitForTimeout(500); const button = page.locator("main .case-back, main .kb-back, #learning-reader header button, main .rule > button").filter({ visible: true }).first(); await button.click(); await first.waitFor({ timeout: 8000 }); await page.waitForTimeout(700); const shut = await path();
      await page.goBack({ waitUntil: "commit" }); await page.waitForTimeout(900); const left = await path(); check(`CG-65 ${where}`, named !== where && again === named && list === where && closed && shut === where && left === "/privacy", [named, again, list, closed, shut, left].join(" ")); await ctx.close(); } }),
  part("CG-68", async () => { // sent from the services: one step back leaves the page. The three writes are answered here, so no case is made.
    const ctx = await person("sv.demo38"), page = await open(ctx, "/privacy"), id = "01a2b000-0000-7000-8000-000000000001"; let form;
    const answer = (path, make) => ctx.route("**" + path, route => { if (route.request().method() === "GET") return route.continue(); const body = JSON.parse(route.request().postData() || "{}"); return route.fulfill({ json: make(body) }); });
    await answer("/v1/student-preparations/preview", body => { form = body.form; return { preview_id: "p1", confirmation_token: "c1", expires_at: "2099-01-01T00:00:00Z", payload: { id, form } }; });
    await answer("/v1/student-preparations/save", () => ({ effect: "draft_saved", receipt_id: "r1", document: { id, version: 1, form, status: "DRAFT", sent_to_university: false, updated_at: new Date().toISOString() } }));
    await answer("/v1/tickets", () => ({ id, code: "HS-2099-000001", due_at: null }));
    await page.goto(base + "/services"); await page.locator("main button").filter({ hasText: "Tạo hồ sơ" }).last().click(); await page.locator("#osw-reason").waitFor({ timeout: 15000 });
    for (const box of await page.locator("main form input[required]:visible").all()) await box.fill("Cơ sở dữ liệu"); await page.locator("#osw-reason").fill("Em cần được hỗ trợ thủ tục này"); await page.getByRole("button", { name: "Xem lại trước khi gửi" }).click();
    await page.getByLabel("Tôi đã đọc lại và nội dung trên là đúng").check(); await page.getByTestId("preview-send").click(); await page.getByTestId("draft-submit-result").waitFor({ timeout: 8000 }); await page.waitForTimeout(700);
    const path = () => page.evaluate(() => location.pathname + location.search), sent = await path(), list = !(await page.locator("#osw-reason").count()); await page.goBack({ waitUntil: "commit" }); await page.waitForTimeout(900);
    check("CG-68", sent === "/services" && list && (await path()) === "/privacy", `${sent} ${list} ${await path()}`); await ctx.close(); }),
  part("CG-69", async () => { // a reason of one line is asked about like any other text
    const ctx = await person("nv.demo04"), page = await open(ctx, "/staff"), rows = page.locator("main .case-row"), dialog = page.getByRole("dialog"); await rows.first().waitFor({ timeout: 15000 });
    for (const box of ["#staff-takeover-reason", "#staff-transfer-reason"]) { let at = -1; for (let i = 0; i < Math.min(await rows.count(), 10) && at < 0; i++) { await rows.nth(i).click(); await page.waitForTimeout(1200); if (await page.locator(box).count()) at = i; }
      if (at < 0) { check(`CG-69 ${box}`, false, "no case with this box"); continue; }
      await page.locator(`details:has(${box}) > summary`).click(); await page.locator(box).fill("Người xử lý nghỉ phép"); const other = rows.nth(at ? 0 : 1); await other.click(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); await page.waitForTimeout(400);
      const kept = await page.locator(box).inputValue(); await other.click(); await dialog.getByRole("button", { name: "Rời trang" }).click(); await page.waitForTimeout(1200); check(`CG-69 ${box}`, kept === "Người xử lý nghỉ phép" && !(await dialog.count()), kept); } await ctx.close(); }),
  part("CG-66", async () => { // a form left with its tab does not keep its line in later searches
    const ctx = await person("qldt.demo02"), page = await open(ctx, "/advising"); await page.locator("main button").filter({ hasText: /^Thôi phân công/ }).first().click(); await page.locator('main a[href="/advising?tab=warnings"]').click(); await page.waitForURL(/warnings/); await page.waitForTimeout(600);
    await page.locator('main a[href="/advising"]').first().click(); await page.waitForTimeout(800); await page.getByRole("searchbox", { name: "Tìm lớp" }).fill("zzz"); await page.waitForTimeout(500); check("CG-66", await page.getByText("Không có lớp nào khớp.").isVisible()); await ctx.close(); }),
  part("CG-67", async () => { // why a document is refused is not sent with a plain approval of it
    const ctx = await person("knowledge-owner"), page = await open(ctx, "/knowledge/documents"); await ctx.route("**/v1/**", route => route.request().method() === "GET" ? route.continue() : route.abort());
    const rows = page.locator("main li.kb-doc").filter({ has: page.getByRole("button", { name: "Duyệt", exact: true }) }), refuse = at => rows.nth(at).getByRole("button", { name: "Từ chối", exact: true }); await refuse(0).click(); await page.locator("main li textarea").first().fill("Tài liệu này sai số hiệu"); await refuse(1).click();
    await rows.nth(0).getByRole("button", { name: "Duyệt", exact: true }).click(); const card = page.getByRole("dialog"); await card.waitFor({ timeout: 4000 }); check("CG-67", !(await card.innerText()).includes("sai số hiệu"), (await card.innerText()).replace(/\s+/g, " ").slice(0, 120)); await ctx.close(); }),
  part("CG-64b", async () => { // the review being written stays whatever is chosen above the list, so nothing is asked
    const ctx = await person("knowledge-owner"), page = await open(ctx, "/knowledge/freshness"), panel = page.getByTestId("freshness-panel"); await panel.waitFor({ timeout: 20000 }); await panel.getByRole("button", { name: /^Đã rà soát/ }).first().click(); await panel.locator("textarea").fill("Ghi chú rà soát còn dở"); const chips = panel.locator(".campus-quick button"), n = await chips.count();
    for (let i = n - 1; i >= 0; i--) { await chips.nth(i).click(); await page.waitForTimeout(150); } check("CG-64 the review", n > 1 && !(await page.getByRole("dialog").count()) && (await panel.locator("textarea").inputValue()) === "Ghi chú rà soát còn dở", `${n} filters`); await ctx.close(); }),
  part("D-20", async () => { // Back asks about, and puts back, the page the words stand on; not the page where something was typed first
    for (const via of [[], ["/schedule"]]) { const ctx = await person("sv.demo09"), page = await open(ctx, "/chat"), name = `D-20 Back to ${via[0] || "/chat"}`, dialog = page.getByRole("dialog");
      await page.locator("#chat-input").pressSequentially("Câu hỏi còn gõ dở"); for (const to of via) { await page.locator(`nav a[href="${to}"]`).first().click(); await page.waitForURL(u => String(u).includes(to)); await page.waitForTimeout(1200); }
      await page.locator(".campus-account").first().click(); await page.locator('a[href="/privacy"]').last().click(); await page.waitForURL(/privacy/); await page.waitForTimeout(1500);
      const box = page.locator("main textarea").first(); await box.pressSequentially("Em xin bản sao dữ liệu"); await page.goBack(); await dialog.waitFor({ timeout: 4000 }); await dialog.getByRole("button", { name: "Ở lại" }).click(); await page.waitForTimeout(400);
      check(name, page.url().endsWith("/privacy") && (await box.inputValue()) === "Em xin bản sao dữ liệu", page.url()); await ctx.close(); } }),
  part("CG-55", async () => { // a reload asks about words that only the tab remembers, and says nothing about an empty box
    const ctx = await person("sv.demo08"), page = await open(ctx, "/services?kind=GENERAL_SUPPORT"), asked = []; page.on("dialog", d => { asked.push(d.type()); void d.accept(); });
    const box = page.locator("#osw-reason"); await box.waitFor({ timeout: 15000 }); await box.click(); await page.reload(); await box.waitFor(); check("CG-55 an empty box is not asked about", !asked.length);
    await box.click(); await page.keyboard.type("Em xin hỏi về học bổng"); await page.reload(); check("CG-55 a reload asks", asked.join() === "beforeunload", asked.join());
    await box.click(); await page.keyboard.type("Em xin hỏi về học bổng"); await page.locator('nav a[href="/schedule"]').first().click(); await page.waitForURL(/schedule/); await page.waitForTimeout(800); await page.reload(); check("CG-55 also from another page", asked.length === 2, asked.join()); await ctx.close(); }),
  part("CG-48", async () => { // the reason of a locked account is read whole on a phone
    const ctx = await person("qt.hoctap.demo", { viewport: { width: 375, height: 800 } }), page = await open(ctx, "/admin?tab=accounts"); await page.locator(".adm-table").waitFor({ timeout: 10000 });
    await page.getByRole("searchbox").or(page.locator("main input[type=search], main input[type=text]")).first().fill("Chuyên Gia"); await page.waitForTimeout(2500);
    const seen = await page.evaluate(() => [...document.querySelectorAll(".adm-table tbody th small")].map(e => { const r = document.createRange(); r.selectNodeContents(e); return Math.round(r.getBoundingClientRect().right - e.closest(".adm-table").getBoundingClientRect().right); }));
    await page.screenshot({ path: path.join(out, "accounts-375.png") }); check("CG-48 the reason wraps", seen.length && seen.every(x => x <= 0), JSON.stringify(seen)); await ctx.close(); }),
  part("CG-43", async () => { // a printed conversation shows that conversation only
    const ctx = await person("sv.demo05"), page = await open(ctx, "/chat"); await page.emulateMedia({ media: "print" }); check("CG-43 no list of other conversations on paper", !(await page.locator(".campus-chat-history").first().isVisible().catch(() => false)));
    const p = await open(ctx, "/exams"), pdf = await p.pdf({ format: "A4" }); fs.writeFileSync(path.join(out, "exams.pdf"), pdf); await ctx.close(); }),
  part("CG-25", async () => { const ctx = await person("sv.demo01"), page = await open(ctx, "/"); await page.waitForTimeout(1500); const text = await page.locator("main").innerText(); check("CG-25 the hour of a deadline", /Hạn \d\d:\d\d ngày \d\d\/\d\d/.test(text) && !/Bài tập[^\n]*\n[^\n]*\nHạn \d\d\/\d\d/.test(text), (text.match(/Hạn [^\n]*/g) || []).slice(0, 3).join(" | ")); await ctx.close(); }),
  part("CG-28", async () => { // paper is white, and nothing of a long page is cut off
    const ctx = await person("sv.demo01", { colorScheme: "dark" }), page = await open(ctx, "/grades"); await page.waitForTimeout(1200);
    const colour = () => page.evaluate(() => [document.documentElement.classList.contains("dark"), getComputedStyle(document.querySelector("h1")).color]);
    const before = await colour(); await page.evaluate(() => window.dispatchEvent(new Event("beforeprint"))); const during = await colour(); await page.evaluate(() => window.dispatchEvent(new Event("afterprint"))); const after = await colour();
    check("CG-28 prints in light colours", before[0] && !during[0] && after[0], JSON.stringify([before, during, after]));
    for (const where of ["/schedule", "/programme"]) { const p = await open(ctx, where); await p.waitForTimeout(1000); const pdf = await p.pdf({ format: "A4", printBackground: true }); const pages = (pdf.toString("latin1").match(/\/Type\s*\/Page[^s]/g) || []).length; fs.writeFileSync(path.join(out, where.slice(1) + ".pdf"), pdf); check(`CG-29 ${where} prints whole`, pages > 1, `${pages} pages`); } await ctx.close(); }),
  part("CG-104", async () => { // a programme is taken in as it was read: another cohort chosen afterwards has to be read again
    const ctx = await person("qldt.demo02"), page = await open(ctx, "/training?tab=catalog"); let taken = 0; await ctx.route("**/curricula:import", route => { taken++; return route.fulfill({ status: 409, json: { status: 409, detail: "Kiểm thử" } }); });
    await page.getByRole("button", { name: "Nhập chương trình", exact: true }).click(); await page.getByRole("combobox", { name: "Kế hoạch giảng dạy" }).selectOption({ label: "Khoa học máy tính (CSQT)" }); const code = page.getByLabel("Mã ngành"), cohort = page.getByLabel("Khóa", { exact: true }), yes = page.getByRole("button", { name: "Xác nhận nhập" });
    await code.fill("THU1"); await cohort.fill("K71"); await page.getByRole("button", { name: "Xem trước" }).click(); await yes.waitFor({ timeout: 20000 }); await cohort.fill("K72"); await page.waitForTimeout(400); check("CG-104 nothing to confirm after a change", !(await yes.isVisible()));
    await cohort.fill("K71"); await page.getByRole("button", { name: "Xem trước" }).click(); await yes.waitFor({ timeout: 20000 }); await yes.click(); const card = page.getByRole("alertdialog").or(page.getByRole("dialog")).last(); await card.waitFor({ timeout: 5000 }); const said = await card.innerText();
    check("CG-104 the question names what was read", /THU1 K71/.test(said) && !taken, said.slice(0, 120).replace(/\n/g, " ")); await ctx.close(); }),
  part("CG-30", async () => { const ctx = await person("qt.hoctap.demo", { viewport: { width: 1024, height: 800 } }), page = await open(ctx, "/admin?tab=accounts"); await page.locator(".adm-table").waitFor({ timeout: 10000 });
    const bad = await page.evaluate(() => ({ broken: [...document.querySelectorAll(".adm-table .campus-text-button")].filter(b => { const r = document.createRange(); r.selectNodeContents(b.firstChild); return r.getClientRects().length > 1; }).length, over: document.documentElement.scrollWidth - innerWidth, main: (m => m.scrollWidth - m.clientWidth)(document.querySelector("main")), panel: (t => Math.max(0, Math.round(t.getBoundingClientRect().right - t.closest(".campus-panel").getBoundingClientRect().right)))(document.querySelector(".adm-table")) }));
    await page.screenshot({ path: path.join(out, "accounts-1024.png") }); check("CG-30 buttons in one piece, nothing sticks out", !bad.broken && bad.over <= 0 && bad.main <= 0 && !bad.panel, JSON.stringify(bad)); await ctx.close(); }),
]);
await browser.close();
for (const r of results) console.log(r.ok ? "DAT" : "LOI", r.name, r.detail);
fs.writeFileSync(path.join(out, "result.json"), JSON.stringify(results, null, 1)); process.exitCode = results.every(r => r.ok) ? 0 : 1;
