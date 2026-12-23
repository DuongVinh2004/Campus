import { useSyncExternalStore } from "react";

/** What a browser hands over when it is ready to install the site as an app (Chromium only). */
export interface InstallOffer extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

// The browser makes the offer once, soon after the first page has loaded, so it is kept here for the page that shows the button.
let offer: InstallOffer | null = null;
const watchers = new Set<() => void>();

function set(next: InstallOffer | null) {
  offer = next;
  watchers.forEach((notify) => notify());
}

/** Keeps the browser's offer from the start of the visit; returns how to stop. */
export function watchInstallOffer(): () => void {
  const onOffer = (event: Event) => { event.preventDefault(); set(event as InstallOffer); };
  const onInstalled = () => set(null);
  window.addEventListener("beforeinstallprompt", onOffer);
  window.addEventListener("appinstalled", onInstalled);
  return () => {
    window.removeEventListener("beforeinstallprompt", onOffer);
    window.removeEventListener("appinstalled", onInstalled);
    set(null);
  };
}

export function useInstallOffer(): InstallOffer | null {
  return useSyncExternalStore((notify) => { watchers.add(notify); return () => watchers.delete(notify); }, () => offer, () => null);
}

/** Shows the browser's own question. An offer works once, whatever the answer. */
export async function acceptInstallOffer(): Promise<void> {
  const current = offer;
  if (!current) return;
  await current.prompt();
  await current.userChoice;
  set(null);
}
