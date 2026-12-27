// After something was done, the page goes on to something else. Every action of the training and records pages is carried out as a person would
// (its form is filled in, the question is answered with yes, this script answers that it went through), then everything around it is changed:
// the year, the term, the tab, a filter, and back. The page may never break. Nothing reaches the server. A term and a year are shown in each
// of their states, so that every button there can be pressed. Usage: node scripts/uat/ui_after_success.mjs <outdir> [regexp of "user page state"]
// UAT_WEB=http://127.0.0.1:3415 takes the pages from another build.
import fs from "node:fs"; import os from "node:os"; import path from "node:path"; import { createRequire } from "node:module";
import { pick } from "./pick.mjs";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", web = process.env.UAT_WEB, out = process.argv[2] || "var/e2e/after-success", only = pick(process.argv[3]); fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
process.on("uncaughtException", error => { console.log("LOI", String(error).split("\n")[0]); process.exit(2); }); // the whole error would print the request with its cookie
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const office = ["year", "catalog", "sections", "timetable", "exams", "rounds", "queues", "publish"].map(tab => `/training?tab=${tab}`), klass = "/classes?id=" + (process.env.UAT_CLASS || "01a2a257-6d64-78e7-904b-e9f16d0e2db9");
const terms = [["PUBLISHED", "APPROVED"], ["PLANNING", "DRAFT"], ["PLANNING", "APPROVED"], ["FINALIZED", "APPROVED"]].map(([term, year]) => ({ term, year }));
const PLAN = [["qldt.demo01", office.slice(0, 4), terms], ["qldt.demo02", office.slice(4), terms], ["qldt.demo02", ["/training/assignments", "/teaching", "/exams", "/grades/approvals?tab=progress", "/grades/approvals?tab=schemes", "/grades/approvals", "/advising", "/student-records"], [null]],
  ["bgh.demo01", ["/training/approvals"], [{ year: "SUBMITTED" }, null]], ["gv.demo19", [klass + "&tab=grades", klass + "&tab=attendance", klass + "&tab=assignments", klass + "&tab=leave", "/teaching", "/grades/approvals", "/exams", "/advising"], [null]],
  ["sv.demo20", ["/registration", "/grades", "/exams", "/classes"], [{ open: true }, null]], ["learning-admin", ["/admin?tab=accounts", "/admin?tab=records"], [null]]];
const preview = () => ({ preview_id: "01a2b4f0-0000-7000-8000-000000000001", confirmation_token: "gia", can_confirm: true, problems: [], effects: ["Kiểm thử, không ghi gì."], warnings: [], findings: [], summary: {}, expires_at: new Date(Date.now() + 6e5).toISOString() });
const PLACES = /Đăng xuất|Tải |^In( |$)|Chụp|Đính kèm|^(Đóng|Hủy|Thôi|Bỏ chọn ô|Bỏ qua)$|trang trước|trang sau/i, generic = text => text.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#");
let done = 0, broken = 0, unsent = [];

async function walk(user, where, state) {
  const title = `${user} ${where} ${state ? Object.values(state).join("+") : "như đang có"}`; if (only && !only.test(title)) return;
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 950 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh", serviceWorkers: web ? "block" : "allow" }); let went = 0, crash = "", tries = 0;
  const entry = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } }); if (entry.status() !== 200) { console.log(`LOI ${title} | sign-in ${entry.status()}`); broken++; return; }
  if (web) await ctx.route(url => url.origin === base && !url.pathname.startsWith("/v1/"), async route => { const answer = await route.fetch({ url: route.request().url().replace(base, web) }).catch(() => null); await (answer ? route.fulfill({ response: answer }) : route.abort()).catch(() => {}); });
  await ctx.route("**/v1/**", async route => { const request = route.request(), to = new URL(request.url()).pathname;
    if (request.method() === "GET") { const list = /\/training\/(years|years\/[^/]+\/terms)$/.test(to), mine = /registration\/current$/.test(to); if (!state || !(list || mine)) return route.fallback(); const answer = await route.fetch().catch(() => null); if (!answer) return; const json = await answer.json().catch(() => null);
      const as = one => ({ ...one, status: "week1_monday" in one ? state.year ?? one.status : state.term ?? one.status, ...(one.terms ? { terms: one.terms.map(as) } : {}) });
      const shown = !json ? json : mine ? { ...json, terms: (json.terms ?? []).map(term => ({ ...term, rounds: ["ENROL", "ADJUST", "WITHDRAW", "WISH_COLLECT"].map(kind => ({ id: kind, kind, is_open: true, opened_at: "2026-12-01T00:00:00Z", closes_at: "2027-12-01T00:00:00Z" })) })) } : Array.isArray(json) ? json.map(as) : { ...json, items: json.items?.map(as) };
      return route.fulfill({ response: answer, json: shown }).catch(() => {}); }
    if (!/^\/v1\/(classes|assignments|grades|exam-lists|training|registration|advising|teaching|admin\/accounts)\b/.test(to)) return route.abort().catch(() => {});
    if (/confirm$/.test(to)) { went++; return route.fulfill({ json: { action: "x", message: "", ok: true, id: "01a2b4f0-0000-7000-8000-000000000009" } }).catch(() => {}); }
    return route.fulfill({ json: preview() }).catch(() => {}); });
  const page = await ctx.newPage(); page.setDefaultTimeout(1500); page.on("pageerror", error => { crash ||= String(error).split("\n")[0]; }); page.on("crash", () => console.log(`LOI ${title} | the tab itself crashed at ${new Date().toISOString()}, free memory ${Math.round(os.freemem() / 1e6)} MB`)); page.on("dialog", dialog => void dialog.accept().catch(() => {}));
  const quiet = async (ms = 250, most = 700) => { await page.waitForTimeout(ms); await page.waitForLoadState("networkidle", { timeout: most }).catch(() => {}); };
  const open = async () => { await page.goto(base + where, { waitUntil: "domcontentloaded", timeout: 20000 }).catch(() => {}); await page.locator("h1").first().waitFor({ timeout: 15000 }).catch(() => {}); await quiet(300, 1500); await page.waitForFunction(() => document.querySelector("main h1") && !/Đang tải/.test(document.querySelector("main").innerText), null, { timeout: 10000 }).catch(() => {}); await page.locator("main details:not([open])").evaluateAll(list => list.forEach(d => { d.open = true; })).catch(() => {}); };
  const fell = async () => crash || (await page.locator("main, body").first().innerText().catch(() => "")).match(/Trang này gặp lỗi|Không mở được trang|gặp sự cố/)?.[0] || "", yes = () => page.locator("[role=dialog]:visible, [role=alertdialog]:visible").getByRole("button").last();
  const fill = async form => { for (const box of await form.locator("input:visible:enabled, textarea:visible:enabled, select:visible:enabled").all()) await box.evaluate(el => {
      const put = value => { Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); };
      if (el.tagName === "SELECT") { if (!el.value) { const other = [...el.options].find(o => o.value && !o.disabled); if (other) put(other.value); } return; }
      if (["checkbox", "radio"].includes(el.type)) { if (el.type === "checkbox" ? !el.checked : !document.querySelector(`input[name="${el.name}"]:checked`)) el.click(); return; } if (el.type === "file" || el.value) return;
      put(el.type === "date" ? el.min || "2027-03-01" : el.type === "time" ? "09:00" : el.type === "number" ? String(Math.max(Number(el.min) || 0, 3)) : /Phòng|phòng/.test(el.closest("label")?.innerText ?? "") ? "H3-204:60" : el.list?.options[0]?.value || (el.maxLength > 0 && el.maxLength < 20 ? "IT3090" : "Kiểm thử, không ghi gì cả")); }).catch(() => {}); };
  await open(); const names = new Map(); for (const text of await page.locator("main button:visible:enabled:not([role=tab], [aria-pressed], [aria-expanded])").evaluateAll(list => list.map(b => (b.getAttribute("aria-label") || b.innerText || "").replace(/\s+/g, " ").trim()))) if (text && !PLACES.test(text) && !names.has(generic(text))) names.set(generic(text), text);
  if (where.includes("timetable")) for (const cell of [["ô có buổi", "main td:has(button) button, main td [role=button]"], ["ô trống", "main td[tabindex]"]]) names.set(cell[0], cell);
  for (const [key, name] of [...names].slice(0, 10)) {
    await open(); crash = ""; went = 0; const start = page.url(), press = Array.isArray(name) ? page.locator(name[1]).first() : page.locator("main").getByRole("button", { name, exact: true }).first();
    await press.waitFor({ timeout: 6000 }).catch(() => {}); await press.click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(300); tries++;
    for (let step = 0; step < 3 && !went; step++) { // a question, or a form first
      if (await yes().count()) { await fill(page.locator("[role=dialog]:visible, [role=alertdialog]:visible").last()); await yes().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(400); continue; }
      const form = page.locator("main form:visible:not([role=search])").last(); if (!(await form.count())) break; await fill(form); await page.waitForTimeout(150); await form.locator("button[type=submit]").last().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(400); }
    await quiet(400); let fault = await fell(); const steps = []; if (!went) { unsent.push(`${title} | ${key}`); if (!fault) continue; } else done++;
    // Everything around it: the lists first, a year and a term among them, then the tabs and filters, then back.
    const lists = await page.locator("main select:visible:enabled").count();
    for (let i = 0; i < Math.min(lists, 5) && !fault; i++) { const list = page.locator("main select:visible:enabled").nth(i), label = await list.evaluate(el => el.getAttribute("aria-label") || el.closest("label")?.innerText.split("\n")[0] || "?").catch(() => "?"); for (const value of (await list.evaluate(el => [...el.options].filter(o => !o.disabled && o.value !== el.value).map(o => o.value)).catch(() => [])).slice(0, 2)) { await list.selectOption(value, { timeout: 1500 }).catch(() => {}); await quiet(200); if (await yes().count()) { await yes().click({ timeout: 1500 }).catch(() => {}); await quiet(150); } steps.push(label); if ((fault = await fell())) break; } }
    const tabs = await page.locator("main :is([role=tab]:not([aria-selected=true]), [aria-pressed=false]):visible:enabled").count();
    for (let i = 0; i < Math.min(tabs, 6) && !fault; i++) { await page.locator("main :is([role=tab]:not([aria-selected=true]), [aria-pressed=false]):visible:enabled").nth(i).click({ timeout: 1500 }).catch(() => {}); await quiet(150); if (await yes().count()) await yes().click({ timeout: 1500 }).catch(() => {}); steps.push(`thẻ ${i + 1}`); fault = await fell(); }
    if (!fault && page.url() !== start) { await page.goBack({ timeout: 3000 }).catch(() => {}); await quiet(200); steps.push("Back"); fault = await fell(); }
    if (fault) { broken++; await page.screenshot({ path: path.join(out, `${broken}.png`) }).catch(() => {}); console.log(`LOI ${title} | ${key}${went ? "" : " (chưa gửi)"} → ${steps.join(", ")} | ${fault}`); }
  }
  console.log(`   ${title}: ${tries} nút`); await ctx.close();
}
const jobs = PLAN.map(([user, pages, states]) => async () => { for (const where of pages) for (const state of states) await walk(user, where, state).catch(error => { broken++; console.log(`LOI ${user} ${where} | ${String(error).split("\n")[0]}`); }); }), together = Number(process.env.UAT_TOGETHER || 2);
await Promise.all(Array.from({ length: together }, async () => { while (jobs.length) await jobs.shift()(); }));
fs.writeFileSync(path.join(out, "unsent.txt"), unsent.join("\n")); console.log(`${done} việc làm xong rồi đi tiếp, ${unsent.length} nút không gửi gì, ${broken} LOI`); await browser.close(); process.exit(broken ? 1 : 0);
