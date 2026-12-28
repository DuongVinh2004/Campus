"use client";

import { useEffect, useState } from "react";
import { asThisActor } from "./acting-as";

// A session lasts an hour, and goes on while somebody works here: typing a long answer sends nothing to the server, so the page has to
// say that somebody is still there. The server sets the last hour of the working day (domain/accounts/session_life.py).
const MINUTE = 60_000;
export const RENEW_WHEN_LEFT = 25 * MINUTE;
export const STILL_HERE = 20 * MINUTE;
export const WARN_WHEN_LEFT = 10 * MINUTE;

/** Renews the session of `actor` while the page is in use. Gives the time it ends once that is near and cannot be moved any more. */
export function useSessionKept(actor: string | undefined, secondsLeft: number | undefined): Date | null {
  const [ending, setEnding] = useState<Date | null>(null);
  useEffect(() => {
    setEnding(null);
    if (!actor || !secondsLeft) return;
    let ends = Date.now() + secondsLeft * 1000, last = Date.now(), asking = false, fixed = false, open = true;
    const touched = () => { last = Date.now(); };
    const look = async () => {
      const left = ends - Date.now();
      if (left <= 0) { setEnding(null); return; }
      if (!fixed && !asking && left < RENEW_WHEN_LEFT && Date.now() - last < STILL_HERE) {
        asking = true;
        try {
          const response = await fetch("/v1/auth/renew", { method: "POST", credentials: "include", cache: "no-store", headers: asThisActor(undefined) });
          const told = response.ok ? await response.json() as { renewed: boolean; seconds_left: number } : null;
          if (told) { ends = Date.now() + told.seconds_left * 1000; fixed = !told.renewed; }
          else if (response.status < 500 && response.status !== 429) fixed = true; // this session is no longer this page's to renew
        } catch { /* no connection: asked again in a minute */ } finally { asking = false; }
      }
      if (open) setEnding(fixed && ends - Date.now() < WARN_WHEN_LEFT ? new Date(ends) : null);
    };
    const timer = window.setInterval(() => void look(), MINUTE);
    const signs = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    signs.forEach(sign => window.addEventListener(sign, touched, { passive: true }));
    void look();
    return () => { open = false; window.clearInterval(timer); signs.forEach(sign => window.removeEventListener(sign, touched)); };
  }, [actor, secondsLeft]);
  return ending;
}
