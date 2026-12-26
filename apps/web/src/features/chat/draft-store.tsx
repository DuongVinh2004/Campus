"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";

// What people have typed, kept for the tab. Apart from RouteDraftChatPanel (route-drafts.tsx): every page uses this, only the
// assistant needs the chat panel and its Markdown renderer.

type DraftStore = {
  values: Map<string, unknown>;
  listeners: Set<() => void>;
  /** The drafts whose words are nowhere else, also while another page is on show: a reload loses them, so TypedTextGuard asks. */
  unsent: Set<string>;
  /** The drafts that say it themselves, saved or not: nobody has to guess from the box they were typed in. */
  spoken: Set<string>;
};
export const DraftContext = createContext<DraftStore | null>(null);
export const ActorContext = createContext<string | null>(null);
export const ChatDraftActor = ActorContext.Provider;

export function useTabDraftOwner() {
  return { enabled: useContext(DraftContext) !== null, scope: useContext(ActorContext) };
}

export function useActorRouteState<T>(scope: string | null, name: string, initial: T | (() => T)) {
  const store = useContext(DraftContext);
  const [local, setLocal] = useState<T>(initial);
  const key = store && scope ? JSON.stringify(["workspace", scope, name]) : null;
  const subscribe = useCallback((listener: () => void) => {
    store?.listeners.add(listener);
    return () => { store?.listeners.delete(listener); };
  }, [store]);
  const snapshot = useCallback(() => key && store?.values.has(key)
    ? store.values.get(key) as T : local, [key, store, local]);
  const value = useSyncExternalStore(subscribe, snapshot, () => local);
  const update: React.Dispatch<React.SetStateAction<T>> = useCallback(next => {
    if (!key || !store) { setLocal(next); return; }
    const current = store.values.has(key) ? store.values.get(key) as T : local;
    store.values.set(key, typeof next === "function" ? (next as (value: T) => T)(current) : next);
    store.listeners.forEach(listener => listener());
  }, [key, store, local]);
  return [value, update, snapshot] as const;
}

/** Says whether the draft `name` holds words that were not saved. It stays said when the page is left; the draft does too. */
export function useUnsentDraft(scope: string | null, name: string, unsent: boolean) {
  const store = useContext(DraftContext);
  useEffect(() => {
    if (!store || !scope) return;
    const key = JSON.stringify(["workspace", scope, name]);
    store.spoken.add(key);
    if (unsent) store.unsent.add(key); else store.unsent.delete(key);
  }, [store, scope, name, unsent]);
}

export function chatDraftActorScope(actor: { user_id?: string; subject_id?: string; roles: string[] } | null | undefined) {
  const id = actor?.user_id || actor?.subject_id;
  return id ? JSON.stringify([id, [...new Set(actor!.roles)].sort()]) : null;
}

// Tab memory only: no server submission, browser storage, or account-wide cache.
export function ChatDraftSessionProvider({ children }: { children: React.ReactNode }) {
  const store = useRef<DraftStore>({ values: new Map(), listeners: new Set(), unsent: new Set(), spoken: new Set() });
  return <DraftContext.Provider value={store.current}>{children}</DraftContext.Provider>;
}
