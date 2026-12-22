"use client";

import React, { createContext, useCallback, useContext, useRef, useState, useSyncExternalStore } from "react";
import { ChatPanel, type ChatPanelProps } from "./ChatPanel";
import { useT } from "@/lib/i18n";
import { useShellActor } from "@/lib/shell-actor";

type DraftStore = {
  values: Map<string, unknown>;
  listeners: Set<() => void>;
};
const DraftContext = createContext<DraftStore | null>(null);
const ActorContext = createContext<string | null>(null);
export const ChatDraftActor = ActorContext.Provider;
export type DraftSendLifecycle = { created: (id: string) => boolean; accepted: () => void };
type PendingQuestion = { text: string };
const EMPTY_PENDING: readonly PendingQuestion[] = [];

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

export function chatDraftActorScope(actor: { user_id?: string; subject_id?: string; roles: string[] } | null | undefined) {
  const id = actor?.user_id || actor?.subject_id;
  return id ? JSON.stringify([id, [...new Set(actor!.roles)].sort()]) : null;
}

// Tab memory only: no server submission, browser storage, or account-wide cache.
export function ChatDraftSessionProvider({ children }: { children: React.ReactNode }) {
  const store = useRef<DraftStore>({ values: new Map(), listeners: new Set() });
  return <DraftContext.Provider value={store.current}>{children}</DraftContext.Provider>;
}

export function RouteDraftChatPanel({ draftId, retainUntilAcknowledged = false, ...props }:
  Omit<ChatPanelProps, "onSendMessage"> & { draftId: string; retainUntilAcknowledged?: boolean;
    onSendMessage?: (content: string, lifecycle?: DraftSendLifecycle) => void }) {
  const store = useContext(DraftContext);
  const actor = useContext(ActorContext);
  const shell = useShellActor();
  const t = useT();
  const key = actor ? JSON.stringify([actor, draftId]) : null;
  const pendingKey = actor ? JSON.stringify(["chat-pending", actor, draftId]) : null;
  const subscribe = useCallback((listener: () => void) => {
    store?.listeners.add(listener);
    return () => { store?.listeners.delete(listener); };
  }, [store]);
  const snapshot = useCallback(() => {
    const value = key ? store?.values.get(key) : undefined;
    return typeof value === "string" ? value : value && typeof value === "object" && "text" in value
      && typeof value.text === "string" ? value.text : undefined;
  }, [store, key]);
  const saved = useSyncExternalStore(subscribe, snapshot, () => undefined);
  const pendingSnapshot = useCallback(() => pendingKey && store?.values.has(pendingKey)
    ? store.values.get(pendingKey) as readonly PendingQuestion[] : EMPTY_PENDING, [store, pendingKey]);
  const pending = useSyncExternalStore(subscribe, pendingSnapshot, () => EMPTY_PENDING);
  if (!store) return <ChatPanel {...props} />;
  // While the app shell is still reading the account, the area stays empty: a sign-in card drawn first was turned into the
  // chat a moment later, which moved the whole panel (audit N7: CLS 0.18 on /chat). Each state has its own key so the next
  // one is drawn fresh instead of reusing, and moving, the element before it.
  if (!key && shell && !shell.loaded) return (
    <div key="checking" className="h-full" role="status"><span className="sr-only">Đang mở trợ lý học vụ…</span></div>
  );
  if (!key) return (
    <div key="signed-out" className="chat-signed-out">
      <section className="campus-panel">
        <h1>Trợ lý học vụ</h1>
        {/* Shown both while the account is checked and when nobody is signed in; "checking the account" beside a sign-in
            button read as two answers at once to a signed-out visitor, so one sentence now fits both. */}
        <p role="status">Cần đăng nhập để hỏi trợ lý. Nếu bạn vừa đăng nhập, trang sẽ tự mở trong giây lát.</p>
        <a href="/login?redirect=%2Fchat" className="fluent-btn-primary">Đăng nhập để tiếp tục</a>
      </section>
    </div>
  );
  const update = (value: string) => {
    store.values.set(key, { text: value });
    store.listeners.forEach(listener => listener());
    props.onComposerChange?.(value);
  };
  const send = (content: string) => {
    if (!retainUntilAcknowledged) { props.onSendMessage?.(content); update(""); return; }
    let boundKey = key;
    let boundPendingKey = pendingKey!;
    const composerEntry = store.values.has(key) ? store.values.get(key) : { text: saved ?? props.initialDraft ?? content };
    store.values.set(key, composerEntry);
    const question: PendingQuestion = { text: content };
    const questions = (name: string) => store.values.get(name) as readonly PendingQuestion[] | undefined ?? EMPTY_PENDING;
    store.values.set(boundPendingKey, [...questions(boundPendingKey), question]);
    store.listeners.forEach(listener => listener());
    props.onSendMessage?.(content, {
      created(id) {
        const nextKey = JSON.stringify([actor, id]);
        if (nextKey === boundKey) return true;
        if (store.values.has(nextKey)) return false;
        const nextPendingKey = JSON.stringify(["chat-pending", actor, id]);
        store.values.set(nextKey, store.values.get(boundKey));
        store.values.set(boundKey, { text: "" });
        store.values.set(boundPendingKey, questions(boundPendingKey).filter(item => item !== question));
        store.values.set(nextPendingKey, [...questions(nextPendingKey), question]);
        boundKey = nextKey; boundPendingKey = nextPendingKey;
        store.listeners.forEach(listener => listener());
        return true;
      },
      accepted() {
        // Entry identity also protects a clear/retype with identical characters.
        if (store.values.get(boundKey) === composerEntry) store.values.set(boundKey, { text: "" });
        store.values.set(boundPendingKey, questions(boundPendingKey).filter(item => item !== question));
        store.listeners.forEach(listener => listener());
      },
    });
  };
  // After a failed send the question and what to do next are already in the conversation; this is for one that is no longer there.
  const shown = new Set(props.messages?.filter(message => message.role === "user").map(message => message.content));
  const unseen = pending.filter(question => !shown.has(question.text));
  const doubt = !props.isStreaming && unseen.length > 0 && <aside role="status" className="chat-doubt">
    <p>{t("chatx.pending")}</p>
    {unseen.map((question, index) => <blockquote key={index}>{question.text}</blockquote>)}
  </aside>;
  return <ChatPanel key="chat" {...props} composerNotice={doubt} composerValue={saved ?? props.initialDraft ?? ""} onComposerChange={update} onSendMessage={send} />;
}
