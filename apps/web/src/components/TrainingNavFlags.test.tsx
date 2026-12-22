import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AppShell } from "./AppShell";

// Registry defaults (no server answer): training.office and training.registration are off, so their entries stay hidden.
beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({
    user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic admin", roles: ["SYSTEM_ADMIN", "STUDENT"],
  })));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it("hides every training office entry while its feature flag is off", async () => {
  render(<AppShell activeNav="chat"><p>page</p></AppShell>);
  await screen.findByRole("button", { name: /^Tài khoản:/ });
  expect(screen.queryAllByRole("link", { name: "Học liệu" }).length).toBeGreaterThan(0);
  for (const name of ["Phòng Đào tạo", "Phê duyệt kế hoạch", "Phân công giảng dạy", "Đăng ký học phần"]) {
    expect(screen.queryAllByRole("link", { name })).toHaveLength(0);
  }
});
