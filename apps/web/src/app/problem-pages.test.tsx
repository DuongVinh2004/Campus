import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LanguageProvider } from "@/lib/i18n";
import ErrorPage from "./error";
import NotFound from "./not-found";

afterEach(() => { cleanup(); document.cookie = "lang=; path=/; max-age=0"; });

describe("pages that could not be shown", () => {
  it("says in Vietnamese that the page failed, offers to try again and leads home", () => {
    const reset = vi.fn();
    render(<ErrorPage error={new Error("x")} reset={reset} />);
    expect(screen.getByRole("alert").textContent).toContain("Trang này gặp lỗi");
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(reset).toHaveBeenCalledOnce();
    expect(screen.getByRole("link", { name: "Về trang chủ" }).getAttribute("href")).toBe("/");
  });
  it("answers a wrong address in the reader's language", async () => {
    document.cookie = "lang=en; path=/";
    render(<LanguageProvider><NotFound /></LanguageProvider>);
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to the home page" })).toBeTruthy();
  });
});
