// Browser check of the page policy (Content-Security-Policy) on a running origin:
//   node scripts/qa/page_policy_check.mjs --base http://127.0.0.1:8015 [--pages login,chat,learning]
//   node scripts/qa/page_policy_check.mjs --base http://127.0.0.1:8025 --pages login,learning --reader <bundle>/credentials.json
// 1. every page loads and starts its scripts without one refused resource; 2. what the web uses (blob images and downloads, a
// sandboxed preview, style attributes, the service worker) works; 3. a script written into the page does not run.
// --reader also signs in to an isolated synthetic learning host (learning_features_rehearsal.py) and opens a lecture, which
// needs the PDF worker. Exit code 1 when a check fails.
import fs from "node:fs";
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";

const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : fallback; };
const BASE = arg("--base", "http://127.0.0.1:8015"), READER = arg("--reader", "");
const PAGES = arg("--pages", "login,help,chat,schedule,rooms,registration,announcements,notifications,services,tickets,learning,knowledge,training,staff,admin,privacy,offline").split(",");
const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
let failed = 0;
const check = (ok, message) => { console.log(ok ? "ok  " : "FAIL", message); if (!ok) failed += 1; };

const browser = await chromium.launch(fs.existsSync(CHROME) ? { executablePath: CHROME } : {});
const context = await browser.newContext();
const refused = [];
await context.exposeFunction("__refused", (text) => refused.push(text));
await context.addInitScript(() => document.addEventListener("securitypolicyviolation", (event) =>
  window.__refused(`${event.effectiveDirective} ${event.blockedURI} ${event.sourceFile || ""}:${event.lineNumber}`)));
const page = await context.newPage();
page.setDefaultTimeout(15000);
page.on("console", (message) => { if (/Content Security Policy|Content-Security-Policy/i.test(message.text())) refused.push(message.text().slice(0, 300)); });
const settle = () => page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => {});

for (const name of PAGES) {
  refused.length = 0;
  const response = await page.goto(`${BASE}/${name}`, { waitUntil: "load" });
  await settle();
  const policy = response.headers()["content-security-policy"] || "";
  const started = await page.evaluate(() => Object.keys(document.body.firstElementChild || {}).some((key) => key.startsWith("__react"))
    || [...document.querySelectorAll("body *")].some((node) => Object.keys(node).some((key) => key.startsWith("__react"))));
  check(response.status() === 200 && /script-src 'self' 'sha256-/.test(policy) && !/script-src[^;]*unsafe/.test(policy) && started && refused.length === 0,
    `/${name}: ${response.status()}, scripts ${started ? "started" : "did NOT start"}, refused: ${refused.join(" | ") || "nothing"}`);
}

refused.length = 0;
await page.goto(`${BASE}/login`, { waitUntil: "load" });
await settle();
const uses = await page.evaluate(async () => {
  const result = {};
  const canvas = Object.assign(document.createElement("canvas"), { width: 4, height: 4 });
  const blob = await new Promise((resolve) => canvas.toBlob(resolve));
  const image = Object.assign(new Image(), { src: URL.createObjectURL(blob) });
  result["a blob image"] = await image.decode().then(() => image.naturalWidth === 4, () => false);
  result["reading a blob back"] = await fetch(image.src).then((r) => r.ok, () => false);
  const styled = document.body.appendChild(document.createElement("div"));
  styled.setAttribute("style", "width: 37px");
  result["a style attribute"] = styled.offsetWidth === 37;
  const frame = Object.assign(document.createElement("iframe"), { srcdoc: "<style>p{width:41px}</style><p>x</p>" });
  frame.setAttribute("sandbox", "allow-same-origin"); // same origin only so that this check can look inside
  await new Promise((resolve) => { frame.onload = resolve; document.body.append(frame); });
  result["a sandboxed preview with its own styles"] = frame.contentDocument.querySelector("p")?.offsetWidth === 41;
  result["the service worker"] = Boolean(await Promise.race([navigator.serviceWorker?.ready, new Promise((r) => setTimeout(r, 8000))]));
  return result;
});
for (const [name, ok] of Object.entries(uses)) check(ok, `${name} works`);
check(refused.length === 0, `nothing of that was refused: ${refused.join(" | ") || "nothing"}`);

const ran = await page.evaluate(async () => {
  const script = document.createElement("script");
  script.textContent = "window.__written = true";
  document.body.append(script);
  const holder = document.body.appendChild(document.createElement("div"));
  holder.innerHTML = '<img src="/missing-image" onerror="window.__handler = true">';
  await new Promise((resolve) => setTimeout(resolve, 1500));
  return [window.__written, window.__handler];
});
check(!ran[0] && !ran[1] && refused.length >= 2, `a script and an event handler written into the page do not run (${refused.length} refused)`);

if (READER) {
  const { synthetic_only: synthetic, accounts } = JSON.parse(fs.readFileSync(READER, "utf8"));
  if (synthetic !== true) throw new Error("Only synthetic accounts are permitted");
  const student = accounts.find((account) => account.role === "STUDENT");
  await page.goto(`${BASE}/login?redirect=%2Flearning`);
  await page.locator("input[name=username]").fill(student.username);
  await page.locator("input[name=password]").fill(student.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await page.waitForURL("**/learning");
  refused.length = 0;
  await page.getByRole("button", { name: "Đọc bài giảng" }).first().click();
  const drawn = await page.locator(".learning-reader-viewport .page canvas").first().waitFor({ timeout: 30000 }).then(() => true, () => false);
  const words = await page.locator(".learning-reader-viewport .textLayer").first().innerText({ timeout: 10000 }).catch(() => "");
  check(drawn && /Cơ sở dữ liệu/.test(words) && refused.length === 0, `the PDF reader draws a page and its text, refused: ${refused.join(" | ") || "nothing"}`);
}
await browser.close();
console.log(failed ? `${failed} FAILED` : "ALL OK");
process.exit(failed ? 1 : 0);
