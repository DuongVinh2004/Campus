// Every page of the deployed copy as a visitor: node scripts/uat/ui_guest.mjs <base> <out-dir>
// Opens each page at desktop, phone and dark desktop size without signing in, and records what a reviewer would look for by eye.
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";
import path from "node:path";

const [base, out] = process.argv.slice(2);
if (!base || !out) throw new Error("usage: ui_guest.mjs <base> <out-dir>");
const PAGES = ["", "login", "chat", "services", "services/procedures", "tickets", "schedule", "registration", "rooms", "classes", "exams", "grades", "grades/approvals", "programme", "student-records", "teaching", "overview", "advising", "account", "notifications", "announcements", "announcements/manage",
  "account", "advising", "announcements", "announcements/manage", "notifications", "overview", "teaching", "policy/simulator", "privacy", "help", "learning", "memory", "staff", "admin", "admin/features", "training", "training/approvals", "training/assignments", "knowledge",
  "knowledge/documents", "knowledge/sources", "knowledge/freshness", "knowledge/quality", "knowledge/crawl", "knowledge/policy-rules", "knowledge/policy-graph",
  "knowledge/policy-impact", "offline", "khong-co-trang-nay"];
const VIEWS = [["may-tinh", 1360, 900, "light"], ["dien-thoai", 375, 812, "light"], ["toi", 1360, 900, "dark"]];
fs.mkdirSync(path.join(out, "anh"), { recursive: true });

const look = () => {
  const visible = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const name = (el) => (el.getAttribute("aria-label") || (el.labels && [...el.labels].map((l) => l.textContent).join(" ")) || el.innerText || el.getAttribute("title") || el.getAttribute("placeholder") || el.textContent
    || [...el.querySelectorAll("img[alt]")].map((i) => i.alt).join(" ")).trim();
  const controls = [...document.querySelectorAll("button,a[href],input:not([type=hidden]),select,textarea")].filter(visible);
  const ids = [...document.querySelectorAll("[id]")].map((e) => e.id), text = document.body.innerText;
  return { at: location.pathname, title: document.title, lang: document.documentElement.lang, h1: [...document.querySelectorAll("h1")].filter(visible).length,
    overflow: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth), unnamed: controls.filter((c) => !name(c)).length,
    small: controls.filter((c) => { const r = c.getBoundingClientRect(); return getComputedStyle(c).display !== "inline" && r.width > 1 && (r.width < 24 || r.height < 24); }).length,
    dup: [...new Set(ids.filter((v, i) => ids.indexOf(v) !== i))].slice(0, 4), junk: (text.match(/\b(undefined|NaN|Invalid Date)\b|\[object Object\]/g) || []).slice(0, 4),
    noAlt: document.querySelectorAll("img:not([alt])").length, chars: text.length, links: [...document.querySelectorAll("a[href^='/']")].map((a) => a.getAttribute("href").split(/[?#]/)[0]) };
};
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const rows = [];
const queue = [...PAGES];
async function worker() {
  const context = await browser.newContext(), page = await context.newPage();
  let log = [];
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.push(m.text().slice(0, 200)); });
  page.on("pageerror", (e) => log.push("pageerror " + String(e).slice(0, 200)));
  page.on("response", (r) => { if (r.status() >= 500 || (r.status() >= 400 && ![401, 403, 404].includes(r.status()))) log.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  for (let where; (where = queue.shift()) !== undefined;) for (const [view, width, height, colorScheme] of VIEWS) {
    log = [];
    try {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      const answer = await page.goto(`${base}/${where}`, { waitUntil: "load", timeout: 30000 });
      await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
      const seen = await page.evaluate(look);
      const timing = await page.evaluate(() => { const n = performance.getEntriesByType("navigation")[0]; return { ttfb: Math.round(n.responseStart), load: Math.round(n.loadEventEnd) }; });
      await page.screenshot({ path: path.join(out, "anh", `khach__${where.replaceAll("/", "_") || "trang-chu"}__${view}.png`) });
      rows.push({ page: "/" + where, view, status: answer.status(), log, ...timing, ...seen });
    } catch (error) { rows.push({ page: "/" + where, view, error: String(error).slice(0, 200), log }); }
  }
  await context.close();
}
await Promise.all([worker(), worker(), worker()]);
await browser.close();
fs.writeFileSync(path.join(out, "guest-ui.json"), JSON.stringify(rows, null, 1));
const bad = rows.filter((r) => r.error || r.log.length || r.overflow > 1 || r.unnamed || r.dup.length || r.junk.length || r.noAlt || r.h1 !== 1 || r.lang !== "vi");
console.log(rows.length, "views;", bad.length, "with something to judge; slowest load", Math.max(...rows.map((r) => r.load || 0)));
for (const r of bad) console.log(JSON.stringify({ ...r, links: undefined, title: undefined }));
