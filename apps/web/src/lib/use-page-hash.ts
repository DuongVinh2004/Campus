"use client";

import { useEffect, useEffectEvent } from "react";

/** Runs `follow` with the "#part" of the address: when the page is shown (a page kept in memory is shown again without being
 * made anew), when the part changes, and when a link to a part of this very page is pressed. next/link moves the address
 * without a "hashchange", so the press itself is read. */
export function usePageHash(follow: (hash: string) => void) {
  const run = useEffectEvent(follow);
  useEffect(() => {
    const changed = () => run(window.location.hash);
    const pressed = (event: MouseEvent) => {
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href*='#']") : null;
      if (link && link.origin === window.location.origin && link.pathname === window.location.pathname) run(link.hash);
    };
    changed();
    window.addEventListener("hashchange", changed);
    document.addEventListener("click", pressed);
    return () => { window.removeEventListener("hashchange", changed); document.removeEventListener("click", pressed); };
  }, []);
}
