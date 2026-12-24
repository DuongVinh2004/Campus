import { expect, type Browser, type BrowserContextOptions, type Page } from "@playwright/test";

// The throwaway accounts of scripts/ci/deployed_app.py; they exist only in the folder of one run.
export const PASSWORD = "only-for-this-throwaway-folder";

export async function signIn(page: Page, username: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Tài khoản").fill(username);
  await page.locator("input[name=password]").fill(password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
}

export async function as(browser: Browser, username: string, path: string, options?: BrowserContextOptions) {
  const page = await (await browser.newContext(options)).newPage();
  await signIn(page, username);
  await page.waitForURL(url => !url.pathname.startsWith("/login"));
  await page.goto(path);
  await expect(page.locator("h1").first()).toBeVisible();
  return page;
}
