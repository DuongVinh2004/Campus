import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// Both switches are read when the modules load, so they are set before the import below.
vi.hoisted(() => {
  process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM = "true";
  process.env.NEXT_PUBLIC_CAMPUS_OPERATIONS = "true";
});

import { AppShell } from "./AppShell";

function serve(roles: string[]) {
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
    const path = String(url);
    if (path.includes("/users/me")) {
      return new Response(JSON.stringify({ user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic", roles }));
    }
    return new Response(JSON.stringify({ items: [], unread: 0 }));
  });
}
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const staffQueueCalls = (spy: ReturnType<typeof serve>) => spy.mock.calls.filter(([url]) => String(url).includes("/v1/staff/tickets")).length;

it("a knowledge administrator's search does not ask the staff queue, which would refuse them", async () => {
  const spy = serve(["KNOWLEDGE_ADMIN"]);
  render(<AppShell activeNav="knowledge"><p>Nội dung</p></AppShell>);
  await screen.findByRole("link", { name: "Đổi tài khoản: Synthetic" });
  fireEvent.focus(screen.getAllByRole("combobox")[0]);
  await new Promise((resolve) => setTimeout(resolve, 30));
  expect(staffQueueCalls(spy)).toBe(0);
});

it("a support officer's search does look in the staff queue", async () => {
  const spy = serve(["SUPPORT_OFFICER"]);
  render(<AppShell activeNav="staff"><p>Nội dung</p></AppShell>);
  await screen.findByRole("link", { name: "Đổi tài khoản: Synthetic" });
  fireEvent.focus(screen.getAllByRole("combobox")[0]);
  await waitFor(() => expect(staffQueueCalls(spy)).toBe(1));
});
