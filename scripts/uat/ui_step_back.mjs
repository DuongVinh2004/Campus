// On a phone what is opened from a list often takes the whole screen. The back button of the phone then has to return to that list, not leave the
// page. Every button of every page of every role is pressed; where it puts another screen in the place of the present one, one step back has to
// bring the first one back. A filter, a tab or another week is a part of the same screen, and a first question begins a conversation: neither is
// a thing opened from a list. No write leaves the browser. Usage: node scripts/uat/ui_step_back.mjs <outdir> [user,user]
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/step-back"; fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map(), AT_ONCE = Number(process.env.UAT_TOGETHER || 5), PAGES = process.env.UAT_PAGES?.split(",");
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
const users = (process.argv[3] || "sv.demo10,gv.demo05,gv.demo01,nv.demo02,qldt.demo01,bgh.demo01,ctv.demo01,learning-admin,knowledge-owner").split(",");
const SKIP = /^Tuần (trước|sau)$|^Hôm nay$|Đăng xuất|Tải lại|^In |Tải tệp|Tải xuống|giọng nói|Chụp|Giao diện|Đính kèm/i, results = [];
const TABS = { qldt: ["year", "catalog", "sections", "timetable", "exams", "rounds", "queues", "publish"].map(tab => `/training?tab=${tab}`), "learning-admin": ["log", "accounts", "records", "privacy", "system"].map(tab => `/admin?tab=${tab}`) };
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const same = name => name.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#");

async function walk(user) {
  const ctx = await browser.newContext({ viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
  const signed = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } });
  if (signed.status() !== 200) { results.push({ ok: false, what: `${user} sign in ${signed.status()}` }); return; }
  await ctx.route("**/v1/**", route => ["GET", "HEAD"].includes(route.request().method()) ? route.continue() : route.abort());
  const seen = new Set(), queue = PAGES ? [...PAGES] : ["/", ...(TABS[user.split(".")[0]] ?? [])]; let pressed = 0, replaced = 0;
  const one = async where => {
    const page = await ctx.newPage(); page.on("crash", () => console.log("CRASH", where, page.url())); page.on("dialog", dialog => void dialog.accept().catch(() => {}));
    const quiet = async (ms = 250) => { await page.waitForTimeout(ms); await page.waitForLoadState("networkidle", { timeout: 2500 }).catch(() => {}); };
    // The start page first, so that a step back too far is seen as such.
    const open = async () => { await page.goto(base + "/privacy", { waitUntil: "commit" }).catch(() => {}); await page.goto(base + where, { waitUntil: "domcontentloaded" }).catch(() => {}); await page.locator("main h1, main h2").first().waitFor({ timeout: 15000 }).catch(() => {}); await quiet(300); };
    const lines = () => page.locator("main").first().evaluate(main => [...main.querySelectorAll("h1,h2,h3,p,li,button,label,strong,td,th")].filter(el => el.checkVisibility?.({ checkVisibilityCSS: true }) && el.getBoundingClientRect().width > 2)
      .map(el => el.innerText?.replace(/\s+/g, " ").trim().slice(0, 60)).filter(Boolean)).catch(() => []);
    const kept = (before, after) => { const now = new Set(after), all = [...new Set(before)]; return all.length ? all.filter(x => now.has(x)).length / all.length : 1; };
    try {
      await open(); for (const next of await page.locator("a[href^='/']").evaluateAll(list => list.map(a => a.getAttribute("href")))) if (!PAGES && next && !next.includes("#")) queue.push(next);
      const names = new Map(); for (const b of await page.locator("main button:visible:enabled").evaluateAll(list => list.map(b => ({ name: (b.innerText || b.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim(), submit: b.type === "submit", row: b.closest("li, tr") ? b.className + b.closest("li, tr").className + b.closest("section, table")?.getAttribute("aria-label") : "", back: b.matches(".case-back, .rec-back, .kb-back"), part: !!b.closest(".campus-quick, .campus-segments, [role=tablist], [role=group], nav") })))) {
        const kind = b.row && same(b.name).length > 24 ? b.row : same(b.name).replace(/ của .*/, " của #"); if (b.name && !b.submit && !b.part && !b.back && !SKIP.test(b.name) && !names.has(kind)) names.set(kind, b.name); }
      if (process.env.UAT_TELL) console.log(where, [...names.values()].join(" | ").slice(0, 300));
      for (const name of [...names.values()].slice(0, 22)) {
        const button = page.locator("main").getByRole("button", { name, exact: true }).first(); if (!(await button.isVisible().catch(() => false))) { await open(); if (!(await button.isVisible().catch(() => false))) continue; }
        const url = page.url(), before = await lines(); await button.click({ timeout: 2500 }).catch(() => {}); pressed++; await quiet(350);
        const modal = await page.locator("[role=dialog]:visible, [role=alertdialog]:visible").count(), after = await lines(), pathname = new URL(page.url()).pathname;
        if (!modal && pathname === new URL(url).pathname && kept(before, after) < 0.35) {
          replaced++; await page.goBack({ waitUntil: "commit", timeout: 5000 }).catch(() => {}); await quiet(500);
          const stays = new URL(page.url()).pathname === pathname, again = kept(before, await lines()); const ok = stays && again > 0.6;
          results.push({ ok, what: `${user} ${where} [${name.slice(0, 60)}]`, detail: stays ? `${Math.round(again * 100)}% of the first screen is back` : `left for ${new URL(page.url()).pathname}` });
          console.log(ok ? "DAT" : "LOI", results.at(-1).what, results.at(-1).detail); await open();
        } else if (modal || page.url() !== url || kept(before, after) < 1) await open();
      }
    } catch (error) { results.push({ ok: false, what: `${user} ${where}`, detail: String(error).split("\n")[0] }); console.log("LOI", results.at(-1).what, results.at(-1).detail); }
    finally { await page.close().catch(() => {}); }
  };
  const lane = async () => { while (queue.length && seen.size < 60) { const where = queue.shift(), kind = where.replace(/[0-9a-f-]{20,}|=[A-Z0-9][\w.-]*\d[\w.-]*/g, "#"); if (seen.has(kind) || /^\/chat|logout|\/login|^\/(api|v1)\//.test(where)) continue; seen.add(kind); await one(where); } };
  await lane(); await ctx.close(); console.log(`${user}: ${seen.size} trang, ${pressed} nút, ${replaced} màn thay chỗ`);
}
const waiting = [...users]; await Promise.all(Array.from({ length: AT_ONCE }, async () => { while (waiting.length) await walk(waiting.shift()); }));
fs.writeFileSync(path.join(out, "results.json"), JSON.stringify(results, null, 1)); console.log(`${results.length} màn thay chỗ, ${results.filter(r => !r.ok).length} lỗi`);
await browser.close(); process.exit(results.some(r => !r.ok) ? 1 : 0);
