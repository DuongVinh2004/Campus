// The first words typed while a page is still busy: a slow computer, answers of the server that come late. In every box of every page of nine
// roles, as soon as the box can be seen, and right after the button that opens it; three seconds later the words must still be there.
// No write leaves the browser. Usage: node scripts/uat/ui_early_words.mjs <outdir> [user1,user2]; UAT_PAGES="/a,/b", UAT_SLOW=8, UAT_TOGETHER=3
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/early-words"; fs.mkdirSync(out, { recursive: true });
const users = (process.argv[3] || "sv.demo22,gv.demo01,gv.demo05,nv.demo02,bgh.demo01,ctv.demo01,learning-admin,qldt.demo01,knowledge-owner").split(",");
const PAGES = process.env.UAT_PAGES?.split(","), SLOW = Number(process.env.UAT_SLOW || 8), local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const TABS = { qldt: ["year", "catalog", "sections", "timetable", "exams", "rounds", "queues", "publish"].map(tab => `/training?tab=${tab}`), "learning-admin": ["log", "accounts", "records", "privacy", "system"].map(tab => `/admin?tab=${tab}`) };
const SKIP = /Đăng xuất|Tải lại|^In |Tải tệp|Tải xuống|giọng nói|Chụp|Giao diện|Đính kèm/i, WORDS = "Chữ gõ sớm", results = [];
const BOX = "main :is(textarea, input:not([type]), input[type=text], input[type=search]):visible:enabled";

async function walk(user) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 950 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
  const signed = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } });
  if (signed.status() !== 200) { results.push({ ok: false, what: `${user} sign in ${signed.status()}` }); return; }
  await ctx.route("**/v1/**", async route => { if (!["GET", "HEAD"].includes(route.request().method())) return route.abort(); await new Promise(go => setTimeout(go, 200 + 900 * Math.random())); await route.continue().catch(() => {}); });
  const page = await ctx.newPage(), cdp = await ctx.newCDPSession(page); page.on("dialog", d => void d.accept().catch(() => {}));
  const slow = rate => cdp.send("Emulation.setCPUThrottlingRate", { rate }), boxes = () => page.locator(BOX);
  const go = where => page.goto(base + where, { waitUntil: "commit" }).catch(() => {});
  const calm = async () => { await page.waitForLoadState("networkidle", { timeout: 6000 }).catch(() => {}); await page.waitForTimeout(400); };
  const kept = words => page.locator("main :is(textarea, input)").evaluateAll((list, words) => list.some(b => b.value.includes(words)), words).catch(() => false);
  const seen = new Set(), queue = PAGES ? [...PAGES] : ["/", ...(TABS[user.split(".")[0]] ?? [])]; let typed = 0;
  /** Types at once, then waits for everything that was still on its way. */
  const early = async (what, first) => {
    await first.evaluate(b => { b.dataset.early = ""; }).catch(() => {}); const box = page.locator("[data-early]"); // the page is still being drawn: the same box from here on, not the same place
    const about = await box.evaluate(b => (b.getAttribute("aria-label") || b.closest("label")?.innerText || document.querySelector(`label[for="${b.id}"]`)?.innerText || b.placeholder || b.name || b.id).replace(/\s+/g, " ").trim().slice(0, 50)).catch(() => "?");
    await box.click({ timeout: 4000 }).catch(() => {}); if (!(await box.evaluate(b => b === document.activeElement).catch(() => false))) return; // covered, or gone again: nobody could type here
    const number = await box.evaluate(b => /numeric|decimal/.test(b.inputMode)).catch(() => false), words = number ? "7" : WORDS; // a box for a mark takes no letters
    await page.keyboard.type(words); typed++; await page.waitForTimeout(1500); await calm(); const ok = await kept(words);
    results.push({ ok, what: `${user} ${what} | ${about}` }); if (!ok) { console.log("LOI", results.at(-1).what, "|", await page.evaluate(() => `focus: ${document.activeElement?.tagName}#${document.activeElement?.id} | ${[...document.querySelectorAll("main :is(textarea, input)")].map(b => b.value).filter(v => /Chữ|gõ|sớm/.test(v)).join(" ; ")}`).catch(() => "")); await page.screenshot({ path: path.join(out, `loi-${results.length}.png`) }).catch(() => {}); } };
  while (queue.length && seen.size < 60) {
    const where = queue.shift(), kind = where.replace(/[0-9a-f-]{20,}|=[A-Z0-9][\w.-]*\d[\w.-]*/g, "#"); if (seen.has(kind) || /logout|\/login|^\/(api|v1)\//.test(where)) continue; seen.add(kind);
    await slow(1); await go(where); await calm(); if (!PAGES) for (const next of await page.locator("a[href^='/']").evaluateAll(list => list.map(a => a.getAttribute("href"))).catch(() => [])) if (next && !next.includes("#")) queue.push(next);
    const had = await boxes().count(), names = [...new Map((await page.locator("main button:visible:enabled").evaluateAll(list => list.filter(b => b.type !== "submit").map(b => (b.innerText || b.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim()))).filter(n => n && !SKIP.test(n)).map(n => [n.replace(/\d+/g, "#"), n])).values()].slice(0, 14);
    for (let at = 0; at < Math.min(had, 4); at++) { await slow(SLOW); await go(where); const box = boxes().nth(at); await box.waitFor({ timeout: 30000 }).catch(() => {}); if (await box.count()) await early(where, box); }
    for (const name of names) {
      const button = page.locator("main").getByRole("button", { name, exact: true }).first(); await slow(1); await go(where); await calm();
      if (!(await button.isVisible().catch(() => false))) continue; const url = page.url(), before = await boxes().count(); await slow(SLOW);
      await button.click({ timeout: 5000 }).catch(() => {}); let more = 0; for (let i = 0; i < 12 && !more; i++) { await page.waitForTimeout(120); more = Math.max(0, await boxes().count() - before); if (page.url() !== url) more = await boxes().count(); }
      if (more) await early(`${where} → ${name.slice(0, 50)}`, boxes().last()); }
  }
  console.log(`${user}: ${seen.size} trang, ${typed} ô đã gõ`); await ctx.close();
}
const line = [...users]; await Promise.all(Array.from({ length: Number(process.env.UAT_TOGETHER || 3) }, async () => { for (let user; (user = line.shift());) await walk(user).catch(error => { results.push({ ok: false, what: `${user} ${error}` }); console.log("LOI", user, String(error).split("\n")[0]); }); }));
await browser.close(); fs.writeFileSync(path.join(out, "result.json"), JSON.stringify(results, null, 1));
console.log(`${results.filter(r => r.ok).length} ô còn chữ, ${results.filter(r => !r.ok).length} lỗi`); process.exitCode = results.every(r => r.ok) ? 0 : 1;
