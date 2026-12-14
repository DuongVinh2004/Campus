// UI audit crawler for runtime 8015 (local test accounts only): signs in through the API with the role's credentials file
// (never printed), opens every page, and records what a reviewer needs to judge each screen: visible text, headings,
// buttons and links with their state, raw codes or English left in the UI, console errors, failed requests, a screenshot.
// Usage: node scripts/qa/ui_audit_crawl.mjs <out-dir> <role: student|staff|owner> [page,page,...]
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";

const root = "C:/Users/Duong Vinh/Vinh/infra/local/knowledge-platform-20261023/";
const base = "http://127.0.0.1:8015";
const out = process.argv[2] || "infra/local/ui-shots/audit";
const role = process.argv[3] || "student";
const all = "chat,services,services/procedures,tickets,schedule,rooms,notifications,announcements,announcements/manage,policy/simulator,privacy,learning,memory,staff,admin,admin/features,knowledge,knowledge/documents,knowledge/sources,knowledge/freshness,knowledge/quality,knowledge/crawl,knowledge/policy-rules,knowledge/policy-graph,knowledge/policy-impact";
const pages = (process.argv[4] || all).split(",").filter(Boolean).map((p) => "/" + p.replace(/^\/+/, ""));
fs.mkdirSync(out, { recursive: true });

const cred = JSON.parse(fs.readFileSync(root + role + "-credentials.json", "utf8"));
// A newer @playwright/test may expect a browser build not downloaded yet; CHROMIUM_PATH points at an installed one.
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" });
const login = await ctx.request.post(base + "/v1/knowledge/platform/session", {
  data: { username: cred.username, password: cred.password }, headers: { Origin: base },
});
console.log(JSON.stringify({ role, login: login.status() }));
const report = [];
for (const path of pages) {
  const page = await ctx.newPage();
  const consoleErrors = [];
  const failed = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 300)); });
  page.on("pageerror", (e) => consoleErrors.push("pageerror: " + String(e).slice(0, 300)));
  page.on("response", (r) => { if (r.status() >= 400 && r.url().startsWith(base)) failed.push(`${r.status()} ${r.request().method()} ${r.url().replace(base, "")}`); });
  await page.goto(base + path, { waitUntil: "networkidle", timeout: 45000 }).catch((e) => consoleErrors.push("goto: " + String(e).slice(0, 200)));
  await page.waitForTimeout(1200);
  const info = await page.evaluate(() => {
    const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
    const main = document.querySelector("main") || document.body;
    const text = main.innerText;
    const controls = [...main.querySelectorAll("button, a[href], input, select, textarea, [role=button], [role=tab]")].filter(visible).map((el) => {
      const r = el.getBoundingClientRect();
      const labelled = (el.getAttribute("aria-labelledby") || "").split(/\s+/).map((id) => document.getElementById(id)?.innerText || "").join(" ");
      const fromLabel = el.labels ? [...el.labels].map((l) => l.innerText).join(" ") : "";
      const name = (el.getAttribute("aria-label") || labelled.trim() || fromLabel.trim() || el.innerText || el.getAttribute("placeholder") || el.getAttribute("title") || "").trim().replace(/\s+/g, " ").slice(0, 80);
      return { tag: el.tagName.toLowerCase(), type: el.getAttribute("type") || "", name, href: el.getAttribute("href") || undefined,
        disabled: el.disabled || el.getAttribute("aria-disabled") === "true" || undefined, small: (r.width < 24 || r.height < 24) || undefined,
        unlabeled: !name || undefined };
    });
    const codes = [...new Set((text.match(/\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b/g) || []))].slice(0, 30);
    const junk = [...new Set((text.match(/\b(undefined|null|NaN|\[object Object\]|Invalid Date)\b/g) || []))];
    const english = [...new Set((text.match(/\b(Loading|Error|Submit|Cancel|Save|Delete|Search|Close|Back|Next|Previous|Failed|Unknown|Not found|Retry)\b/g) || []))];
    return { title: document.title, url: location.pathname + location.search, headings: [...document.querySelectorAll("h1,h2,h3")].filter(visible).map((h) => h.tagName + " " + h.innerText.trim().slice(0, 90)),
      text: text.slice(0, 6000), controls, codes, junk, english, alerts: [...document.querySelectorAll("[role=alert]")].filter(visible).map((a) => a.innerText.trim().slice(0, 200)) };
  }).catch((e) => ({ error: String(e).slice(0, 300) }));
  const name = path.replace(/\//g, "_");
  await page.screenshot({ path: `${out}/${role}${name}.png`, fullPage: true }).catch(() => {});
  report.push({ path, ...info, consoleErrors, failed });
  await page.close();
}
fs.writeFileSync(`${out}/${role}.json`, JSON.stringify(report, null, 1));
for (const r of report) {
  console.log(JSON.stringify({ path: r.path, url: r.url, h: (r.headings || []).slice(0, 3), alerts: r.alerts, codes: r.codes, junk: r.junk, english: r.english,
    failed: r.failed, console: (r.consoleErrors || []).slice(0, 3), controls: (r.controls || []).length,
    unlabeled: (r.controls || []).filter((c) => c.unlabeled).length, small: (r.controls || []).filter((c) => c.small).map((c) => c.name).slice(0, 5) }));
}
await browser.close();
