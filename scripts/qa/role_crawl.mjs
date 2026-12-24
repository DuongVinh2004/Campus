// Every page, every button, every word, role by role, on the local runtime (default http://127.0.0.1:8015).
//
//   node scripts/qa/role_crawl.mjs look  <out-dir> <role,role|all> [page,page]   open every page, record text, controls, layout, errors
//   node scripts/qa/role_crawl.mjs press <out-dir> <role,role|all> [page,page]   press every button once and record what it did
//
// look:  desktop 1360, phone 375, and dark desktop; prints one line per page that has something to judge, writes <role>.json and texts/.
// press: the page is opened again whenever a press changed it, so each button is pressed from the page's first state. A press that
//        changes nothing is reported as "dead". The second step (the confirm card) is never pressed: that is a person's or a flow's job.
// Passwords are read from the local credential files and never printed. env: BASE, CHROMIUM_PATH, CONTEXTS (parallel roles, default 3).
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const base = process.env.BASE || "http://127.0.0.1:8015";
if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(base)) throw new Error("local runtime only");
const [mode, out, roleArg = "all", pageArg = ""] = process.argv.slice(2);
if (!["look", "press"].includes(mode) || !out) throw new Error("usage: role_crawl.mjs look|press <out-dir> <roles|all> [pages]");

const ROLES = {
  student: "sv.demo01", lecturer: "gv.demo07", teacher: "gv.demo01", head: "gv.demo08", officer: "nv.demo01",
  contributor: "ctv.demo01", kadmin: "knowledge-owner", sysadmin: "learning-admin", training: "qldt.demo01", board: "bgh.demo01", guest: "",
};
const PAGES = ["chat", "services", "services/procedures", "tickets", "schedule", "registration", "rooms", "notifications", "announcements",
  "announcements/manage", "policy/simulator", "privacy", "help", "learning", "memory", "staff", "admin", "admin/features", "training",
  "training/approvals", "training/assignments", "knowledge", "knowledge/documents", "knowledge/sources", "knowledge/freshness",
  "knowledge/quality", "knowledge/crawl", "knowledge/policy-rules", "knowledge/policy-graph", "knowledge/policy-impact", "offline", "login",
  "khong-co-trang-nay"];
const LOGOUT = /đăng xuất|sign out|log out/i;

function accounts() {
  const local = path.join(root, "infra/local");
  const files = [];
  for (const dir of fs.readdirSync(local)) {
    if (dir !== "knowledge-platform-20261023" && !dir.startsWith("learning-materials-")) continue;
    for (const name of fs.readdirSync(path.join(local, dir))) if (name.endsWith("credentials.json")) files.push(path.join(local, dir, name));
  }
  const found = new Map();
  for (const file of files) {
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    for (const a of data.accounts || [data]) if (a.username) found.set(a.username, a.password);
  }
  return found;
}

const passwords = accounts();
const roles = (roleArg === "all" ? Object.keys(ROLES).filter((r) => r === "guest" || ROLES[r]) : roleArg.split(","));
const pages = pageArg ? pageArg.split(",").map((p) => p.replace(/^\/+/, "")) : PAGES;
fs.mkdirSync(path.join(out, "texts"), { recursive: true });
fs.mkdirSync(path.join(out, "shots"), { recursive: true });

async function signIn(ctx, role) {
  if (role === "guest") return 0;
  const username = ROLES[role] || role;
  const r = await ctx.request.post(base + "/v1/knowledge/platform/session", {
    data: { username, password: passwords.get(username) }, headers: { Origin: base } });
  return r.status();
}

// Runs in the page: everything a reviewer would otherwise have to look for by eye.
function inspect() {
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    // The inside of a closed <details> still has a size, and its colours stop halfway when the theme changes; nobody sees it.
    return el.checkVisibility() && r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0.05; };
  const nameOf = (el) => {
    const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)?.innerText || "").join(" ");
    const label = el.labels ? [...el.labels].map((l) => l.innerText || l.textContent).join(" ") : "";
    const alt = [...el.querySelectorAll("img[alt],svg[aria-label],svg title")].map((i) => i.getAttribute("alt") || i.getAttribute("aria-label") || i.textContent).join(" ");
    return (el.getAttribute("aria-label") || by.trim() || label.trim() || el.innerText || alt || el.textContent || el.getAttribute("title") || "").trim().replace(/\s+/g, " ").slice(0, 90);
  };
  const lum = (c) => { const f = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const canvas = document.createElement("canvas"); canvas.width = canvas.height = 1;
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  const rgb = (css) => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = css; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const under = (el) => { for (let n = el; n; n = n.parentElement) { const s = getComputedStyle(n); if (s.backgroundImage !== "none") return null;
    const c = rgb(s.backgroundColor); if (c[3] > 0.95) return c; if (c[3] > 0.02) return null; } return [255, 255, 255, 1]; };
  const text = document.body.innerText;
  const controls = [...document.querySelectorAll("button,a[href],input:not([type=hidden]),select,textarea,[role=button],[role=tab],[role=switch],summary")]
    .filter(visible).map((el) => { const r = el.getBoundingClientRect();
      return { tag: el.tagName.toLowerCase(), name: nameOf(el), href: el.getAttribute("href") || undefined, w: Math.round(r.width), h: Math.round(r.height),
        disabled: el.disabled || el.getAttribute("aria-disabled") === "true" || undefined, inline: getComputedStyle(el).display === "inline" || undefined }; });
  const contrast = [], cut = [], tiny = new Set();
  for (const el of document.querySelectorAll("body *")) {
    const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
    if (!own || !visible(el) || el.closest("[aria-hidden=true],script,style,noscript")) continue;
    const s = getComputedStyle(el), size = parseFloat(s.fontSize);
    if (size < 12) tiny.add(`${size}px ${own.slice(0, 40)}`);
    if (el.scrollWidth > el.clientWidth + 2 && s.overflowX === "hidden" && s.textOverflow !== "ellipsis" && el.clientWidth > 1) cut.push(own.slice(0, 60));
    const bg = under(el), fg = rgb(s.color), box = el.getBoundingClientRect();
    if (bg && box.width > 1 && box.height > 1 && fg[3] > 0.98 && !el.closest("[disabled],[aria-disabled=true]")) {
      const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x), ratio = (a + 0.05) / (b + 0.05);
      const need = size >= 24 || (size >= 18.6 && Number(s.fontWeight) >= 700) ? 3 : 4.5;
      if (ratio < need - 0.05) contrast.push(`${ratio.toFixed(2)} ${own.slice(0, 40)}`);
    }
  }
  const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
  const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  const heads = [...document.querySelectorAll("h1,h2,h3,h4")].filter(visible).map((h) => h.tagName + " " + h.innerText.trim().slice(0, 80));
  const uniq = (pattern) => [...new Set(text.match(pattern) || [])].slice(0, 20);
  return { url: location.pathname + location.search, title: document.title, lang: document.documentElement.lang, heads, text, controls,
    unnamed: controls.filter((c) => !c.name).map((c) => c.tag), small: controls.filter((c) => !c.inline && c.w > 1 && (c.w < 24 || c.h < 24)).map((c) => `${c.w}x${c.h} ${c.name}`),
    h1: heads.filter((h) => h.startsWith("H1")).length, overflow: wide > 1 ? wide : 0, contrast: [...new Set(contrast)].slice(0, 12), cut: [...new Set(cut)].slice(0, 8),
    tiny: [...tiny].slice(0, 6), dupIds: [...new Set(ids.filter((v, i) => ids.indexOf(v) !== i))].slice(0, 6),
    codes: uniq(/\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b/g), junk: uniq(/\b(undefined|null|NaN|Invalid Date)\b|\[object Object\]/g),
    english: uniq(/\b(Loading|Error|Submit|Cancel|Save|Delete|Search|Close|Back|Next|Previous|Failed|Unknown|Not found|Retry|Pending|Active|Draft|Approved|Rejected|Upload|Download|Settings|Status)\b/g),
    noAlt: [...document.querySelectorAll("img:not([alt])")].length, alerts: [...document.querySelectorAll("[role=alert]")].filter(visible).map((a) => a.innerText.trim().slice(0, 200)).filter(Boolean) };
}

function listen(page) {
  const log = { console: [], failed: [], writes: [] };
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.console.push(m.text().slice(0, 240)); });
  page.on("pageerror", (e) => log.console.push("pageerror " + String(e).slice(0, 240)));
  page.on("response", (r) => { if (r.status() >= 400 && r.url().startsWith(base)) log.failed.push(`${r.status()} ${r.request().method()} ${r.url().replace(base, "").slice(0, 120)}`); });
  page.on("request", (r) => { if (r.method() !== "GET" && r.url().startsWith(base)) log.writes.push(`${r.method()} ${r.url().replace(base, "").slice(0, 120)}`); });
  page.on("dialog", (d) => { log.console.push("native dialog: " + d.message().slice(0, 120)); d.dismiss().catch(() => {}); });
  return log;
}

async function open(page, where) {
  await page.goto(`${base}/${where}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForLoadState("networkidle", { timeout: 6000 }).catch(() => {});
  await page.waitForTimeout(350);
}

// The account limit answers 429: wait for the window to pass and open the page again, so a limit is never reported as a fault.
async function settle(page, log, where) {
  for (let i = 0; i < 4; i++) {
    log.console.length = log.failed.length = log.writes.length = 0;
    await open(page, where);
    if (!log.failed.some((f) => f.startsWith("429"))) return i;
    await page.waitForTimeout(20000);
  }
  return 4;
}

async function look(ctx, role) {
  const report = [];
  const page = await ctx.newPage(), log = listen(page);
  for (const where of pages) {
    const item = { page: where, views: {} };
    try {
      await page.setViewportSize({ width: 1360, height: 900 });
      await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
      item.limited = await settle(page, log, where) || undefined;
      const desk = await page.evaluate(inspect);
      fs.writeFileSync(path.join(out, "texts", `${role}__${where.replaceAll("/", "_")}.txt`), desk.text);
      await page.screenshot({ path: path.join(out, "shots", `${role}__${where.replaceAll("/", "_")}__desk.png`), fullPage: true });
      item.console = [...log.console]; item.failed = [...log.failed];
      item.views.desk = desk;
      await page.setViewportSize({ width: 375, height: 812 });
      await page.waitForTimeout(300);
      item.views.phone = await page.evaluate(inspect);
      await page.screenshot({ path: path.join(out, "shots", `${role}__${where.replaceAll("/", "_")}__phone.png`), fullPage: true });
      await page.setViewportSize({ width: 1360, height: 900 });
      await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
      await page.waitForTimeout(600); // colours fade from one theme to the other; measured earlier they are in between
      item.views.dark = await page.evaluate(inspect);
      if (item.views.dark.contrast.length) { // on a busy machine the fade takes longer; a real fault is still there afterwards
        await page.waitForTimeout(2500);
        item.views.dark = await page.evaluate(inspect);
      }
    } catch (e) { item.error = String(e).slice(0, 300); }
    report.push(item);
    const v = item.views, pick = (view, keys) => view && Object.fromEntries(keys.map((k) => [k, view[k]]).filter(([, x]) => (Array.isArray(x) ? x.length : x)));
    const line = { role, page: where, to: v.desk && v.desk.url !== "/" + where ? v.desk.url : undefined, n: v.desk?.controls.length, h1: v.desk?.h1 === 1 ? undefined : v.desk?.h1,
      error: item.error, limited: item.limited, console: item.console?.length ? item.console.slice(0, 3) : undefined, failed: item.failed?.length ? [...new Set(item.failed)].slice(0, 4) : undefined,
      ...pick(v.desk, ["alerts", "unnamed", "small", "overflow", "contrast", "cut", "tiny", "dupIds", "codes", "junk", "english", "noAlt"]),
      phone: pick(v.phone, ["unnamed", "small", "overflow", "cut"]), dark: pick(v.dark, ["contrast"]) };
    for (const k of ["phone", "dark"]) if (line[k] && !Object.keys(line[k]).length) delete line[k];
    lines.push(line);
  }
  fs.writeFileSync(path.join(out, `${role}.json`), JSON.stringify(report));
}

const PRESSABLE = "button,[role=button],[role=tab],[role=switch],summary";
async function press(ctx, role) {
  const report = [], page = await ctx.newPage(), log = listen(page);
  const seen = new Set();
  // Everything a press can visibly change; the clock and other moving text are left out by comparing without digits.
  const state = () => page.evaluate(() => {
    const flags = [...document.querySelectorAll("[aria-expanded],[aria-selected],[aria-pressed],[aria-checked],[aria-current],[open],[data-state]")]
      .map((e) => [e.getAttribute("aria-expanded"), e.getAttribute("aria-selected"), e.getAttribute("aria-pressed"), e.getAttribute("aria-checked"), e.getAttribute("aria-current"), e.hasAttribute("open"), e.getAttribute("data-state")].join()).join("|");
    const fields = [...document.querySelectorAll("input,textarea,select")].map((e) => (e.type === "checkbox" || e.type === "radio" ? e.checked : e.value)).join("|");
    return [location.href, document.documentElement.className, document.documentElement.getAttribute("data-theme"), document.documentElement.lang, document.activeElement?.tagName + (document.activeElement?.id || ""), document.querySelectorAll("*").length, flags, fields, document.body.innerText.replace(/\d+/g, "#")].join("\u0001");
  });
  const handles = () => page.locator(PRESSABLE).filter({ visible: true });
  const label = (h) => h.evaluate((el) => (el.getAttribute("aria-label") || el.innerText || el.getAttribute("title") || "").trim().replace(/\s+/g, " ").slice(0, 80));
  for (const where of pages) {
    try {
      await settle(page, log, where);
      if (new URL(page.url()).pathname !== "/" + where) { report.push({ page: where, redirected: new URL(page.url()).pathname }); continue; }
      const total = await handles().count();
      const done = new Map();
      for (let i = 0; i < Math.min(total, 80); i++) {
        const h = handles().nth(i);
        if (!(await h.count())) break;
        const name = await label(h).catch(() => "?");
        const inShell = await h.evaluate((el) => !el.closest("main")).catch(() => false);
        const kind = name.replace(/\d+/g, "#");
        // Rows of the same list carry the same button: three of a kind are enough. The frame around the page is pressed once per role.
        if ((done.get(kind) || 0) >= 3 || (inShell && seen.has(kind)) || LOGOUT.test(name)) continue;
        done.set(kind, (done.get(kind) || 0) + 1);
        if (inShell) seen.add(kind);
        if (await h.isDisabled().catch(() => true)) { report.push({ page: where, name, disabled: true }); continue; }
        log.console.length = log.failed.length = log.writes.length = 0;
        const before = await state();
        let error;
        await h.click({ timeout: 2500 }).catch((e) => { error = String(e).split("\n")[0].slice(0, 160); });
        await page.waitForTimeout(250);
        let after = await state();
        if (after === before) { await page.waitForTimeout(900); after = await state(); }
        const dialog = await page.evaluate(() => { const d = [...document.querySelectorAll("[role=dialog],[role=alertdialog],dialog[open]")].at(-1); return d ? { text: d.innerText.replace(/\s+/g, " ").slice(0, 260), named: !!(d.getAttribute("aria-label") || d.getAttribute("aria-labelledby")), focusIn: d.contains(document.activeElement) } : null; });
        const limited = log.failed.some((f) => f.startsWith("429"));
        const item = { page: where, name, dead: after === before && !log.writes.length && !error || undefined, error, dialog: dialog || undefined, went: new URL(page.url()).pathname !== "/" + where ? page.url().replace(base, "") : undefined,
          writes: log.writes.length ? [...log.writes] : undefined, failed: log.failed.length ? [...log.failed] : undefined, console: log.console.length ? [...log.console] : undefined };
        if (dialog) {
          await page.keyboard.press("Escape"); await page.waitForTimeout(200);
          if (await page.evaluate(() => !!document.querySelector("[role=dialog],[role=alertdialog],dialog[open]"))) item.escapeKeepsDialog = true;
        }
        report.push(item);
        if (after !== before || error) { if (limited) await page.waitForTimeout(20000); await settle(page, log, where); }
      }
    } catch (e) { report.push({ page: where, error: String(e).slice(0, 300) }); }
  }
  fs.writeFileSync(path.join(out, `press-${role}.json`), JSON.stringify(report, null, 1));
  const odd = report.filter((r) => r.dead || r.error || r.failed || r.console || r.escapeKeepsDialog || (r.dialog && (!r.dialog.named || !r.dialog.focusIn)) || r.writes);
  lines.push({ role, pressed: report.filter((r) => r.name && !r.disabled).length, disabled: report.filter((r) => r.disabled).length, odd: odd.length });
  for (const o of odd) lines.push({ role, ...o, dialog: o.dialog && { ...o.dialog, text: o.dialog.text.slice(0, 80) } });
}

const lines = [];
// The browser build of the pinned Playwright may not be downloaded here; the installed Chrome serves as well.
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : { channel: "chrome" });
const queue = [...roles];
async function lane() {
  for (let role; (role = queue.shift()); ) {
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
    const status = await signIn(ctx, role);
    if (status >= 400) lines.push({ role, signIn: status });
    else await (mode === "look" ? look : press)(ctx, role);
    await ctx.close();
  }
}
await Promise.all(Array.from({ length: Number(process.env.CONTEXTS || 3) }, lane));
await browser.close();
fs.writeFileSync(path.join(out, `summary-${mode}-${roles.length > 3 ? "all" : roles.join("-")}.jsonl`), lines.map((l) => JSON.stringify(l)).join("\n"));
console.log(`${mode}: ${roles.length} roles, ${lines.length} lines in ${out}`);
