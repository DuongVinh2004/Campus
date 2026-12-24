import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { APP_PAGES } from "@/lib/app-pages";
import { LanguageProvider } from "@/lib/i18n";
import { ACCOUNT, ASSISTANT, BY_ROLE } from "./help-content";
import { HelpPage } from "./HelpPage";

let role: string | null = "guest";
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/lib/shell-actor", () => ({ useShellRole: () => role }));

const show = () => render(<LanguageProvider><HelpPage /></LanguageProvider>);

describe("help", () => {
  afterEach(() => { cleanup(); document.cookie = "lang=; path=/; max-age=0"; });

  it("tells a visitor how to get back in, and nothing about work they cannot do", () => {
    role = "guest";
    show();
    expect(screen.getByText("Quên mật khẩu")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Việc của bạn" })).toBeNull();
  });

  it.each([["student", "/services"], ["lecturer", "/learning"], ["staff", "/staff"], ["training", "/training"], ["board", "/training/approvals"],
    ["contributor", "/knowledge/documents"], ["admin", "/admin/features"]])("starts with the work of a %s", (name, page) => {
    role = name;
    show();
    expect(screen.getByRole("heading", { name: "Việc của bạn" })).toBeInTheDocument();
    expect(screen.getAllByRole("link").map(link => link.getAttribute("href"))).toContain(page);
  });

  it("leads only to pages that exist and is written in both languages", () => {
    for (const entry of [...ACCOUNT, ...ASSISTANT, ...Object.values(BY_ROLE).flat()]) {
      if (entry.href) expect(APP_PAGES as readonly string[]).toContain(entry.href.split("?")[0]);
      expect(entry.text.en).not.toBe(entry.text.vi);
      expect(entry.text.en).not.toMatch(/[ạảấầẩẫậắằẳẵặẹẻẽếềểễệịỉọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđ]/i);
    }
  });
});
