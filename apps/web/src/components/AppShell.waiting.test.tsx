import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { AppShell } from "./AppShell";

vi.mock("../lib/features", async (original) => ({ ...(await original<typeof import("../lib/features")>()), useNavEnabled: () => () => true }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

// The menu remembers the last account in the module, so this case needs a file of its own.
it("keeps the menu of the account while the next page asks who is signed in, and never calls a member a guest", async () => {
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  let answer!: (value: Response) => void;
  const actor = { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Lê Minh Châu", roles: ["LECTURER"] };
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input).endsWith("/v1/users/me")
    ? new Promise<Response>(resolve => { answer = resolve; }) : Promise.resolve(new Response("{}", { status: 404 }))));
  const first = render(<AppShell activeNav="home"><p>page</p></AppShell>);
  expect(screen.queryByText("Bạn chưa đăng nhập")).toBeNull();
  expect(screen.queryByRole("link", { name: "Hồ sơ của tôi" })).toBeNull();
  await act(async () => answer(new Response(JSON.stringify(actor))));
  expect(await screen.findAllByRole("link", { name: "Lịch dạy" })).not.toHaveLength(0);
  first.unmount();

  render(<AppShell activeNav="schedule"><p>page</p></AppShell>);
  expect(screen.getAllByRole("link", { name: "Lịch dạy" })).not.toHaveLength(0);
  expect(screen.getByRole("button", { name: /^Tài khoản: Lê Minh Châu/ })).toBeTruthy();
  await act(async () => answer(new Response("{}", { status: 401 })));
  expect(await screen.findByText("Bạn chưa đăng nhập")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("Phiên đăng nhập đã hết hạn");
  expect(screen.queryByRole("button", { name: /^Tài khoản: Lê Minh Châu/ })).toBeNull();
});
