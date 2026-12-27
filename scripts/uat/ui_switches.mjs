// Every page with its switch off, as the people who use it see it: node scripts/uat/ui_switches.mjs <out-dir> [regexp of switches]
// For each feature that has a page: switch it off on 127.0.0.1:8015, open the page and Today as a student, a lecturer, an officer and the
// administrator, then switch it on again. Off means: no entry in the menu, a page that says so in words, no crash and no other page broken.
import { createRequire } from "node:module";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pick } from "./pick.mjs";

const { chromium } = createRequire(path.resolve("apps/web/package.json"))("@playwright/test");
const [out, which] = process.argv.slice(2), base = "http://127.0.0.1:8015", rows = [];
if (!out) throw new Error("usage: ui_switches.mjs <out-dir> [regexp]");
fs.mkdirSync(out, { recursive: true });
const accounts = new Map(), local = "infra/local";
for (const dir of fs.readdirSync(local)) if (dir === "knowledge-platform-20261023" || dir.startsWith("learning-materials-"))
  for (const file of fs.readdirSync(path.join(local, dir))) if (file.endsWith("credentials.json")) {
    const saved = JSON.parse(fs.readFileSync(path.join(local, dir, file), "utf8"));
    for (const a of saved.accounts || [saved]) if (a.username) accounts.set(a.username, a.password);
  }
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const person = async (user) => {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: "vi-VN" });
  const answer = await ctx.request.post(base + "/v1/knowledge/platform/session", { headers: { Origin: base }, data: { username: user, password: accounts.get(user) } });
  if (!answer.ok()) throw new Error(`${user} cannot sign in: ${answer.status()}`);
  return ctx;
};
const admin = await person("qt.hoctap.demo"), office = await person("qldt.demo01");
const people = { sinhvien: await person("sv.demo02"), giangvien: await person("gv.demo01"), canbo: await person("nv.demo01"), quantri: admin, daotao: office };
const registry = await (await admin.request.get(base + "/v1/admin/features")).json();
const list = registry.items.map((f) => ({ ...f, pages: f.entry_points.pages })).filter((f) => f.pages.length && !f.locked && !f.startup_wired && f.effective_for_all && (!which || pick(which).test(f.key)));
if (!list.length) throw new Error("no switch to try");
const turn = async (key, value) => {
  const { version } = await (await admin.request.get(base + "/v1/features")).json();
  const seen = await admin.request.post(`${base}/v1/admin/features/${key}/preview`, { headers: { Origin: base }, data: { value, reason: "Thử tắt rồi bật lại tính năng trên bản thử", expected_version: version } });
  const body = await seen.json();
  if (!seen.ok()) return `${seen.status()} ${body.detail}`;
  const done = await admin.request.post(base + "/v1/admin/features/confirm", { headers: { Origin: base, "Idempotency-Key": crypto.randomUUID() }, data: { preview_id: body.preview_id, confirmation_token: body.confirmation_token } });
  return done.ok() ? "" : `${done.status()} ${(await done.json()).detail}`;
};
const look = async (who, ctx, where) => {
  const page = await ctx.newPage(), faults = [];
  page.on("pageerror", (e) => faults.push("page error: " + String(e).slice(0, 120)));
  page.on("response", (r) => { if (r.status() >= 500) faults.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  await page.goto(base + "/" + where, { waitUntil: "domcontentloaded" }).catch((e) => faults.push(String(e).slice(0, 90)));
  await page.waitForLoadState("networkidle", { timeout: 6000 }).catch(() => {});
  await page.waitForFunction(() => document.querySelector("nav a[href]") && !document.querySelector("main [aria-busy=true], main .animate-spin"), null, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(400);
  const seen = await page.evaluate(() => ({ at: location.pathname, menu: [...document.querySelectorAll("nav a[href]")].map((a) => a.getAttribute("href").split(/[?#]/)[0]),
    links: [...document.querySelectorAll("main a[href], main form[action], header a[href], header form[action]")].filter((a) => a.getBoundingClientRect().height && !a.matches('[role=search].campus-toolbar-search')).map((a) => (a.getAttribute("href") || a.getAttribute("action")).split(/[?#]/)[0]), main: (document.querySelector("main") || document.body).innerText.replace(/\s+/g, " ").trim(), waiting: document.querySelectorAll("main [aria-busy=true], main .animate-spin").length }));
  const heard = [...faults]; // closing a page breaks off what it was still loading, and that is no fault of the site
  await page.close();
  return { who, where, faults: heard, ...seen };
};
const NEAR = { sinhvien: ["services", "classes", "schedule"], giangvien: ["classes", "schedule"], canbo: ["staff", "help"], quantri: ["admin"], daotao: ["training", "overview", "grades/approvals"] }; // pages that point at others
const before = Object.fromEntries(await Promise.all(Object.entries(people).map(async ([who, ctx]) => [who, (await look(who, ctx, "")).menu])));
for (const feature of list) {
  const refused = await turn(feature.key, false);
  if (refused) { rows.push({ key: feature.key, verdict: "BO QUA", why: refused }); console.log("BO QUA", feature.key, refused); continue; }
  let seen = [];
  try {
    seen = await Promise.all(Object.entries(people).flatMap(([who, ctx]) => [...feature.pages.slice(0, 1), "", ...NEAR[who]].map((where) => look(who, ctx, where))));
  } finally {
    const back = await turn(feature.key, true);
    if (back) { console.log("KHONG BAT LAI DUOC", feature.key, back); process.exitCode = 1; }
  }
  const why = [];
  for (const s of seen) {
    const own = "/" + feature.pages[0];
    if (s.faults.length) why.push(`${s.who} /${s.where}: ${s.faults.join("; ")}`);
    if (s.menu.includes(own)) why.push(`${s.who} /${s.where}: menu vẫn có ${own}`);
    if (s.links.includes(own)) why.push(`${s.who} /${s.where}: còn đường dẫn trong trang tới ${own}`);
    if (s.main.length < 40) why.push(`${s.who} /${s.where}: trang gần như trống (${s.main.length} ký tự)`);
    if (s.waiting) why.push(`${s.who} /${s.where}: vẫn quay`);
    if (/undefined|NaN|\[object|FEATURE_DISABLED/.test(s.main)) why.push(`${s.who} /${s.where}: chữ lạ`);
    if (s.where === "" && before[s.who].filter((h) => h !== own && !s.menu.includes(h)).length > 6) why.push(`${s.who}: menu mất ${before[s.who].filter((h) => h !== own && !s.menu.includes(h))}`);
  }
  rows.push({ key: feature.key, page: feature.pages[0], verdict: why.length ? "XEM" : "DAT", why, said: Object.fromEntries(seen.filter((s) => s.where).map((s) => [s.who, s.main.slice(0, 220)])),
    gone: Object.fromEntries(seen.filter((s) => !s.where).map((s) => [s.who, before[s.who].filter((h) => !s.menu.includes(h))])) });
  console.log(why.length ? "XEM" : "DAT", feature.key, why.slice(0, 4).join(" | "));
}
fs.writeFileSync(path.join(out, "switches.json"), JSON.stringify(rows, null, 1));
await browser.close();
