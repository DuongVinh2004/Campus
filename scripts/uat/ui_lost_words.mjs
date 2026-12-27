// Words typed on one part of a page, then another part of the same page takes its place: a tab that is a button, a filter, a term, the same form
// for another row. Nothing may be lost without a question. Every page of every role is walked, every form that a button opens is found by
// pressing the buttons, and no write leaves the browser. Usage: node scripts/uat/ui_lost_words.mjs <outdir> [user,user]
import fs from "node:fs"; import path from "node:path"; import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const base = process.env.UAT_BASE || "http://127.0.0.1:8015", out = process.argv[2] || "var/e2e/lost-words"; fs.mkdirSync(out, { recursive: true });
const local = "infra/local", found = new Map();
for (const d of fs.readdirSync(local)) { if (d !== "knowledge-platform-20261023" && !d.startsWith("learning-materials-")) continue;
  for (const n of fs.readdirSync(path.join(local, d))) if (n.endsWith("credentials.json")) { const j = JSON.parse(fs.readFileSync(path.join(local, d, n), "utf8")); for (const a of j.accounts || [j]) if (a.username) found.set(a.username, a.password); } }
const PAGES = process.env.UAT_PAGES?.split(","); // only these, to look at one of them again
const users = (process.argv[3] || "sv.demo10,gv.demo05,gv.demo01,nv.demo02,qldt.demo01,bgh.demo01,ctv.demo01,learning-admin,knowledge-owner").split(",");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const WORDS = "Chữ đang gõ dở ở đây", results = { all: [], push(r) { this.all.push(r); if (!r.ok) console.log(`LOI ${r.how ?? ""} ${r.what}`); } }, SKIP = /Đăng xuất|Tải lại|^In |Tải tệp|Tải xuống|giọng nói|Chụp|Giao diện|Đính kèm/i;
// UAT_EVERY: not only what shows another part, but every button outside the form; previews and checks are let through, nothing is saved by them.
const EVERY = !!process.env.UAT_EVERY, HARMLESS = /(\/validate|[:/-]preview|\/previews|:check|:from-text)$/, LEAVE = /^(Đóng|Hủy|Thôi)$|Đăng xuất|^In |Tải tệp|Tải xuống|giọng nói|Chụp|Giao diện|Đính kèm/i;
// Parts that no link leads to.
const TABS = { qldt: ["year", "catalog", "sections", "timetable", "exams", "rounds", "queues", "publish"].map(tab => `/training?tab=${tab}`), "learning-admin": ["log", "accounts", "records", "privacy", "system"].map(tab => `/admin?tab=${tab}`) };
const flat = text => text.replace(/\s+/g, " ").trim().slice(0, 70);

async function walk(user) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 950 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
  const signed = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: found.get(user) } });
  if (signed.status() !== 200) { results.push({ ok: false, what: `${user} sign in ${signed.status()}` }); return; }
  await ctx.route("**/v1/**", route => ["GET", "HEAD"].includes(route.request().method()) || (EVERY && HARMLESS.test(new URL(route.request().url()).pathname)) ? route.continue() : route.abort());
  const page = await ctx.newPage(); let native = 0; page.on("dialog", dialog => { native++; void dialog.accept().catch(() => {}); }); // the browser's own question, at a link that loads a page anew
  const quiet = async (ms = 250) => { await page.waitForTimeout(ms); await page.waitForLoadState("networkidle", { timeout: 2500 }).catch(() => {}); };
  const unfold = () => page.locator("main details:not([open])").evaluateAll(list => list.forEach(d => { d.open = true; })).catch(() => {});
  const open = async where => { await page.goto(base + where, { waitUntil: "domcontentloaded" }).catch(() => {}); await page.locator("main").first().waitFor({ timeout: 15000 }).catch(() => {}); await quiet(300);
    await unfold(); };
  const BOX = "main :is(textarea, " + [200, 300, 500, 1000, 2000].map(n => `input[maxlength="${n}"]`).join(", ") + "):not([name=q])"; // a line for a sentence counts as well
  const boxes = () => page.locator(BOX).and(page.locator(":visible:enabled"));
  const buttons = () => page.locator("main button:visible:enabled").evaluateAll(list => list.map((b, at) => ({ at, name: (b.innerText || b.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim(), submit: b.type === "submit" })));
  const lecture = async was => { if (!new URL(was).searchParams.has("version_id")) return false; await page.locator("main button:visible").filter({ hasText: /^\s*(Đọc|Mở|Học) / }).first().click({ timeout: 2500 }).catch(() => {}); await quiet(700); await unfold(); return true; }; // the lecture that was open
  const asked = () => page.getByRole("dialog").getByRole("button", { name: "Ở lại" });
  const NOW = "main [aria-selected=true], main [aria-pressed=true], main [aria-current]"; let shown = []; // the names of the parts that are open: a list that was away is drawn anew
  const openNames = () => page.locator(NOW).evaluateAll(list => list.map(b => b.innerText.trim()).filter(Boolean)).catch(() => []);
  const byName = async there => { for (const name of [...shown].reverse()) { if (await page.locator("main button, main [role=tab]").evaluateAll((list, text) => { const b = list.find(x => x.offsetParent && x.innerText.trim() === text); b?.click(); return !!b; }, name).catch(() => false)) { await quiet(700); await unfold(); if (await there()) return true; } } return false; };

  const seen = new Set(), queue = PAGES ? [...PAGES] : ["/", ...(TABS[user.split(".")[0]] ?? [])]; let forms = 0, tries = 0;
  const links = () => page.locator("a[href^='/']").evaluateAll(list => list.map(a => a.getAttribute("href")));
  while (queue.length && seen.size < 60) {
    const where = queue.shift(), kind = where.replace(/[0-9a-f-]{20,}|=[A-Z0-9][\w.-]*\d[\w.-]*/g, "#"); if (seen.has(kind) || /logout|\/login|^\/(api|v1)\//.test(where)) continue; seen.add(kind);
    await open(where); if (PAGES) await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {}); for (const next of await links()) if (!PAGES && next && !next.includes("#")) queue.push(next);
    // The forms of this page: the one on show, and those a button opens.
    const ways = []; for (let at = 0; at < Math.min(await boxes().count(), 4); at++) ways.push(at);
    const names = new Map(); for (const b of await buttons()) if (b.name && !b.submit && !SKIP.test(b.name) && !names.has(b.name.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#"))) names.set(b.name.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#"), b.name);
    const had = await boxes().count();
    for (const name of [...names.values()].slice(0, 16)) {
      const button = page.locator("main").getByRole("button", { name, exact: true }).first(), url = page.url();
      if (!(await button.isVisible().catch(() => false))) continue;
      await button.click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(220);
      const modal = await page.locator("[role=dialog]:visible, [role=alertdialog]:visible").count();
      if (!modal && page.url() === url && await boxes().count() > had) ways.push(name);
      const to = new URL(page.url()); if (page.url() !== url && to.pathname === new URL(url).pathname) queue.unshift(to.pathname + to.search); // what a button puts in the place of this page, no link leads to it
      if (modal || page.url() !== url || await boxes().count() !== had) await open(where);
    }
    for (const way of ways) {
      forms++; const start = async () => { await open(where); if (typeof way === "string") { await page.locator("main").getByRole("button", { name: way, exact: true }).first().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(250); } };
      const type = async () => { const all = await boxes().count(); if (!all) return false; const box = boxes().nth(typeof way === "string" ? all - 1 : Math.min(way, all - 1)); await box.click({ timeout: 2500 }).catch(() => {}); await page.keyboard.type(WORDS); await page.waitForTimeout(120); return there(); }; // a box under another layer takes no words
      const there = async () => (await page.locator(BOX).evaluateAll(list => list.filter(b => b.offsetParent).map(b => b.value))).some(value => value.includes(WORDS));
      // Everything that may put another part in the place of this one: not the buttons of the form itself.
      await start(); if (!(await type())) continue;
      const turns = await page.evaluate(({ every, leave }) => { const box = document.activeElement, form = box.closest("form, .campus-entry-form") ?? box.parentElement, list = [], main = document.querySelector("main"), row = box.closest("li"); let n = 0;
        for (const el of main.querySelectorAll("button, select, a[href], input[type=search]")) { el.dataset.at = String(n); const at = n++; if (!el.offsetParent || el.disabled || form.contains(el)) continue;
          const text = (el.innerText || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
          if (el.tagName === "INPUT") { list.push({ at, tag: "search", text: el.getAttribute("aria-label") || el.placeholder || "ô tìm" }); continue; }
          if (el.tagName === "SELECT") { if (el.options.length > 1) list.push({ at, tag: "select", text: el.getAttribute("aria-label") || el.closest("label")?.innerText.split("\n")[0] || "?" }); continue; }
          if (el.tagName === "A") { const to = new URL(el.href); if (to.pathname !== location.pathname) continue; }
          else if (every) { if (el.type === "submit" || new RegExp(leave, "i").test(text)) continue; }
          else if (!(el.matches("[role=tab], [aria-pressed], [aria-current], [aria-expanded=false], nav button") || (row && !row.contains(el) && el.closest("li")))) continue;
          if (el.matches("[aria-selected=true], [aria-pressed=true], [aria-current=page]")) continue;
          list.push({ at, tag: el.tagName, text }); }
        const names = new Set(); return list.filter(x => { const key = x.tag + x.text.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#"); if (names.has(key)) return false; names.add(key); return true; }).slice(0, every ? 30 : 14); }, { every: EVERY, leave: LEAVE.source });
      shown = await openNames(); let fresh = true; const hides = []; // the parts that hide the words and give them back
      for (const turn of turns) {
        if (!fresh) { await start(); if (!(await type())) break; }
        const said = native, url = page.url(), was = await page.locator("main [aria-selected=true], main [aria-pressed=true], main [aria-current]").evaluateAll(list => list.map((b, n) => { b.dataset.was = n; return n; })).catch(() => []); // the parts that are open now
        let chose = null; tries++; const target = turn.tag === "select" ? page.locator("main select:visible").filter({ has: page.locator("option") }) : page.locator("main input[type=search]:visible");
        const exact = fresh ? page.locator(`main [data-at="${turn.at}"]`) : null, el = exact && await exact.count() ? exact.first() : null;
        if (turn.tag === "select") { const box = el ?? target.first(); const other = await box.evaluate(s => [...s.options].find(o => !o.disabled && o.value !== s.value)?.value).catch(() => undefined); if (other === undefined) continue; chose = await box.evaluate(s => ({ at: [...document.querySelectorAll("main select")].filter(x => x.offsetParent).indexOf(s), value: s.value })); await box.selectOption(other, { timeout: 2500 }).catch(() => {}); }
        else if (turn.tag === "search") { await (el ?? target.first()).fill("zzz", { timeout: 2500 }).catch(() => {}); await page.waitForTimeout(500); }
        else await (el ?? page.locator("main").getByRole(turn.tag === "A" ? "link" : "button", { name: turn.text, exact: true }).or(page.locator("main").getByRole("tab", { name: turn.text, exact: true })).first()).click({ timeout: 2500 }).catch(() => {});
        await quiet(350);
        const what = `${user} ${where} | ${typeof way === "string" ? way : `ô có sẵn ${way + 1}`} → ${turn.tag === "select" ? "ô chọn " : turn.tag === "search" ? "ô tìm " : ""}${flat(turn.text)}`;
        if (native > said) { results.push({ ok: true, how: "asked", what }); fresh = false; continue; }
        if (await asked().count()) { results.push({ ok: true, how: "asked", what }); await asked().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(250); if (!(await there())) { results.push({ ok: false, what: what + " | Ở lại mà chữ mất" }); } fresh = await there(); continue; }
        if (await there()) { results.push({ ok: true, how: "still there", what }); fresh = page.url() === base + where && fresh; if (await page.getByRole("dialog").count()) fresh = false; continue; }
        // Gone from view: does it come back with the part it was on?
        fresh = false; if (new URL(page.url()).pathname !== new URL(url).pathname) { await page.goBack({ timeout: 3000 }).catch(() => {}); await quiet(300); }
        if (turn.tag === "search") { await page.locator("main input[type=search]:visible").first().fill("", { timeout: 2500 }).catch(() => {}); await quiet(700); }
        if (chose) { await page.locator("main select:visible").nth(chose.at).selectOption(chose.value, { timeout: 2500 }).catch(() => {}); await quiet(700); } // chosen back
        let back = await there(); for (const n of back ? [] : [...was].reverse()) { /* the nearest part first */ await page.locator(`main [data-was="${n}"]`).first().click({ timeout: 1500 }).catch(() => {}); await quiet(250); if ((back = await there())) break; }
        if (!back && typeof way === "string") { await page.locator("main").getByRole("button", { name: way, exact: true }).first().click({ timeout: 1500 }).catch(() => {}); await page.waitForTimeout(250); back = await there(); }
        if (!back) back = await byName(there);
        if (!back) await lecture(url);
        for (let i = 0; i < 8 && !back; i++) { await unfold(); await page.waitForTimeout(500); back = await there(); } // folded again, or still being fetched
        results.push({ ok: back, how: back ? "comes back" : "LOST", what }); if (back && turn.tag === "BUTTON" && new URL(page.url()).pathname === new URL(url).pathname) hides.push(turn);
      }
      // Two steps: the words are kept while another part is on show, and a button over there may still put something in their place.
      for (const turn of hides.slice(0, 5)) {
        const name = text => text.replace(/[A-Z]{2}[\w-]*\d[\w-]*|\d+/g, "#"), tab = () => page.locator("main").getByRole("tab", { name: turn.text, exact: true }).or(page.locator("main").getByRole("button", { name: turn.text, exact: true })).first();
        let ready = false, second; const done = new Set();
        const reach = async () => { await start(); if (!(await type())) return false; second = await page.locator("main [aria-selected=true], main [aria-pressed=true], main [aria-current]").evaluateAll(list => list.map((b, n) => { b.dataset.was = n; return n; })); await tab().click({ timeout: 2500 }).catch(() => {}); await quiet(500); return !(await there()); };
        for (let n = 0; n < 6; n++) {
          if (!ready && !(ready = await reach())) break;
          const next = (await buttons()).find(b => b.name && !b.submit && !SKIP.test(b.name) && b.name !== turn.text && !done.has(name(b.name))); if (!next) break; done.add(name(next.name)); tries++;
          const said = native, button = page.locator("main button:visible:enabled").nth(next.at); if (await button.evaluate(b => b.matches("[role=tab], [aria-pressed], nav button")).catch(() => true)) continue;
          await button.click({ timeout: 2500 }).catch(() => {}); await quiet(400); const what = `${user} ${where} | ${typeof way === "string" ? way : `ô có sẵn ${way + 1}`} → ${flat(turn.text)} → ${flat(next.name)}`;
          if (native > said) { results.push({ ok: true, how: "asked", what }); ready = false; continue; }
          const question = await asked().count() > 0; if (question) { await asked().click({ timeout: 2500 }).catch(() => {}); await page.waitForTimeout(250); }
          else if (await page.getByRole("dialog").count()) { await page.keyboard.press("Escape"); await page.waitForTimeout(300); }
          let back = await there(); for (const n of back ? [] : [...second].reverse()) { await page.locator(`main [data-was="${n}"]`).first().click({ timeout: 1500 }).catch(() => {}); await quiet(300); if ((back = await there())) break; }
          if (!back && typeof way === "string") { await page.locator("main").getByRole("button", { name: way, exact: true }).first().click({ timeout: 1500 }).catch(() => {}); await page.waitForTimeout(250); back = await there(); }
          if (!back) back = await byName(there);
          if (!back && await lecture(base + where)) for (let i = 0; i < 8 && !(back = await there()); i++) { await unfold(); await page.waitForTimeout(500); } // the lecture is being fetched
          results.push({ ok: back, how: !back ? "LOST" : question ? "asked" : "comes back", what }); ready = back; if (back) { await tab().click({ timeout: 2500 }).catch(() => {}); await quiet(300); ready = !(await there()); }
        }
      }
    }
  }
  if (PAGES && !forms) results.push({ ok: false, what: `${user} ${PAGES.join(" ")} | không thấy biểu mẫu nào` }); // a page that was too slow is not a page without forms
  console.log(`${user}: ${seen.size} trang, ${forms} biểu mẫu, ${tries} lần đổi phần`); await ctx.close();
}
const line = [...users]; await Promise.all(Array.from({ length: Number(process.env.UAT_TOGETHER || 3) }, async () => { while (line.length) { const user = line.shift(); await walk(user).catch(error => results.push({ ok: false, what: `${user} ${String(error).split("\n")[0]}` })); } }));
await browser.close(); fs.writeFileSync(path.join(out, "results.json"), JSON.stringify(results.all, null, 1));
const count = how => results.all.filter(r => r.ok && r.how === how).length; console.log(`hỏi ${count("asked")}, còn nguyên ${count("still there")}, trở lại ${count("comes back")}, lỗi ${results.all.filter(r => !r.ok).length}`);
