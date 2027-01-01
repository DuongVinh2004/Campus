import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { initials, plainName } from "@/lib/person-name";
import { AccountMenu, type AccountMenuProps } from "./AccountMenu";

afterEach(cleanup);
const show = (props: Partial<AccountMenuProps> = {}) => render(<AccountMenu layout="menu" name="Trịnh Quang Thắng" detail="Sinh viên" signedIn canSignOut signingOut={false} onSignOut={vi.fn()} {...props} />);

it("shortens a Vietnamese name to its first and last word", () => {
  expect(initials("Trịnh Quang Thắng")).toBe("TT");
  expect(initials("Đức")).toBe("Đ");
  expect(initials("  ")).toBe("?");
  // A degree before the name, a unit or a remark after it are no part of it.
  expect(initials("PGS.TS. Hà Quang Hưng")).toBe("HH");
  expect(initials("ThS. Đỗ Anh Tuấn")).toBe("ĐT");
  expect(initials("Lê Minh Châu (mô phỏng)")).toBe("LC");
  expect(plainName("TS Phạm Hà — Phòng Đào tạo")).toBe("Phạm Hà");
  expect(plainName("TS.")).toBe("TS.");
});

it("opens on the account button, closes on Escape and gives the focus back", () => {
  show();
  const trigger = screen.getByRole("button", { name: /^Tài khoản: Trịnh Quang Thắng/ });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: "Quyền riêng tư" })).toBeNull();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("link", { name: "Quyền riêng tư" })).toHaveAttribute("href", "/privacy");
  expect(screen.getByRole("link", { name: "Đổi tài khoản" })).toHaveAttribute("href", "/login");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveFocus();
  fireEvent.click(trigger);
  fireEvent.pointerDown(document.body);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
});

it("offers a visitor to sign in and never to sign out", () => {
  show({ name: null, detail: "Đăng nhập để xem lịch và hồ sơ", signedIn: false, canSignOut: false });
  fireEvent.click(screen.getByRole("button", { name: "Mở mục tài khoản" }));
  expect(screen.getByRole("link", { name: "Đăng nhập" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Đăng xuất" })).toBeNull();
});

it("lays the same choices out in the phone menu, without a button to open them", () => {
  const onSignOut = vi.fn();
  show({ layout: "list", onSignOut });
  expect(screen.getByRole("link", { name: "Quyền riêng tư" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Đăng xuất" }));
  expect(onSignOut).toHaveBeenCalledOnce();
});
