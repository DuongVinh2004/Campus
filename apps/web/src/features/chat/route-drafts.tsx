"use client";

import React, { useCallback, useContext, useSyncExternalStore } from "react";
import { Mascot } from "@/components/brand/Mascot";
import { ChatPanel, type ChatPanelProps } from "./ChatPanel";
import { ActorContext, DraftContext } from "./draft-store";
import { sessionLoginHref } from "./local-session";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { useShellActor } from "@/lib/shell-actor";

export { ChatDraftActor, ChatDraftSessionProvider, chatDraftActorScope, useActorRouteState, useTabDraftOwner } from "./draft-store";
export type DraftSendLifecycle = { created: (id: string) => boolean; accepted: () => void };
type PendingQuestion = { text: string };
const EMPTY_PENDING: readonly PendingQuestion[] = [];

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
  const asked = !key && typeof window !== "undefined" && !!new URLSearchParams(window.location.search).get("q")?.trim(); // typed on "Hôm nay": it comes back after the sign-in
  // While the app shell is still reading the account, only the outline of the chat is drawn, and only after a moment: a sign-in
  // card drawn first was turned into the chat later, which moved the whole panel (audit N7: CLS 0.18 on /chat). Each state has
  // its own key so the next one is drawn fresh instead of reusing, and moving, the element before it.
  if (!key && shell && !shell.loaded) return (
    <div key="checking" className="chat-checking">
      <div><Mascot pose="hello" size={112} /><p role="status">{t("chx.opening")}</p></div>
      <i className="campus-skeleton" aria-hidden="true" />
    </div>
  );
  if (!key) return (
    <div key="signed-out" className="chat-signed-out">
      <section className="campus-panel">
        <Mascot pose="hello" size={124} />
        <h1>{t("chx.title")}</h1>
        {/* Shown both while the account is checked and when nobody is signed in; "checking the account" beside a sign-in
            button read as two answers at once to a signed-out visitor, so one sentence now fits both. */}
        <p role="status">{t(asked ? "chx.needSignInAsked" : "chx.needSignIn")}</p>
        <a href={sessionLoginHref(asked ? undefined : "/chat")} className="fluent-btn-primary">{t("chx.signIn")}</a>
      </section>
    </div>
  );
  const update = (value: string) => {
    store.values.set(key, { text: value });
    if (value.trim()) store.unsent.add(key); else store.unsent.delete(key);
    store.listeners.forEach(listener => listener());
    props.onComposerChange?.(value);
  };
  const send = (content: string) => {
    store.unsent.delete(key);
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
