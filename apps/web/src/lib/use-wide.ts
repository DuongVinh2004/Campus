"use client";
import { useCallback, useSyncExternalStore } from "react";

/** Whether the window is at least this wide. False on the server and where the browser cannot say, so the phone layout is the default. */
export function useWide(pixels: number): boolean {
  const query = `(min-width: ${pixels}px)`;
  const subscribe = useCallback((changed: () => void) => {
    const media = window.matchMedia?.(query);
    media?.addEventListener?.("change", changed);
    return () => media?.removeEventListener?.("change", changed);
  }, [query]);
  return useSyncExternalStore(subscribe, () => window.matchMedia?.(query)?.matches ?? false, () => false);
}
