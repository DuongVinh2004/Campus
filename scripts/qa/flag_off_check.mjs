// Switch one feature off on the running runtime and check what F0 promises (design 01-feature-flags.md §1.3):
// its page and API are closed (404 FEATURE_DISABLED), its menu entry is gone, another feature still answers, and its
// data is still there when it is switched back on. The override expires by itself (10 minutes) and is removed at the end.
//
//   node scripts/qa/flag_off_check.mjs [--base http://127.0.0.1:8015] [--feature rooms.booking]
//
// Defaults check rooms.booking: page /rooms, API /v1/rooms, nav link "/rooms"; the control is /v1/tickets.
import { chromium } from "../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : fallback; };
const BASE = arg("--base", "http://127.0.0.1:8015");
const FEATURE = arg("--feature", "rooms.booking");
const TARGETS = { "rooms.booking": { page: "/rooms", api: "/v1/rooms", nav: "/rooms", control: "/v1/tickets" } };
const target = TARGETS[FEATURE];
if (!target) throw new Error(`no check written for ${FEATURE}`);
// The runtime's account files (a checkout without runtime state, such as a worktree, points at the running one).
const CREDS = process.env.CAMPUS247_QA_CREDENTIALS_DIR || path.join(root, "infra/local/knowledge-platform-20261023");
const results = [];
const check = (ok, message) => { results.push({ ok, message }); console.log(ok ? "ok  " : "FAIL", message); };
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM } : {});

async function session(role) {
  const c = JSON.parse(fs.readFileSync(path.join(CREDS, role + "-credentials.json"), "utf8"));
  const context = await browser.newContext({ viewport: { width: 1360, height: 860 } });
  const page = await context.newPage();
  await page.goto(BASE + "/login", { waitUntil: "domcontentloaded" });
  await page.locator("input[name=username]").fill(c.username);
  await page.locator("input[name=password]").fill(c.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await page.waitForURL(url => !url.pathname.startsWith("/login"), { timeout: 30000 });
  return { context, page };
}

async function change(api, body) {
  const list = await (await api.get(BASE + "/v1/admin/features")).json();
  const preview = await api.post(`${BASE}/v1/admin/features/${encodeURIComponent(FEATURE)}/preview`,
    { data: { expected_version: list.version, reason: "Kiểm tra tắt riêng một tính năng", ...body } });
  if (preview.status() !== 200) throw new Error(`preview: HTTP ${preview.status()} ${(await preview.text()).slice(0, 160)}`);
  const p = await preview.json();
  const confirm = await api.post(BASE + "/v1/admin/features/confirm",
    { data: { preview_id: p.preview_id, confirmation_token: p.confirmation_token }, headers: { "Idempotency-Key": crypto.randomUUID() } });
  if (confirm.status() !== 200) throw new Error(`confirm: HTTP ${confirm.status()} ${(await confirm.text()).slice(0, 160)}`);
}

const owner = await session("owner");
const student = await session("student");
const sapi = student.context.request;
const before = await sapi.get(BASE + target.api);
const beforeBody = before.status() === 200 ? await before.json() : null;
check(before.status() === 200, `before: ${target.api} answers (HTTP ${before.status()})`);
let switchedOff = false;
try {
  await change(owner.context.request, { value: false, expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString() });
  switchedOff = true;
  await new Promise(r => setTimeout(r, 3500));  // other workers see a change within 3 s
  const api = await sapi.get(BASE + target.api);
  const body = api.status() === 404 ? await api.json().catch(() => ({})) : {};
  check(api.status() === 404 && body.code === "FEATURE_DISABLED", `off: ${target.api} is 404 FEATURE_DISABLED (HTTP ${api.status()}, ${body.code})`);
  const page = await student.page.goto(BASE + target.page, { waitUntil: "domcontentloaded" });
  check(page.status() === 404, `off: page ${target.page} is 404 (HTTP ${page.status()})`);
  await student.page.goto(BASE + "/chat", { waitUntil: "networkidle" });
  await student.page.waitForTimeout(1500);
  const links = await student.page.evaluate(nav => [...document.querySelectorAll("a[href]")].filter(a => a.getAttribute("href") === nav).length, target.nav);
  check(links === 0, `off: no link to ${target.nav} left in the page (${links})`);
  const control = await sapi.get(BASE + target.control);
  check(control.status() === 200, `off: another feature still answers ${target.control} (HTTP ${control.status()})`);
} finally {
  if (switchedOff) await change(owner.context.request, { remove: true });
}
await new Promise(r => setTimeout(r, 3500));
const after = await sapi.get(BASE + target.api);
const afterBody = after.status() === 200 ? await after.json() : null;
check(after.status() === 200 && JSON.stringify(afterBody?.items?.length) === JSON.stringify(beforeBody?.items?.length),
  `on again: ${target.api} answers with the same data (HTTP ${after.status()}, ${afterBody?.items?.length} items before ${beforeBody?.items?.length})`);
const left = (await (await owner.context.request.get(BASE + "/v1/admin/features")).json()).items.find(i => i.key === FEATURE);
check(left.configured.source !== "override", `override removed (source ${left.configured.source})`);
await browser.close();
const failed = results.filter(r => !r.ok).length;
console.log(`\n${results.length - failed} checks passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
