"use client";

import React, { useCallback, useEffect, useState } from "react";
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
 * says so instead of offering a switch that cannot work (its technical reason is for the administrator, not for this page).
 */
export function PushNotificationToggle() {
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [subscribed, setSubscribed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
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
      setLoadFailed(true);
      setConfig({ enabled: false, public_key: null, subscriptions: 0, reason: "" });
    }
  }, []);

  useEffect(() => { setAvailable(supported()); }, []);
  useEffect(() => { if (available && featuresLoaded && featureOn) void load(); }, [available, featuresLoaded, featureOn, load]);

  const heading = <h3 id="push-heading">Thông báo trên máy</h3>;
  const loading = <section className="switches" aria-labelledby="push-heading">{heading}<p role="status">Đang tải cài đặt…</p></section>;
  if (available === null || (available && !featuresLoaded)) return loading;
  if (!featureOn) {
    return <section className="switches" aria-labelledby="push-heading" data-testid="push-feature-off">{heading}<p>Nhà trường chưa bật thông báo đẩy. Mọi thông báo vẫn có trong trang này.</p></section>;
  }
  if (!available) {
    return <section className="switches" aria-labelledby="push-heading">{heading}<p>Trình duyệt này không hiện được thông báo trên máy. Mọi thông báo vẫn có trong trang này.</p></section>;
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
    <section className="switches" aria-labelledby="push-heading" data-testid="push-toggle">
      {heading}
      {!config.enabled ? <p>{loadFailed ? "Không tải được cài đặt này. Hãy mở lại trang." : "Nhà trường chưa bật thông báo trên máy. Mọi thông báo vẫn có trong trang này."}</p> : (
        <ul>
          <li>
            <label htmlFor="push-switch"><strong>Bật trên trình duyệt này</strong><small>Nhận thông báo cả khi không mở Campus 24/7. {config.privacy}</small></label>
            <input id="push-switch" type="checkbox" role="switch" className="campus-switch" checked={subscribed} disabled={busy} onChange={() => void (subscribed ? turnOff() : turnOn())} />
          </li>
        </ul>
      )}
      {message && <p role={message.ok ? "status" : "alert"} className={message.ok ? "case-ok" : "campus-field-error"}>{message.text}</p>}
    </section>
  );
}
