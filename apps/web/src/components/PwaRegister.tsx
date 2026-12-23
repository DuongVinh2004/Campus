"use client";

import { useEffect } from "react";
import { useFeature, useFeaturesLoaded } from "@/lib/features";
import { watchInstallOffer } from "@/lib/pwa-install";

/** Asks every service worker of this site to forget its caches. Call it when a person signs out. */
export function clearPwaCaches(): void {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  navigator.serviceWorker.getRegistration().then((registration) => registration?.active?.postMessage({ type: "campus247:clear-caches" })).catch(() => undefined);
}

/** Takes the service worker of an earlier visit away, with what it kept. */
async function removePwa(): Promise<void> {
  const registration = await navigator.serviceWorker.getRegistration();
  if (!registration) return;
  await registration.unregister();
  if ("caches" in window) await Promise.all((await caches.keys()).filter((name) => name.startsWith("campus247-sw-")).map((name) => caches.delete(name)));
}

/**
 * Registers the service worker once the page has loaded, only in a secure context (https or localhost), or removes it when
 * the administrator switched the installable app (`web.pwa`) off. Renders nothing.
 */
export function PwaRegister() {
  const on = useFeature("web.pwa");
  const known = useFeaturesLoaded();
  useEffect(() => {
    if (typeof window === "undefined" || !window.isSecureContext || !("serviceWorker" in navigator)) return;
    if (!on) {
      if (known) void removePwa().catch(() => undefined);
      return;
    }
    const register = () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined); // a failed registration only means no offline page
    };
    if (document.readyState === "complete") register();
    else window.addEventListener("load", register, { once: true });
    return () => window.removeEventListener("load", register);
  }, [on, known]);
  useEffect(() => on ? watchInstallOffer() : undefined, [on]);
  return null;
}
