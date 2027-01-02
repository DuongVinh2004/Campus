import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LanguageProvider } from "../../lib/i18n";
import { OwnerLogin } from "./OwnerLogin";

beforeEach(() => { document.cookie = "lang=; path=/; max-age=0"; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); document.cookie = "lang=; path=/; max-age=0"; });

const page = () => render(<LanguageProvider><OwnerLogin /></LanguageProvider>);

describe("sign-in page in two languages", () => {
  it("is Vietnamese by default and has a language switch", () => {
    page();
    expect(screen.getByRole("heading", { name: "Đăng nhập" })).toBeTruthy();
    expect(screen.getByLabelText(/^Tài khoản/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "English" })).toBeTruthy();
  });

  it("says in the sign-in card, which phones show, that this is not the university's service", () => {
    const { container } = page();
    const card = container.querySelector(".campus-login-card")!;
    expect(card.textContent).toContain("không phải dịch vụ chính thức của HUCE");
    expect(card.textContent).toContain("Không dùng mật khẩu của trường");
    expect(container.textContent).not.toContain("© 2026 Trường Đại học");
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(card.textContent).toContain("not an official HUCE service");
    expect(card.textContent).toContain("Do not use your school password");
    expect(container.textContent).not.toContain("© 2026 Hanoi University");
  });

  it("switches every visible text to English, including the password reveal and the error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 401 }));
    page();
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(screen.getByLabelText(/^Account/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Show/ })).toBeTruthy();
    expect(screen.getByText("See the public page without an account")).toBeTruthy();
    fireEvent.submit(screen.getByRole("button", { name: "Sign in" }).closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toContain("The account or password is not correct.");
  });
});
