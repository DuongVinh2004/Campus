// The answer that never comes. Everything that makes a new record is sent twice: the first request reaches the server and is carried
// out, its answer is cut off, the page says it could not connect, and the person presses the button again. Whatever was being made
// must be there once. Works on the running copy (8015) and takes back what it made. Usage: node scripts/uat/ui_lost_answer.mjs <outdir> [regexp]
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/lost-answer"; fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const only = process.argv[3] && new RegExp(process.argv[3]), results = [], stamp = Date.now().toString(36);

/**
 * `write`: the request that makes the record. `made`: its id in an answer (or how many there are). `undo`: takes it back with the page's own session.
 * `same` holds when the second answer names the record of the first one.
 */
async function lost(name, user, where, { write, fill, press, made = body => body.id, undo, same = (a, b) => a === b, tidy = async () => {} }) {
  if (only && !only.test(name)) return;
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" }), got = [], page = await ctx.newPage();
  const send = (method, to, data) => ctx.request.fetch(base + to, { method, headers: { Origin: base, "X-Campus-Request": "learning", "Idempotency-Key": crypto.randomUUID() }, data });
  try {
    const entry = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } }); if (entry.status() !== 200) throw new Error("sign-in " + entry.status());
    await ctx.route("**/v1/**", async route => { const request = route.request(); if (request.method() !== "POST" || !write.test(new URL(request.url()).pathname)) return route.fallback();
      const answer = await route.fetch(); got.push({ status: answer.status(), key: request.headers()["idempotency-key"], body: await answer.json().catch(() => null) }); return got.length === 1 ? route.abort("connectionreset") : route.fulfill({ response: answer }); });
    await page.goto(base + (typeof where === "function" ? await where(send) : where), { waitUntil: "domcontentloaded" }); await page.locator("h1").first().waitFor({ timeout: 20000 }); await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(800);
    await fill(page); await press(page, 1); await page.waitForTimeout(2500); await page.screenshot({ path: path.join(out, name.replace(/\W+/g, "-") + "-1.png") });
    if (got.length < 2) { await press(page, 2); await page.waitForTimeout(2500); } await page.screenshot({ path: path.join(out, name.replace(/\W+/g, "-") + "-2.png") });
    const [first, second] = got.map(answer => made(answer.body ?? {})), once = got.length > 1 && got[0].status < 300 && got[1].status < 300 && same(first, second);
    results.push({ name, ok: once, detail: `${got.map(a => a.status).join(" ")} ${got.length > 1 && got[0].key === got[1].key ? "one key" : "keys differ"} ${JSON.stringify([first, second])}` });
    if (undo) for (const one of new Set([first, second])) if (one) { const back = await undo(send, one); if (back && back.status() >= 300) results.at(-1).detail += ` (not taken back: ${back.status()})`; }
  } catch (error) { results.push({ name, ok: false, detail: String(error).split("\n").slice(0, 4).join(" ") + ` got ${got.length}` }); await page.screenshot({ path: path.join(out, name.replace(/\W+/g, "-") + "-error.png") }).catch(() => {}); }
  await tidy(send).catch(() => {}); await ctx.close();
}

const paper = path.resolve(out, `thu-${stamp}.pdf`); fs.writeFileSync(paper, "%PDF-1.4\n%%EOF\n");
const agree = async page => { await page.getByRole("button", { name: "Xem lại trước khi gửi" }).click(); await page.getByLabel("Tôi đã đọc lại và nội dung trên là đúng").check(); await page.getByTestId("preview-send").click(); };
const lecture = "/learning?session_id=" + (process.env.UAT_SESSION || "01a1fde2-ba3a-7d7d-bb4e-176ec5ca0ccc"), unfold = page => page.evaluate(() => document.querySelectorAll("main details").forEach(d => { d.open = true; }));
const openCase = async (page, row) => { await page.locator("main .case-row").nth(row).click(); await page.waitForTimeout(1500); };

await lost("a case, looked through again", "sv.demo37", "/services?kind=GENERAL_SUPPORT", { write: /^\/v1\/tickets$/, fill: page => page.locator("#osw-reason").fill(`Kiểm thử mất trả lời ${stamp}, em cần hỗ trợ`), press: agree,
  undo: (send, id) => send("POST", `/v1/tickets/${id}/cancel`, { reason: "Kiểm thử" }) });
await lost("a case, other words the second time", "sv.demo36", "/services?kind=GENERAL_SUPPORT", { write: /^\/v1\/tickets$/, fill: page => page.locator("#osw-reason").fill(`Kiểm thử mất trả lời ${stamp}, em cần hỗ trợ`),
  // The second sending finds the first case and stops; only a third one, on purpose, makes another.
  press: async (page, time) => { if (time === 2) await page.locator("#osw-reason").fill(`Kiểm thử mất trả lời ${stamp}, em đã sửa chữ`); await agree(page); if (time === 2) { await page.getByText(/Lần gửi trước đã đến nơi: hồ sơ HS-/).waitFor({ timeout: 8000 }); await agree(page); } },
  same: (a, b) => a !== b, undo: (send, id) => send("POST", `/v1/tickets/${id}/cancel`, { reason: "Kiểm thử" }) });
await lost("a note of the staff", "nv.demo04", "/staff", { write: /\/note$/, fill: async page => { for (let i = 0; i < 8 && !(await page.getByTestId("staff-note-input").count()); i++) await openCase(page, i); await unfold(page); await page.getByTestId("staff-note-input").fill(`Ghi chú thử ${stamp}`); },
  press: page => page.getByTestId("staff-note-submit").click(), made: body => (body.events ?? []).filter(event => event.body === `Ghi chú thử ${stamp}`).length, same: (a, b) => a === 1 && b === 1 });
await lost("a reply template", "nv.demo04", "/staff", { write: /\/reply-templates$/, fill: async page => { for (let i = 0; i < 8 && !(await page.getByRole("button", { name: /Quản lý mẫu|Thêm mẫu/ }).count()); i++) await openCase(page, i); await page.getByRole("button", { name: /Quản lý mẫu|Thêm mẫu/ }).first().click();
  const more = page.getByRole("dialog").getByRole("button", { name: "Thêm mẫu" }); if (await more.count()) await more.click(); await page.locator("#template-title").fill(`Mẫu thử ${stamp}`); await page.locator("#template-body").fill("Chào bạn, phòng đã nhận hồ sơ."); },
  press: page => page.getByRole("dialog").locator('button[type="submit"]').click(), undo: (send, id) => send("DELETE", `/v1/staff/reply-templates/${id}`) });
await lost("a draft of an announcement", "nv.demo04", "/announcements/manage", { write: /\/announcements\/drafts$/, fill: async page => { await page.locator("#ann-title-input").fill(`Nháp thử ${stamp}`); await page.locator("#ann-body-input").fill("Thông báo thử, không gửi."); await page.locator("#ann-classes").fill("66IT1");
  await page.locator('main input[type="date"]:visible').first().fill("2027-03-01"); }, press: page => page.getByRole("button", { name: "Lưu bản nháp" }).click(), undo: (send, id) => send("DELETE", `/v1/announcements/${id}/draft`) });
await lost("a request about personal data", "sv.demo35", "/privacy", { write: /\/privacy\/requests$/, fill: async page => { if (!(await page.locator("#privacy-text").isVisible().catch(() => false))) await page.getByRole("button", { name: /yêu cầu/i }).first().click(); await page.locator("#privacy-kind").selectOption("CORRECTION"); await page.locator("#privacy-text").fill(`Ngày sinh ghi sai, kiểm thử ${stamp}`); },
  press: page => page.locator('form:has(#privacy-text) button[type="submit"]').click(), made: body => body.request_id ?? body.id, undo: (send, id) => send("POST", `/v1/privacy/requests/${id}:cancel`, {}) });
await lost("an event of one's own", "sv.demo35", "/schedule", { write: /\/schedule\/events$/, fill: async page => { await page.getByTestId("add-event-button").click(); const card = page.getByRole("dialog"); await card.locator('input:not([type="date"]):not([type="time"]):not([type="checkbox"])').first().fill(`Tự học thử ${stamp}`); },
  press: page => page.getByTestId("event-save-button").click(), undo: (send, id) => send("DELETE", `/v1/students/me/schedule/events/${id}`) });
await lost("a room", "gv.demo18", "/rooms", { write: /\/rooms\/book$/, fill: async page => { await page.locator('[data-testid^="room-book-"]').first().click(); const card = page.getByRole("dialog"); const why = card.locator("textarea, input[type=text], input:not([type])").first(); if (await why.count()) await why.fill("Họp nhóm kiểm thử"); await page.getByTestId("booking-preview-button").click(); await page.getByTestId("booking-confirm-button").waitFor({ timeout: 8000 }); },
  press: page => page.getByTestId("booking-confirm-button").click(), undo: (send, id) => send("POST", `/v1/rooms/bookings/${id}/cancel`, { reason: "Kiểm thử" }) });
await lost("a set of exercises", "gv.demo01", lecture, { write: /\/practice-sets$/, fill: async page => { await unfold(page); const form = page.getByRole("form", { name: /bộ/i }).first(); await form.locator("input").first().fill(`Bộ thử ${stamp}`); }, press: page => page.getByRole("form", { name: /bộ/i }).first().locator("button").last().click(),
  undo: (send, id) => send("POST", `/v1/learning/practice-sets/${id}/retirement`, { revision: 1 }) });
await lost("a concept of the class", "gv.demo01", lecture, { write: /\/concepts$/, fill: async page => { await unfold(page); const form = page.getByRole("form", { name: "Thêm khái niệm" }); await form.getByLabel("Tên khái niệm").or(form.locator("input").first()).first().fill(`Khái niệm thử ${stamp}`); await form.getByLabel("Mô tả").fill("Mô tả thử"); }, press: page => page.getByRole("form", { name: "Thêm khái niệm" }).getByRole("button").click(),
  undo: (send, id) => send("PATCH", `/v1/learning/mastery/concepts/${id}`, { revision: 1, status: "RETIRED" }) });
for (const [name, write, act] of [["a line of the student in a case", /\/reply$/, async page => { await page.locator("#ticket-reply-input").fill(`Em gửi thêm, kiểm thử ${stamp}`); }], ["a file in a case", /\/attachments$/, async () => {}]])
  await lost(name, "sv.demo37", async send => `/tickets?id=${(await (await send("GET", "/v1/tickets")).json()).items.find(t => t.status === "SUBMITTED")?.id}`, { write, fill: async page => { await page.waitForTimeout(1000); await act(page); },
    press: async page => name.includes("file") ? page.locator('input[type="file"]').first().setInputFiles(paper) : (async () => { await page.getByTestId("ticket-reply-submit").click(); await page.getByRole("dialog").getByRole("button", { name: "Gửi", exact: true }).click(); })(),
    ...(name.includes("file") ? {} : { made: body => (body.events ?? []).filter(event => event.body === `Em gửi thêm, kiểm thử ${stamp}`).length, same: (a, b) => a === 1 && b === 1 }) });
await lost("a question nobody could answer", "sv.demo34", "/chat", { write: /\/answer-gap-reports$/, fill: async page => { await page.locator("#chat-input").fill("Giá vé xe buýt đêm nay là bao nhiêu?"); await page.keyboard.press("Enter"); await page.locator('.chat-turn[data-from="assistant"]').last().waitFor({ timeout: 30000 }); await page.waitForTimeout(4000);
  const report = page.getByRole("button", { name: "Báo thiếu thông tin" }).last(); if (!(await report.isVisible().catch(() => false))) await page.locator('.chat-turn[data-from="assistant"]').last().getByRole("button", { name: /Thêm|khác/i }).first().click(); await report.click(); await page.getByRole("dialog").getByRole("checkbox").check(); },
  press: page => page.getByRole("dialog").getByRole("button", { name: "Gửi", exact: true }).click(), made: body => body.delete_code, undo: (send, code) => send("POST", "/v1/answer-gap-reports/delete", { delete_code: code }) });

for (const r of results) console.log(`${r.ok ? "DAT" : "LOI"} ${r.name} | ${r.detail}`);
console.log(`${results.filter(r => r.ok).length} DAT, ${results.filter(r => !r.ok).length} LOI`);
await browser.close(); process.exit(results.some(r => !r.ok) ? 1 : 0);
