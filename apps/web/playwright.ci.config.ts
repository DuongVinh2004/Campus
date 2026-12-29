import { defineConfig } from "@playwright/test";

/**
 * Journeys through the built web in front of the deployed application (scripts/ci/deployed_app.py): no database, model or provider.
 * E2E_BROWSER picks chromium (default), firefox or webkit, the engine of Safari: one run each, because the journeys change the accounts.
 * Needs `pnpm --filter web build` first. Locally: `CHROMIUM_PATH=<an installed Chromium> pnpm --filter web exec playwright test -c playwright.ci.config.ts`.
 */
const API = 8415, WEB = 3415;
const python = process.env.E2E_PYTHON ?? "python";
const browserName = (process.env.E2E_BROWSER ?? "chromium") as "chromium" | "firefox" | "webkit";

export default defineConfig({
  testDir: "./e2e-ci",
  testMatch: "**/*.pw.ts",
  outputDir: "../../.ci-evidence/browser",
  // One application and one set of accounts behind all of them.
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: "line",
  use: {
    browserName,
    baseURL: `http://127.0.0.1:${API}`,
    actionTimeout: 10_000,
    navigationTimeout: 20_000,
    viewport: { width: 1360, height: 860 },
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
    screenshot: "only-on-failure",
    trace: "off", // a trace would keep the session cookie
  },
  webServer: [
    { command: `node node_modules/next/dist/bin/next start -H 127.0.0.1 -p ${WEB}`, url: `http://127.0.0.1:${WEB}/login`, reuseExistingServer: !process.env.CI, timeout: 60_000 },
    { command: `"${python}" -B ../../scripts/ci/deployed_app.py --serve ${API} --web ${WEB}`, url: `http://127.0.0.1:${API}/health/live`, reuseExistingServer: false, timeout: 90_000 },
  ],
});
