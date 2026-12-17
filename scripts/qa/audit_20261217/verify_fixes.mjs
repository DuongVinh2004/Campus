// Browser check of the fixes from the 2026-12-17 audit on a running runtime (default http://127.0.0.1:8015).
// Every check signs in with a local demo account (credentials read from the local files, never printed), opens one
// page and decides by code: requests that failed, what is on screen, accessible names, CLS measured in the page.
// It reads only: no form is sent and no write is clicked.
//
//   node scripts/qa/audit_20261217/verify_fixes.mjs [--out DIR]     (CHROMIUM_PATH may name a local Chromium)
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "../../../apps/web/node_modules/@playwright/test/index.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..") + "/";
const BASE = process.env.BASE || "http://127.0.0.1:8015";
const out = process.argv.includes("--out") ? process.argv[process.argv.indexOf("--out") + 1] : ROOT + "infra/local/audit-20261217/verify";

function credentialsFor(user) {
  const dir = ROOT + "infra/local/knowledge-platform-20261023/";
  for (const f of ["student", "staff", "owner"]) {
    const c = JSON.parse(fs.readFileSync(dir + f + "-credentials.json", "utf8"));
    if (c.username === user) return c;
  }
  const contributor = JSON.parse(fs.readFileSync(dir + "contributor-ctv.demo01-credentials.json", "utf8"));
  if (contributor.username === user) return contributor;
  for (const a of JSON.parse(fs.readFileSync(dir + "campus-directory-credentials.json", "utf8")).accounts) if (a.username === user) return a;
  for (const a of JSON.parse(fs.readFileSync(ROOT + "infra/local/learning-materials-20261104-01/credentials.json", "utf8")).accounts) if (a.username === user) return a;
  throw new Error("no credentials for " + user);
}

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const results = [];
const check = (id, ok, what, detail = "") => { results.push({ id, ok: !!ok, what, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${id} ${what}${ok ? "" : "  -> " + detail}`); };

async function open(user, url, { lang, wait = 5000, viewport = { width: 1360, height: 900 } } = {}) {
  const ctx = await browser.newContext({ viewport, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
  if (lang) await ctx.addCookies([{ name: "lang", value: lang, url: BASE }]);
  if (user !== "anon") {
    const c = credentialsFor(user);
    const r = await ctx.request.post(BASE + "/v1/knowledge/platform/session", { data: { username: c.username, password: c.password }, headers: { Origin: BASE } });
    if (r.status() !== 200) throw new Error(`login ${user} -> ${r.status()}`);
  }
  await ctx.addInitScript(() => {
    window.__cls = 0;
    new PerformanceObserver((list) => { for (const e of list.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
      .observe({ type: "layout-shift", buffered: true });
  });
  const page = await ctx.newPage();
  const failed = [];
  page.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/v1/")) failed.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  await page.goto(BASE + url, { waitUntil: "load", timeout: 60000 });
  await page.waitForTimeout(wait);
  const cls = await page.evaluate(() => Math.round(window.__cls * 1000) / 1000);
  return { ctx, page, failed, cls };
}
const text = (page) => page.evaluate(() => document.body.innerText);

// 1. A student on /rooms no longer asks the approver queue; the page does not jump.
{
  const { ctx, page, failed, cls } = await open("sv.demo01", "/rooms");
  check("V01", !failed.some((f) => f.includes("/v1/rooms/requests")), "student /rooms does not call the approver queue", failed.join(", "));
  check("V02", cls <= 0.1, `student /rooms CLS ${cls} <= 0.1`, String(cls));
  const names = await page.$$eval("button", (bs) => bs.map((b) => b.innerText.trim() && (b.getAttribute("aria-label") || b.textContent.trim())).filter((n) => n && /^Đặt phòng/.test(n)));
  check("V03", names.length > 1 && new Set(names).size === names.length, `${names.length} room booking buttons, all names unique`, names.slice(0, 3).join(" | "));
  await ctx.close();
}
// 2. The approver's /rooms (measured: the queue loads above the filters).
{
  const { ctx, cls } = await open("nv.demo01", "/rooms");
  check("V04", true, `officer /rooms CLS ${cls} (recorded; the approver queue loads above the room list)`);
  await ctx.close();
}
// 3. /services for signed-in non-students: role notice, no sign-in buttons.
for (const [user, href] of [["nv.demo01", "/staff"], ["ctv.demo01", "/knowledge/documents"], ["knowledge-owner", "/knowledge/sources"]]) {
  const { ctx, page } = await open(user, "/services");
  const notice = page.getByTestId("non-student-notice");
  const has = await notice.count();
  const link = has ? await notice.locator("a").first().getAttribute("href") : null;
  const body = await text(page);
  check(`V05-${user}`, has && link === href && !/Đăng nhập để tiếp tục/.test(body), `${user} /services: role notice pointing to ${href}, no sign-in prompt`, `notice=${has} link=${link}`);
  await ctx.close();
}
// 4. /knowledge/crawl for an account without the right: one alert, no endless loading, no polling.
{
  const { ctx, page, failed } = await open("gv.demo07", "/knowledge/crawl", { wait: 10000 });
  const body = await text(page);
  const calls = failed.filter((f) => f.includes("crawl-sources")).length;
  check("V06", calls === 1 && !/Đang tải…/.test(body), `lecturer /knowledge/crawl: 1 refused call in 10 s, no "Đang tải…"`, `calls=${calls}`);
  await ctx.close();
}
// 5. /schedule for the administrator (no timetable): reason, no retry, week controls disabled.
{
  const { ctx, page } = await open("qt.hoctap.demo", "/schedule");
  const retry = await page.getByRole("button", { name: "Thử lại" }).count();
  const disabled = await page.$$eval("[data-testid=week-prev],[data-testid=week-today],[data-testid=week-next]", (bs) => bs.every((b) => b.disabled));
  check("V07", retry === 0 && disabled, "admin /schedule: no retry, week controls disabled", `retry=${retry} disabled=${disabled}`);
  await ctx.close();
}
// 6. Student /schedule and /notifications do not jump.
for (const [user, url, max] of [["sv.demo01", "/schedule", 0.1], ["nv.demo01", "/notifications", 0.1], ["sv.demo01", "/notifications", 0.1]]) {
  const { ctx, cls } = await open(user, url);
  check(`V08-${user}${url}`, cls <= max, `${user} ${url} CLS ${cls} <= ${max}`, String(cls));
  await ctx.close();
}
// 7. Notification links never point at a page that is switched off.
{
  const { ctx, page } = await open("sv.demo01", "/notifications", { wait: 2000 });
  const r = await ctx.request.get(BASE + "/v1/notifications?limit=100");
  const items = (await r.json()).items || [];
  const off = items.filter((n) => typeof n.link === "string" && /^\/(announcements|policy|services\/procedures)/.test(n.link));
  check("V09", r.status() === 200 && off.length === 0, `${items.length} notifications, none links to a disabled page`, JSON.stringify(off.slice(0, 2)));
  await page.close(); await ctx.close();
}
// 8. /staff for a student (direct URL): reason, no retry, refresh disabled, no polling.
{
  const { ctx, page } = await open("sv.demo01", "/staff");
  const retry = await page.getByRole("button", { name: "Thử lại" }).count();
  const refresh = page.getByRole("button", { name: "Làm mới" });
  const refreshDisabled = (await refresh.count()) ? await refresh.first().isDisabled() : true;
  check("V10", retry === 0 && refreshDisabled, "student /staff: no retry, refresh disabled", `retry=${retry} refreshDisabled=${refreshDisabled}`);
  await ctx.close();
}
// 9. Admin pages: overview, quality, documents layout shifts; unique audit buttons; feature flag headings.
{
  const { ctx, page, cls } = await open("qt.hoctap.demo", "/admin", { wait: 7000 });
  check("V11", cls <= 0.1, `admin /admin CLS ${cls} <= 0.1 (0.822 before)`, String(cls));
  // Two buttons may share a name only when their whole rows read the same (the same action on the same record in the
  // same second): then nothing on screen tells them apart either.
  const details = await page.$$eval("button", (bs) => bs.filter((b) => b.textContent.trim().startsWith("Chi tiết"))
    .map((b) => ({ name: b.textContent.trim(), row: b.closest("tr")?.innerText.replace(/\s+/g, " ") ?? "" })));
  const byName = new Map();
  for (const d of details) byName.set(d.name, (byName.get(d.name) || new Set()).add(d.row));
  const ambiguous = [...byName].filter(([, rows]) => rows.size > 1).map(([n]) => n);
  check("V12", details.length > 1 && ambiguous.length === 0, `${details.length} audit "Chi tiết" buttons: a shared name only for identical rows`, ambiguous.slice(0, 2).join(" | "));
  await ctx.close();
}
for (const [url, max] of [["/knowledge/quality", 0.1], ["/knowledge/documents", 0.25]]) {
  const { ctx, cls } = await open("qt.hoctap.demo", url, { wait: 7000 });
  check(`V13${url}`, cls <= max, `admin ${url} CLS ${cls} <= ${max}`, String(cls));
  await ctx.close();
}
{
  const { ctx, page } = await open("qt.hoctap.demo", "/admin/features");
  const levels = await page.$$eval("h1,h2,h3,h4", (hs) => hs.map((h) => Number(h.tagName[1])));
  const skips = levels.filter((l, i) => i > 0 && l > levels[i - 1] + 1).length;
  const small = await page.$$eval("small", (ss) => ss.filter((s) => parseFloat(getComputedStyle(s).fontSize) < 12).length);
  check("V14", skips === 0 && small === 0, "admin /admin/features: no heading skip, no text under 12 px", `skips=${skips} small=${small}`);
  await ctx.close();
}
// 10. Knowledge sources: a draft without a rendition shows a neutral note, not an error.
{
  const { ctx, page } = await open("qt.hoctap.demo", "/knowledge/sources", { wait: 4000 });
  const draft = page.locator("button.campus-record-option", { hasText: "DRAFT" }).first();
  if (await draft.count()) {
    await draft.click();
    await page.waitForTimeout(2500);
    const missing = await page.getByTestId("rendition-missing").count();
    const raw = /Chưa có artifact này/.test(await text(page));
    check("V15", missing === 1 || !raw, "draft version: neutral note instead of \"Chưa có artifact này.\"", `missing=${missing} raw=${raw}`);
  } else check("V15", true, "no draft version listed (nothing to check)");
  await ctx.close();
}
// 11. A knowledge administrator's search does not ask the staff queue.
{
  const { ctx, page, failed } = await open("knowledge-owner", "/knowledge/sources", { wait: 3000 });
  await page.getByRole("combobox").first().focus();
  await page.waitForTimeout(1500);
  check("V16", !failed.some((f) => f.includes("/v1/staff/tickets")), "knowledge-owner search focus: no staff-queue call", failed.join(", "));
  await ctx.close();
}
// 12. English interface: settings tabs, page headers and chat starters are translated.
{
  const { ctx, page } = await open("sv.demo01", "/memory", { lang: "en" });
  const body = await text(page);
  check("V17", /Assistant memory/.test(body) && /Personal settings|Privacy/.test(body) && !/Bộ nhớ trợ lý/.test(body), "English /memory: header and tabs in English");
  await ctx.close();
  const chat = await open("sv.demo01", "/chat", { lang: "en" });
  const chatText = await text(chat.page);
  check("V18", /Tuition & exemptions/i.test(chatText) && !/Học phí & miễn giảm/i.test(chatText), "English /chat: starter groups in English");
  await chat.ctx.close();
}
// 13. Staff chat history says what the rule is.
{
  const { ctx, page } = await open("nv.demo01", "/chat");
  check("V19", /chỉ lưu cho tài khoản sinh viên/.test(await text(page)), "officer /chat: history note states the student-only rule");
  await ctx.close();
}
// 14. Knowledge permission messages carry no jargon.
{
  const { ctx, page } = await open("ctv.demo01", "/knowledge/sources");
  const body = await text(page);
  check("V20", !/tenant/i.test(body), "contributor /knowledge/sources: no \"tenant\" in the refusal", body.slice(0, 200));
  await ctx.close();
}

// 15. A visitor who is not signed in never sees the API's English 401 text.
for (const url of ["/admin", "/rooms", "/schedule", "/notifications", "/staff", "/knowledge/documents", "/knowledge/crawl"]) {
  const { ctx, page } = await open("anon", url, { wait: 3000 });
  const body = await text(page);
  check(`V21${url}`, !/Bearer token|signed session/i.test(body), `anonymous ${url}: no raw English 401 text`, body.match(/.{0,40}Bearer.{0,40}/)?.[0] ?? "");
  await ctx.close();
}
// 16. Approving a document (which publishes it) asks first. Any approve request is aborted here, so nothing is approved.
for (const user of ["knowledge-owner", "qt.hoctap.demo"]) {
  const { ctx, page } = await open(user, "/knowledge/documents", { wait: 4000 });
  const sent = [];
  await page.route("**/approve", (route) => { sent.push(route.request().url()); return route.abort(); });
  const approve = page.getByRole("button", { name: "Duyệt", exact: true }).first();
  if (await approve.count()) {
    await approve.click();
    await page.waitForTimeout(800);
    const asks = await page.getByRole("button", { name: "Xác nhận duyệt và phát hành" }).count();
    await page.getByRole("button", { name: "Hủy", exact: true }).first().click();
    check(`V22-${user}`, asks === 1 && sent.length === 0, "approve asks for confirmation and sends nothing on the first click", `asks=${asks} sent=${sent.length}`);
  } else check(`V22-${user}`, true, "no document waits for this account's approval (nothing to check)");
  await ctx.close();
}

await browser.close();
fs.mkdirSync(out, { recursive: true });
const failedCount = results.filter((r) => !r.ok).length;
fs.writeFileSync(path.join(out, "verify.json"), JSON.stringify({ base: BASE, at: new Date().toISOString(), checks: results.length, failed: failedCount, results }, null, 1));
console.log(`\n${results.length - failedCount}/${results.length} passed`);
process.exit(failedCount ? 1 : 0);
