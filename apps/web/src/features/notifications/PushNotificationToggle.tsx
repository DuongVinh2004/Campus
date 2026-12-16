"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BellRing } from "lucide-react";
import { notificationsApi, problemMessage, type PushConfig } from "@/lib/campus-ops-api";
import { useFeature, useFeaturesLoaded } from "@/lib/features";

/** The VAPID public key is URL-safe base64; PushManager wants the raw bytes. */
export function keyBytes(base64url: string): Uint8Array {
  const padded = (base64url + "===".slice((base64url.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  return Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
}

const supported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/**
 * Turn Web Push on or off for this browser. Shown only where the browser supports it; when the server has not turned it on,
 * says why instead of offering a switch that cannot work.
 */
export function PushNotificationToggle() {
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [subscribed, setSubscribed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  // Decided after mount: the server has no browser, and a different first render broke hydration (React #418).
  const [available, setAvailable] = useState<boolean | null>(null);
  // With the feature off the API answers 404; ask nothing and say so instead.
  const featureOn = useFeature("notifications.web_push");
  const featuresLoaded = useFeaturesLoaded();

  const load = useCallback(async () => {
    try {
      const value = await notificationsApi.pushConfig();
      setConfig(value);
      if (value.enabled) {
        const registration = await navigator.serviceWorker.ready;
        setSubscribed(Boolean(await registration.pushManager.getSubscription()));
      }
    } catch {
      setConfig({ enabled: false, public_key: null, subscriptions: 0, reason: "Không tải được cài đặt thông báo đẩy." });
    }
  }, []);

  useEffect(() => { setAvailable(supported()); }, []);
  useEffect(() => { if (available && featuresLoaded && featureOn) void load(); }, [available, featuresLoaded, featureOn, load]);

  // Loading sits in the same panel as every answer below, so the page does not jump when it arrives (audit 2026-12-17).
  const loading = <section className="campus-panel text-sm text-[var(--text-secondary)]" aria-label="Thông báo đẩy"><p role="status">Đang tải cài đặt thông báo đẩy…</p></section>;
  if (available === null || (available && !featuresLoaded)) return loading;
  if (!featureOn) {
    return (
      <section className="campus-panel text-sm text-[var(--text-secondary)]" aria-label="Thông báo đẩy" data-testid="push-feature-off">
        Nhà trường chưa bật thông báo đẩy. Mọi thông báo vẫn có trong hộp thư ứng dụng ở trên.
      </section>
    );
  }
  if (!available) {
    return (
      <section className="campus-panel text-sm text-[var(--text-secondary)]" aria-label="Thông báo đẩy">
        Trình duyệt này không hỗ trợ thông báo đẩy. Bạn vẫn xem được mọi thông báo trong hộp thư ứng dụng.
      </section>
    );
  }
  if (!config) return loading;

  const turnOn = async () => {
    setBusy(true); setMessage(null);
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setMessage({ ok: false, text: "Trình duyệt chưa cho phép hiện thông báo. Hãy cho phép trong cài đặt trang rồi thử lại." });
        return;
      }
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: keyBytes(config.public_key ?? "") as BufferSource,
      });
      const json = subscription.toJSON() as { endpoint?: string; keys?: { p256dh?: string; auth?: string } };
      try {
        setConfig(await notificationsApi.pushSubscribe({
          endpoint: json.endpoint ?? subscription.endpoint, keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" },
        }));
      } catch (error) {
        await subscription.unsubscribe().catch(() => undefined); // the server refused it: do not leave a dangling subscription
        throw error;
      }
      setSubscribed(true);
      setMessage({ ok: true, text: "Đã bật thông báo đẩy trên trình duyệt này." });
    } catch (error) {
      setMessage({ ok: false, text: problemMessage(error, "Không bật được thông báo đẩy.") });
    } finally {
      setBusy(false);
    }
  };

  const turnOff = async () => {
    setBusy(true); setMessage(null);
    try {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (subscription) {
        setConfig(await notificationsApi.pushUnsubscribe(subscription.endpoint));
        await subscription.unsubscribe();
      }
      setSubscribed(false);
      setMessage({ ok: true, text: "Đã tắt thông báo đẩy trên trình duyệt này." });
    } catch (error) {
      setMessage({ ok: false, text: problemMessage(error, "Không tắt được thông báo đẩy.") });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="campus-panel space-y-2" aria-labelledby="push-heading" data-testid="push-toggle">
      <h2 id="push-heading" className="flex items-center gap-2 text-base font-semibold text-[var(--text-primary)]">
        <BellRing className="h-4 w-4" aria-hidden="true" /> Thông báo đẩy
      </h2>
      {!config.enabled ? (
        <p className="text-sm text-[var(--text-secondary)]">{config.reason}</p>
      ) : (
        <>
          <p className="text-sm text-[var(--text-secondary)]">
            Nhận thông báo trên máy kể cả khi không mở ứng dụng. {config.privacy}
          </p>
          <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-3 text-sm font-medium">
            <input type="checkbox" role="switch" checked={subscribed} disabled={busy}
              onChange={() => void (subscribed ? turnOff() : turnOn())} className="h-5 w-5 accent-[var(--color-primary)]" />
            Bật thông báo đẩy trên trình duyệt này
          </label>
        </>
      )}
      {message && (
        <p role={message.ok ? "status" : "alert"} className={`text-sm ${message.ok ? "text-[var(--text-secondary)]" : "text-[var(--color-danger)]"}`}>
          {message.text}
        </p>
      )}
    </section>
  );
}
