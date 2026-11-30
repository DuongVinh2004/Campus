// Browser check of the agent UI on 8015: AG5 brief on the staff console and AG1 review on the documents page.
// Logs in through the API with the local demo credentials files (read here, never printed) and saves screenshots.
//   node scripts/ui_agents_check.mjs infra/local/ui-shots
import { chromium } from "../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";

const root = "C:/Users/Duong Vinh/Vinh/infra/local/knowledge-platform-20261023/";
const out = process.argv[2] || "infra/local/ui-shots";
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const result = {};

async function signedIn(role) {
  const cred = JSON.parse(fs.readFileSync(root + role + "-credentials.json", "utf8"));
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  const res = await ctx.request.post("http://127.0.0.1:8015/v1/knowledge/platform/session", {
    data: { username: cred.username, password: cred.password },
  });
  return { ctx, status: res.status() };
}

// AG5: staff console, open the first ticket that can be replied to, ask for a brief.
{
  const { ctx, status } = await signedIn("staff");
  result.staff_login = status;
  const page = await ctx.newPage();
  await page.goto("http://127.0.0.1:8015/staff", { waitUntil: "networkidle" }).catch(() => {});
  await page.waitForTimeout(1500);
  const rows = page.locator("[data-testid^='staff-ticket-']");
  const count = await rows.count();
  result.ticket_rows = count;
  for (let i = 0; i < Math.min(count, 6); i++) {
    await rows.nth(i).click().catch(() => {});
    await page.waitForTimeout(800);
    if (await page.getByTestId("agent-brief-load").count()) break;
  }
  result.brief_button = await page.getByTestId("agent-brief-load").count();
  if (result.brief_button) {
    await page.getByTestId("agent-brief-load").click();
    await page.waitForSelector("[data-testid='agent-brief'] ul, [data-testid='agent-brief'] [role='alert']", { timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(500);
    result.brief_text = (await page.getByTestId("agent-brief").innerText()).slice(0, 400);
  }
  await page.screenshot({ path: `${out}/agents_staff_brief.png`, fullPage: false });
  await ctx.close();
}

// AG1: documents page as the owner (administrator), open the first agent review.
{
  const { ctx, status } = await signedIn("owner");
  result.owner_login = status;
  const page = await ctx.newPage();
  await page.goto("http://127.0.0.1:8015/knowledge/documents", { waitUntil: "networkidle" }).catch(() => {});
  await page.waitForTimeout(1500);
  const reviews = page.locator("[data-testid^='agent-review-']");
  result.review_panels = await reviews.count();
  if (result.review_panels) {
    await reviews.first().locator("summary").click();
    await page.waitForTimeout(2500);
    result.review_text = (await reviews.first().innerText()).slice(0, 400);
  }
  await page.screenshot({ path: `${out}/agents_documents_review.png`, fullPage: false });
  await ctx.close();
}
await browser.close();
console.log(JSON.stringify(result, null, 1));
