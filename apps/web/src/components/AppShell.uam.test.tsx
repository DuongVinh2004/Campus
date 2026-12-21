import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AppShell } from "./AppShell";

// Every feature switched on, so the menu shows what roles allow rather than what a flag hides.
vi.mock("../lib/features", async (original) => ({ ...(await original<typeof import("../lib/features")>()), useNavEnabled: () => () => true }));

let roles: unknown;
beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({
    user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic owner", roles,
  })));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

// UAM (owner decisions 2026-12-21): the menu offers each role exactly what the access matrix grants it.
const STAFF = "Hàng đợi hồ sơ", SIMULATOR = "Kiểm tra điều kiện quy chế", PRIVACY = "Quyền riêng tư", LEARNING = "Học liệu";
const menu = async () => {
  await screen.findByRole("link", { name: /Đổi tài khoản/ });
  return (name: string) => screen.queryAllByRole("link", { name }).length > 0;
};

it.each([
  [["SYSTEM_ADMIN"], { staff: true, simulator: true, privacy: true, learning: true }],
  [["KNOWLEDGE_ADMIN"], { staff: false, simulator: true, privacy: true, learning: false }],
  [["SUPPORT_OFFICER"], { staff: true, simulator: true, privacy: true, learning: false }],
  [["LECTURER"], { staff: false, simulator: true, privacy: true, learning: true }],
  [["STUDENT"], { staff: false, simulator: true, privacy: true, learning: true }],
  [["KNOWLEDGE_CONTRIBUTOR"], { staff: false, simulator: false, privacy: true, learning: false }],
])("menu for %j matches the access matrix", async (accountRoles, expected) => {
  roles = accountRoles;
  render(<AppShell activeNav="chat"><p>page</p></AppShell>);
  const has = await menu();
  expect({ staff: has(STAFF), simulator: has(SIMULATOR), privacy: has(PRIVACY), learning: has(LEARNING) }).toEqual(expected);
});
