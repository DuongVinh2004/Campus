import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../../lib/i18n";
import { OperationalPrivacy } from "./OperationalPrivacy";

vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/lib/api/client", () => ({
  ApiClientError: class extends Error {},
  ApiClient: class {
    async get(path: string) {
      if (path.endsWith("/notice")) {
        return { version: "1", effective_at: "2026-01-01", data_categories: ["ACCOUNT_CONTEXT"], purposes: ["SERVICE_DELIVERY"], retention_summary: [{ data_class: "AUDIT_METADATA", retention: "1y", configured_rule: "R1" }] };
      }
      return { items: [{ id: "c1", purpose: "QUALITY_FEEDBACK", decision: "GRANTED", notice_version: "1", recorded_at: "2026-01-02T00:00:00Z" }] };
    }
  },
}));

beforeEach(() => { document.cookie = "lang=en; path=/"; });
afterEach(() => { cleanup(); document.cookie = "lang=; path=/; max-age=0"; });

describe("privacy page in English", () => {
  it("translates headings and the code labels", async () => {
    render(<LanguageProvider><OperationalPrivacy /></LanguageProvider>);
    expect(await screen.findByRole("heading", { name: "Privacy" })).toBeInTheDocument();
    expect(screen.getByText("Account information")).toBeInTheDocument();
    expect(screen.getByText("Service delivery")).toBeInTheDocument();
    expect(screen.getByText("Improving answer quality")).toBeInTheDocument();
    expect(screen.getByText("Agreed")).toBeInTheDocument();
    // The period is shown; the internal rule id (R1) is not, it tells a student nothing.
    expect(screen.getByText("Audit log").closest("div")).toHaveTextContent("Audit log1y");
    expect(screen.queryByText(/R1/)).toBeNull();
    expect(screen.getByText("My cases")).toBeInTheDocument();
    // Where a question goes, and what the filter in front of it cannot promise.
    expect(screen.getByRole("heading", { name: "Where your questions go" })).toBeInTheDocument();
    expect(screen.getByText(/language-model provider with servers abroad/)).toBeInTheDocument();
    expect(screen.getByText(/does not recognise every way/)).toBeInTheDocument();
  });
});
