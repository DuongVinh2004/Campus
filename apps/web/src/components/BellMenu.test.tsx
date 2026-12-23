import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BellMenu } from "./BellMenu";
import { notificationsApi, type AppNotification } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, notificationsApi: { list: vi.fn(), markRead: vi.fn(), markAllRead: vi.fn() } };
});
const api = vi.mocked(notificationsApi);
const item = (over: Partial<AppNotification>): AppNotification => ({
  id: "n1", kind: "TICKET", title: "Hồ sơ đã giải quyết", body: "Nhận kết quả tại Bộ phận Một cửa.", link: "/tickets?id=t1", read: false, created_at: "2026-12-22T03:00:00Z", ...over,
} as AppNotification);
const screenIs = (wide: boolean) => vi.stubGlobal("matchMedia", (query: string) => ({ matches: wide, media: query, addEventListener() {}, removeEventListener() {} }));
const bell = () => screen.getByRole("link", { name: /thông báo/i });

describe("BellMenu", () => {
  beforeEach(() => { api.list.mockResolvedValue({ items: [item({}), item({ id: "n2", title: "Đã đặt phòng", read: true, link: "/rooms" })] } as never); api.markRead.mockResolvedValue(undefined as never); api.markAllRead.mockResolvedValue(undefined as never); });
  afterEach(() => { cleanup(); vi.clearAllMocks(); vi.unstubAllGlobals(); });

  it("opens the newest notifications in place on a wide screen, and reads the one that is opened", async () => {
    screenIs(true);
    const changed = vi.fn();
    window.addEventListener("campus:notifications-changed", changed);
    render(<BellMenu unread={1} signedIn />);
    expect(bell().getAttribute("aria-expanded")).toBe("false");
    expect(fireEvent.click(bell())).toBe(false); // the page stays
    const entry = await screen.findByRole("link", { name: /Hồ sơ đã giải quyết/ });
    expect(screen.getByRole("region", { name: "Thông báo" })).toBeDefined();
    expect(entry.getAttribute("href")).toBe("/tickets?id=t1");
    expect(screen.getByRole("link", { name: "Xem tất cả thông báo" }).getAttribute("href")).toBe("/notifications");
    entry.addEventListener("click", event => event.preventDefault());
    fireEvent.click(entry);
    expect(api.markRead).toHaveBeenCalledWith("n1");
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: "Thông báo" })).toBeNull();
    window.removeEventListener("campus:notifications-changed", changed);
  });

  it("closes with Escape and gives the keyboard back to the bell", async () => {
    screenIs(true);
    render(<BellMenu unread={0} signedIn />);
    fireEvent.click(bell());
    await screen.findByRole("region", { name: "Thông báo" });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("region", { name: "Thông báo" })).toBeNull();
    expect(document.activeElement).toBe(bell());
  });

  it("says when the list did not load, and reads it again on request", async () => {
    screenIs(true);
    api.list.mockRejectedValueOnce(new Error("mất mạng"));
    render(<BellMenu unread={0} signedIn />);
    fireEvent.click(bell());
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: /Thử lại/ }));
    expect(await screen.findByText("Hồ sơ đã giải quyết")).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is the plain link to the notifications page on a phone and for a visitor", () => {
    screenIs(false);
    const { rerender } = render(<BellMenu unread={3} signedIn />);
    bell().addEventListener("click", event => { expect(event.defaultPrevented).toBe(false); });
    fireEvent.click(bell());
    screenIs(true);
    rerender(<BellMenu unread={0} signedIn={false} />);
    fireEvent.click(bell());
    expect(bell().getAttribute("href")).toBe("/notifications");
    expect(api.list).not.toHaveBeenCalled();
  });
});
