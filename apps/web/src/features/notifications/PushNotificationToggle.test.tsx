import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PushNotificationToggle, keyBytes } from "./PushNotificationToggle";
import { notificationsApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, notificationsApi: { ...actual.notificationsApi, pushConfig: vi.fn(), pushSubscribe: vi.fn(), pushUnsubscribe: vi.fn() } };
});

const flags = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/features", () => ({ useFeature: () => flags.on, useFeaturesLoaded: () => true }));

const ON = { enabled: true, public_key: "BAAAAA", subscriptions: 0, reason: null, privacy: "Chỉ tiêu đề." };

function installBrowser(existing: unknown = null) {
  const subscription = {
    endpoint: "https://fcm.googleapis.com/fcm/send/abc",
    toJSON: () => ({ endpoint: "https://fcm.googleapis.com/fcm/send/abc", keys: { p256dh: "p".repeat(87), auth: "a".repeat(22) } }),
    unsubscribe: vi.fn().mockResolvedValue(true),
  };
  const pushManager = { getSubscription: vi.fn().mockResolvedValue(existing ? subscription : null), subscribe: vi.fn().mockResolvedValue(subscription) };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { ready: Promise.resolve({ pushManager }) } });
  Object.defineProperty(window, "PushManager", { configurable: true, value: function PushManager() {} });
  const NotificationStub = Object.assign(function Notification() {}, { requestPermission: vi.fn().mockResolvedValue("granted") });
  Object.defineProperty(window, "Notification", { configurable: true, value: NotificationStub });
  return { subscription, pushManager, NotificationStub };
}

describe("PushNotificationToggle", () => {
  beforeEach(() => { vi.clearAllMocks(); flags.on = true; });
  afterEach(() => {
    cleanup();
    for (const name of ["PushManager", "Notification"]) delete (window as unknown as Record<string, unknown>)[name];
    delete (navigator as unknown as Record<string, unknown>).serviceWorker;
  });

  it("decodes the URL-safe server key", () => {
    expect(Array.from(keyBytes("AQID_w"))).toEqual([1, 2, 3, 255]);
  });

  it("says it is off, without server names, when the server has not turned it on", async () => {
    installBrowser();
    vi.mocked(notificationsApi.pushConfig).mockResolvedValue({ enabled: false, public_key: null, subscriptions: 0, reason: "Máy chủ chưa cấu hình CAMPUS247_WEB_PUSH_SUBJECT." });
    render(<PushNotificationToggle />);
    expect(await screen.findByText(/Nhà trường chưa bật thông báo trên máy/)).toBeTruthy();
    expect(screen.queryByText(/CAMPUS247_/)).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("asks permission, subscribes and registers the subscription; turning off removes it", async () => {
    const browser = installBrowser();
    vi.mocked(notificationsApi.pushConfig).mockResolvedValue(ON);
    vi.mocked(notificationsApi.pushSubscribe).mockResolvedValue({ ...ON, subscriptions: 1 });
    vi.mocked(notificationsApi.pushUnsubscribe).mockResolvedValue({ ...ON, removed: 1 });
    render(<PushNotificationToggle />);
    const toggle = (await screen.findByRole("switch")) as HTMLInputElement;
    await waitFor(() => expect(browser.pushManager.getSubscription).toHaveBeenCalled());
    expect(toggle.checked).toBe(false);
    fireEvent.click(toggle);
    await waitFor(() => expect(notificationsApi.pushSubscribe).toHaveBeenCalledWith({
      endpoint: "https://fcm.googleapis.com/fcm/send/abc", keys: { p256dh: "p".repeat(87), auth: "a".repeat(22) } }));
    expect(browser.NotificationStub.requestPermission).toHaveBeenCalled();
    expect(browser.pushManager.subscribe.mock.calls[0][0].userVisibleOnly).toBe(true);
    await waitFor(() => expect(toggle.checked).toBe(true));
    browser.pushManager.getSubscription.mockResolvedValue(browser.subscription);
    fireEvent.click(toggle);
    await waitFor(() => expect(notificationsApi.pushUnsubscribe).toHaveBeenCalledWith("https://fcm.googleapis.com/fcm/send/abc"));
    expect(browser.subscription.unsubscribe).toHaveBeenCalled();
  });

  it("drops the browser subscription when the server refuses it", async () => {
    const browser = installBrowser();
    vi.mocked(notificationsApi.pushConfig).mockResolvedValue(ON);
    vi.mocked(notificationsApi.pushSubscribe).mockRejectedValue(new Error("Địa chỉ đăng ký không thuộc dịch vụ đẩy được hỗ trợ."));
    render(<PushNotificationToggle />);
    fireEvent.click(await screen.findByRole("switch"));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(browser.subscription.unsubscribe).toHaveBeenCalled();
  });

  it("does nothing when permission is refused", async () => {
    const browser = installBrowser();
    browser.NotificationStub.requestPermission.mockResolvedValue("denied");
    vi.mocked(notificationsApi.pushConfig).mockResolvedValue(ON);
    render(<PushNotificationToggle />);
    fireEvent.click(await screen.findByRole("switch"));
    expect(await screen.findByRole("alert")).toHaveTextContent("chưa cho phép");
    expect(browser.pushManager.subscribe).not.toHaveBeenCalled();
  });

  it("asks the server nothing while the feature is off, and says so", async () => {
    installBrowser();
    flags.on = false;
    render(<PushNotificationToggle />);
    expect(await screen.findByTestId("push-feature-off")).toHaveTextContent("chưa bật thông báo trên máy");
    expect(notificationsApi.pushConfig).not.toHaveBeenCalled();
  });
});
