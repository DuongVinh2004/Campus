"use client";
import { useCallback, useEffect, useRef } from "react";
import { openedOver, stepBack } from "./history-guard";

type Along = Record<string, string | null | undefined>;

/**
 * One item of a list that takes the place of that list: it has its own address, so that a step back returns to the list instead of leaving the
 * page, and a reload shows the same item. `show` hears of a step back or forward (null: the list). `keeps`: the list only covers the item, with
 * all that was typed in it, when it closes. `along`: what else the address says about the item.
 *
 * What comes back writes the address: `over` false where the list stays beside the item, there a step back leaves the page as it always did.
 * An entry marked "spare" is a list with the same list right below it: what is opened then takes that entry.
 */
export function useOpened(name: string, show: (id: string | null, address: URLSearchParams) => void, { keeps = false, along = [] as readonly string[] } = {}) {
  const latest = useRef(show); latest.current = show;
  const others = useRef(along); others.current = along;
  useEffect(() => {
    const path = window.location.pathname;
    const pop = () => { if (window.location.pathname !== path) return; const address = new URLSearchParams(window.location.search); latest.current(address.get(name), address); };
    const letGo = openedOver(name, keeps);
    window.addEventListener("popstate", pop);
    return () => { letGo(); window.removeEventListener("popstate", pop); };
  }, [name, keeps]);
  return useCallback((id: string | null, { over = true, more = {} }: { over?: boolean; more?: Along } = {}) => {
    const url = new URL(window.location.href), now = url.searchParams.get(name), mark = (window.history.state as { opened?: string } | null)?.opened;
    if (now === id) return;
    if (id === null && mark === name) return stepBack();
    for (const key of [name, ...others.current]) { const value = key === name ? id : id && more[key]; if (value) url.searchParams.set(key, value); else url.searchParams.delete(key); }
    const address = url.pathname + url.search;
    if (id !== null && now === null && over && mark !== "spare") window.history.pushState({ opened: name }, "", address);
    else window.history.replaceState({ opened: id !== null && now === null && over ? name : mark }, "", address);
  }, [name]);
}
