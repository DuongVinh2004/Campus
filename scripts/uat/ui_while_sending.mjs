// What a person does while the page is saving. The answer to the confirmation takes three seconds; meanwhile every kind of control on the
// page is used as a person would: typed in, ticked, chosen. Whatever the page took must still stand there after the answer; a control that
// takes nothing meanwhile is fine. Writes on the sheets and forms here never reach the server: previews and confirmations are answered by
// this script. Usage: node scripts/uat/ui_while_sending.mjs <outdir> [regexp]
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/while-sending"; fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
process.on("uncaughtException", error => { console.log("LOI", String(error).split("\n")[0]); process.exit(2); }); // the whole error would print the request with its cookie
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const only = process.argv[3] && new RegExp(process.argv[3]), results = [], TAKES_MS = 3500, EACH = 3;
const preview = { preview_id: "01a2b4f0-0000-7000-8000-000000000001", confirmation_token: "gia", can_confirm: true, problems: [], effects: ["Kiểm thử, không ghi gì."], warnings: [], findings: [], summary: { total: 5, needs_approval: false }, expires_at: new Date(Date.now() + 6e5).toISOString() };

/** Every control in use on the page: its name, its place among those of the same name, and what it says now. */
const controls = page => page.evaluate(() => {
  const seen = {}, words = node => (node?.innerText ?? "").replace(/\s+/g, " ").trim().slice(0, 60);
  return [...document.querySelectorAll("main textarea, main input, main select, main button[aria-pressed]")].filter(node => !node.closest(".campus-quick, .tr-context")).map(node => { // not what leads to another part of the page
    const row = node.closest("li, tr"), kind = node.matches("select") ? "select" : node.matches("button") ? "pressed" : ["checkbox", "radio"].includes(node.type) ? node.type : "text";
    const name = `${kind}: ${node.getAttribute("aria-label") || words(node.closest("label") ?? document.querySelector(`label[for="${node.id}"]`)) || node.name || node.id || words(node)} / ${words(row?.querySelector("strong, th, p") ?? row)}`;
    const at = seen[name] = (seen[name] ?? -1) + 1, free = node.offsetParent !== null || node.getClientRects().length > 0;
    node.dataset.uat = `${name} #${at}`;
    return { key: node.dataset.uat, kind, free: free && !node.closest("[inert]") && node.type !== "file" && node.type !== "search", value: kind === "pressed" ? node.getAttribute("aria-pressed") : ["checkbox", "radio"].includes(kind) ? String(node.checked) : node.value };
  });
});

async function during(name, user, where, { prepare, press, edit = null }) {
  if (only && !only.test(name)) return;
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" }), page = await ctx.newPage(); let sent = 0, answered = 0;
  const send = async to => (await ctx.request.fetch(base + to, { headers: { Origin: base, "X-Campus-Request": "learning" } })).json();
  try {
    const entry = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } }); if (entry.status() !== 200) throw new Error("sign-in " + entry.status());
    await ctx.route(/\/v1\/(classes|assignments|grades|exam-lists|training|registration|announcements|advising|admin\/accounts)\b/, async route => {
      const to = new URL(route.request().url()).pathname, reply = json => route.fulfill({ json }).catch(() => {});
      if (route.request().method() === "GET") { if (!edit) return route.fallback(); const answer = await route.fetch().catch(() => null); if (!answer) return; const json = await answer.json().catch(() => null); return route.fulfill({ response: answer, ...(json ? { json: edit(to, json) ?? json } : {}) }).catch(() => {}); }
      if (/audience|:count|\/read$/.test(to)) return route.fallback();
      if (/confirm$/.test(to)) { sent = Date.now(); await new Promise(done => setTimeout(done, TAKES_MS)); answered = Date.now(); return reply({ action: "x", message: "", status: "PUBLISHED", ok: true }); }
      return reply(/\/drafts?(\/|$)/.test(to) && !/publish/.test(to) ? { id: "01a2b4f0-0000-7000-8000-000000000003", row_version: 1, code: "TB-GIA" } : preview); });
    await page.goto(base + (typeof where === "function" ? await where(send) : where), { waitUntil: "domcontentloaded" }); await page.locator("h1").first().waitFor({ timeout: 20000 }); await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(1500);
    const cannot = await prepare(page, send); if (cannot) { results.push({ name, ok: null, detail: cannot }); return; }
    const mine = new Set((await controls(page)).map(one => one.key)); await press(page); const card = page.getByRole("dialog"); await card.waitFor({ timeout: 10000 }); await card.getByRole("button").last().click();
    for (let i = 0; i < 40 && !sent; i++) await page.waitForTimeout(50); if (!sent) throw new Error("nothing was sent");
    const tried = [], took = []; await page.waitForTimeout(250);
    for (const kind of ["text", "radio", "checkbox", "select", "pressed"]) for (const one of (await controls(page)).filter(one => one.kind === kind && one.free && mine.has(one.key) && !(kind === "radio" && one.value === "true")).slice(-EACH)) {
      if (Date.now() - sent > TAKES_MS - 350) break; const node = page.locator(`[data-uat=${JSON.stringify(one.key)}]`).first();
      if (kind === "text") { await node.focus({ timeout: 300 }).catch(() => {}); await page.keyboard.press("End"); await page.keyboard.type("9"); }
      else if (kind === "select") { await node.focus({ timeout: 300 }).catch(() => {}); await page.keyboard.press("ArrowDown"); }
      else { const box = await node.evaluate(el => { const at = el.closest("label") ?? el; at.scrollIntoView({ block: "center" }); const b = at.getBoundingClientRect(); return [b.x + Math.min(b.width / 2, 40), b.y + b.height / 2]; }).catch(() => null); if (box) await page.mouse.click(...box); }
      const now = (await controls(page)).find(other => other.key === one.key); tried.push(one.key); if (now && now.value !== one.value) took.push({ key: one.key, value: now.value });
    }
    const early = !answered; await page.screenshot({ path: path.join(out, name.replace(/\W+/g, "-") + "-1.png") }); while (!answered) await page.waitForTimeout(100); await page.waitForTimeout(3000);
    const after = await controls(page), lost = took.filter(one => after.find(other => other.key === one.key)?.value !== one.value && !/^pressed/.test(one.key));
    results.push({ name, ok: tried.length > 0 && early && !lost.length, detail: `${tried.length} tried, ${took.length} taken${lost.length ? `, LOST ${lost.map(one => `${one.key} = ${one.value}`).join("; ")}` : ""}${early ? "" : ", the answer came before the last try"}` });
  } catch (error) { results.push({ name, ok: false, detail: String(error).split("\n").slice(0, 3).join(" ") }); }
  finally { await page.screenshot({ path: path.join(out, name.replace(/\W+/g, "-") + "-2.png") }).catch(() => {}); await ctx.close(); }
}

const button = (page, name) => page.locator("main").getByRole("button", { name }).first(), klass = "/classes?id=" + (process.env.UAT_CLASS || "01a2a257-6d64-78e7-904b-e9f16d0e2db9"), wait = (page, ms = 1500) => page.waitForTimeout(ms);
const exams = async send => (await send("/v1/exam-lists")).items, coming = one => Date.parse(one.starts_at) > Date.now();
await during("marks of a piece of coursework", "gv.demo09", process.env.UAT_WORK || "/classes?id=01a2a257-6d67-7f67-a392-09d7add1acee&tab=assignments&assignment=01a2b16a-4148-7e03-bf0c-3c3fec60e05b", { prepare: async page => { await button(page, /^Cả lớp/).click(); await page.locator(".rec-work input").first().fill("8"); }, press: page => button(page, "Lưu điểm").click() });
await during("the mark sheet of a class", "gv.demo19", klass + "&tab=grades", { prepare: async page => { const cell = page.locator("input[data-column]"); if (!(await cell.count())) return "no sheet to type in"; await cell.last().fill("8,5"); }, press: page => button(page, "Lưu điểm").click() });
await during("attendance", "gv.demo19", klass + "&tab=attendance", { prepare: async page => { const all = await page.locator("main a[href*='session=']").evaluateAll(list => list.map(one => one.getAttribute("href"))); for (const to of all) { await page.goto(base + to); await wait(page, 2500); if (await button(page, "Lưu điểm danh").count()) { await page.locator("main label", { hasText: /^Vắng$/ }).first().click(); const why = page.locator("main section[aria-label='Lý do'] textarea"); if (await why.count()) await why.fill("Kiểm thử, không ghi gì cả."); return; } } return "no session to record"; }, press: page => button(page, "Lưu điểm danh").click() });
await during("who did not come to an exam", "qldt.demo02", async send => `/exams?id=${(await exams(send)).find(one => one.status === "PUBLISHED" && one.students > 3)?.exam_id}`, { edit: (to, json) => /exam-lists\/[^/]+$/.test(to) && json.can ? { ...json, can: { ...json.can, record: true } } : null, prepare: async page => { await button(page, /^(Ghi|Sửa) người vắng thi/).click(); await wait(page, 500); await page.locator("main .rec-absent input[type=checkbox]").first().check(); const why = page.locator("main form textarea[name=reason]"); if (await why.count()) await why.fill("Kiểm thử, không ghi gì cả."); }, press: page => button(page, "Lưu vắng thi").click() });
await during("proctors of an exam", "qldt.demo02", async send => `/exams?id=${(await exams(send)).find(one => one.status && coming(one) && one.students > 3)?.exam_id}`, { prepare: async page => { const open = button(page, "Phân công giám thị"); if (!(await open.count())) return "no exam to name proctors for"; await open.click(); await wait(page, 500); }, press: page => button(page, "Lưu phân công").click() });
await during("exam lists made together", "qldt.demo02", "/exams", { prepare: async page => { const free = page.locator("main .rec-exam-line input[type=checkbox]:enabled"); if (await free.count() < 3) return "too few exams left to tick"; await free.first().check(); }, press: page => page.locator("main .rec-bar button").last().click() });
await during("a class opened in a term", "qldt.demo02", "/training?tab=sections", { prepare: async page => { const open = button(page, "Mở lớp"); if (!(await open.count())) return "no class can be opened"; await open.click(); await wait(page, 600); const form = page.getByRole("form", { name: "Mở lớp học phần" }); await form.getByLabel("Mã học phần").fill("IT3090"); await form.getByLabel("Mã lớp", { exact: true }).fill("IT3090-77"); await form.locator("input[type=number]").first().fill("40"); }, press: page => page.getByRole("form", { name: "Mở lớp học phần" }).getByRole("button", { name: "Mở lớp" }).click() });
await during("how a course is marked", "qldt.demo02", "/grades/approvals?tab=schemes", { prepare: async page => { const open = page.locator("main .campus-entry > button.fluent-btn-secondary, main .campus-entry button.fluent-btn-secondary").last(); if (!(await open.count())) return "no course to edit"; await open.click(); await wait(page, 800); const why = page.locator("main .rec-scheme textarea"); if (await why.count()) await why.fill("Kiểm thử, không ghi gì cả."); if (await page.locator("main .rec-scheme input").count() < 2) return "an empty scheme"; }, press: page => page.locator("main .rec-scheme button[type=submit]").click() });
await during("an announcement being sent", "nv.demo01", "/announcements/manage", { prepare: async page => { await page.locator("#ann-title-input").fill("Kiểm thử gõ khi đang gửi"); await page.locator("#ann-body-input").fill("Câu một."); await page.locator("#ann-classes").fill("66IT1"); await page.locator('main input[type="date"]:visible').first().fill("2027-03-01"); await wait(page, 1200); }, press: page => page.locator("main .compose-send button.fluent-btn-primary").click() });
await during("classes being registered", "sv.demo20", "/registration", { edit: (to, json) => /registration\/current$/.test(to) ? { ...json, terms: (json.terms ?? []).map(term => ({ ...term, enrolments: [], rounds: [{ id: "gia", kind: "ENROL", is_open: true, opened_at: "2026-12-01T00:00:00Z", closes_at: "2027-12-01T00:00:00Z" }] })) } : null, prepare: async page => { const pick = page.locator("main .reg-course button[aria-pressed=false]"); if (await pick.count() < 2) return "nothing to register for"; await pick.first().click(); await wait(page, 500); }, press: page => button(page, /^Lưu đăng ký|^Xem lại|^Lưu/).click() });

for (const r of results) console.log(`${r.ok === null ? "BO " : r.ok ? "DAT" : "LOI"} ${r.name} | ${r.detail}`);
console.log(`${results.filter(r => r.ok).length} DAT, ${results.filter(r => r.ok === false).length} LOI, ${results.filter(r => r.ok === null).length} BO QUA`);
await browser.close(); process.exit(results.some(r => r.ok === false) ? 1 : 0);
