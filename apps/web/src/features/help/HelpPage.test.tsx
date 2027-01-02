import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { APP_PAGES } from "@/lib/app-pages";
import { LanguageProvider } from "@/lib/i18n";
import { ACCOUNT, ASSISTANT, BY_ROLE } from "./help-content";
import { HelpPage } from "./HelpPage";

let role: string | null = "guest";
let actor: { loaded: boolean } | null = null, known = true;
vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useFeaturesLoaded: () => known }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/lib/shell-actor", () => ({ useShellRole: () => role, useShellActor: () => actor }));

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

  it("holds the place of the reader's own steps until it is known who reads", () => {
    role = null; actor = { loaded: false };
    const { container } = show();
    expect(container.querySelector(".help-held")).toBeInTheDocument();
    expect(screen.getByText("Quên mật khẩu")).toBeInTheDocument();
    expect(screen.queryByText("Hỏi thế nào cho đúng")).toBeNull();
    cleanup(); actor = { loaded: true }; // the account could not be read: the page does not wait for ever
    expect(show().container.querySelector(".help-held")).toBeNull();
    expect(screen.getByText("Hỏi thế nào cho đúng")).toBeInTheDocument();
    actor = null;
    cleanup(); role = "lecturer"; known = false; // a step whose switch is not known yet would come late and push the others down
    expect(show().container.querySelector(".help-held")).toBeInTheDocument();
    known = true;
  });

  it("leads only to pages that exist and is written in both languages", () => {
    for (const entry of [...ACCOUNT, ...ASSISTANT, ...Object.values(BY_ROLE).flat()]) {
      if (entry.href) expect(APP_PAGES as readonly string[]).toContain(entry.href.split("?")[0]);
      expect(entry.text.en).not.toBe(entry.text.vi);
      expect(entry.text.en).not.toMatch(/[ạảấầẩẫậắằẳẵặẹẻẽếềểễệịỉọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđ]/i);
    }
  });
});
