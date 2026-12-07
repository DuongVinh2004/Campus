import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { KnowledgeAvailability } from "./KnowledgeAvailability";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("distinguishes unserved sources from pending historical versions", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ ready: true,
    message: "Nguồn HUCE đã phục vụ trong phạm vi ghi trên từng tài liệu.", serving_documents: 3,
    total_sources: 117, unserved_sources: 114, pending_versions: 122, historical_pending_versions: 3 }) })));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("114 nguồn chưa phục vụ"));
  expect(screen.getByRole("status").textContent).toContain("122 phiên bản chưa duyệt, gồm 3 bản lịch sử");
  expect(screen.getByRole("status").textContent).not.toContain("122 nguồn");
});

it("keeps availability unknown after a failed request", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false })));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Chưa xác nhận"));
  expect(screen.getByRole("status").textContent).not.toContain("0 tài liệu đang phục vụ");
});

it("accounts for retained aliases without calling them unfinished documents", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ ready: true,
    message: "Nguồn đã phục vụ.", serving_documents: 114, total_sources: 117, unserved_sources: 3,
    equivalent_sources: 3, unresolved_sources: 0, pending_versions: 122, historical_pending_versions: 119,
    actionable_pending_versions: 0 }) })));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("3 nguồn trùng/liên kết được bao phủ"));
  expect(screen.getByRole("status").textContent).toContain("0 nguồn chưa được bao phủ");
  expect(screen.getByRole("status").textContent).toContain("Còn 0 phiên bản cần xử lý");
});

it("sets data-ready to false when backend reports repository not ready", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ ready: false,
    message: "Kho HUCE chưa sẵn sàng.", serving_documents: 0, pending_versions: 0 }) })));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Kho HUCE chưa sẵn sàng"));
  expect(screen.getByRole("status").getAttribute("data-ready")).toBe("false");
  expect(screen.getByRole("status").getAttribute("data-known")).toBe("true");
});

it("marks data-known as false when availability request rejects", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("network"); }));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Chưa xác nhận"));
  expect(screen.getByRole("status").getAttribute("data-known")).toBe("false");
  expect(screen.getByRole("status").getAttribute("data-ready")).toBe("false");
});

it("hides login link when on /login", async () => {
  const prev = window.location.pathname;
  window.history.replaceState({}, "", "/login");
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false })));
  render(<KnowledgeAvailability />);
  await waitFor(() => expect(screen.getByRole("status").getAttribute("data-known")).toBe("false"));
  expect(screen.queryByRole("link", { name: "Đăng nhập" })).toBeNull();
  window.history.replaceState({}, "", prev);
});
