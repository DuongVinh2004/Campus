import { readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { APP_PAGES, ownPage } from "./app-pages";

describe("pages a sign-in link may lead to", () => {
  it("lists every page of the app except the sign-in and offline pages", () => {
    const app = join(__dirname, "../app");
    const pages = readdirSync(app, { recursive: true, encoding: "utf8" })
      .map(file => `/${file.replaceAll("\\", "/")}`).filter(file => file.endsWith("/page.tsx"))
      .map(file => file.slice(0, -"/page.tsx".length) || "/").filter(page => !["/login", "/offline"].includes(page));
    expect([...APP_PAGES].sort()).toEqual(pages.sort());
  });

  it("keeps the query of our own page", () => {
    expect(ownPage("/announcements?id=a1&from=mail?x")).toBe("/announcements?id=a1&from=mail?x");
    expect(ownPage("/")).toBe("/");
  });

  it.each(["", "https://outside.invalid/", "//outside.invalid/", "/\\outside.invalid/", "/\noutside.invalid/", "javascript:alert(1)", "/login", "/no-such-page"])(
    "refuses %j", target => expect(ownPage(target)).toBeNull());
});
