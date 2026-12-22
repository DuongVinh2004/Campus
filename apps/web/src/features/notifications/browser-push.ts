/**
 * The push subscription belongs to the browser, the session to a person. These keep a shared browser from showing one
 * person's notification titles to the next.
 */
import { notificationsApi } from "@/lib/campus-ops-api";

/** `serviceWorker.ready` never settles without a worker; getRegistration answers either way. */
async function currentSubscription(): Promise<PushSubscription | null> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return null;
  const registration = await navigator.serviceWorker.getRegistration?.();
  return (await registration?.pushManager?.getSubscription()) ?? null;
}

/** Before sign-out, while the session can still remove the server's row. Never throws, never waits past `timeoutMs`. */
export async function removeBrowserPush(timeoutMs = 3000): Promise<void> {
  const removal = (async () => {
    const subscription = await currentSubscription();
    if (!subscription) return;
    // Side by side: a slow or refusing server must not keep the browser subscribed.
    await Promise.allSettled([subscription.unsubscribe(), notificationsApi.pushUnsubscribe(subscription.endpoint)]);
  })().catch(() => undefined);
  await Promise.race([removal, new Promise<void>((resolve) => { setTimeout(resolve, timeoutMs); })]);
}

/** With someone signed in: a subscription the server does not hold for them (an earlier session here) is dropped. */
export async function releaseForeignPush(): Promise<void> {
  try {
    const subscription = await currentSubscription();
    if (!subscription) return;
    // Only an explicit "not yours": a failed or unavailable check changes nothing.
    if ((await notificationsApi.pushCheck(subscription.endpoint)).mine === false) await subscription.unsubscribe();
  } catch { /* Asked again on the next page load. */ }
}
