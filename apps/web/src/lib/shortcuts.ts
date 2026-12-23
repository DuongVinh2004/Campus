"use client";
import { useEffect, useRef } from "react";

const OFF_KEY = "campus247_shortcuts_off";

/** Single-key shortcuts can be switched off (WCAG 2.1.4): speech input and slips would otherwise trigger them. */
export function shortcutsOn(): boolean {
  try { return window.localStorage.getItem(OFF_KEY) !== "1"; } catch { return true; }
}
export function setShortcutsOn(on: boolean) {
  try { if (on) window.localStorage.removeItem(OFF_KEY); else window.localStorage.setItem(OFF_KEY, "1"); } catch { /* storage refused */ }
}

export function isTyping(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  return !!element && (element.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName));
}

/** Single keys of a page, by `event.key`. Nothing happens while the person types, holds a modifier or has a dialog open. */
export function useShortcuts(keys: Record<string, () => void>, enabled = true) {
  const latest = useRef(keys);
  useEffect(() => { latest.current = keys; });
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      if ((event.target as HTMLElement | null)?.closest?.('[role="tablist"], [role="listbox"], [role="menu"], [role="slider"], [role="grid"]')) return; // they use the arrows themselves
      const run = latest.current[event.key.length === 1 ? event.key.toLowerCase() : event.key];
      if (!run || !shortcutsOn() || document.querySelector('[role="dialog"][aria-modal="true"], [role="alertdialog"]')) return;
      event.preventDefault();
      run();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}

/** J and K in a list of cases: open the next or the previous one, keep its row in view and the keyboard on it. */
export function rowKeys(ids: string[], current: string | null, open: (id: string) => void, testIdPrefix: string): Record<string, () => void> {
  const go = (by: number) => {
    const at = current ? ids.indexOf(current) : -1;
    const next = ids[at < 0 ? 0 : at + by];
    if (!next) return;
    open(next);
    const row = document.querySelector<HTMLElement>(`[data-testid="${testIdPrefix}${CSS.escape(next)}"]`);
    row?.focus({ preventScroll: true });
    row?.scrollIntoView?.({ block: "nearest" });
  };
  return { j: () => go(1), k: () => go(-1) };
}
