"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useShellActor } from "@/lib/shell-actor";
import { deskDraftKey } from "@/lib/signed-out";

type Drafts = Record<string, string>;

function read(key: string): Drafts {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(key) || "{}");
    return value && typeof value === "object" && !Array.isArray(value)
      ? Object.fromEntries(Object.entries(value as Drafts).filter(([, text]) => typeof text === "string")) : {};
  } catch { return {}; }
}

/** Unsent answers by case. They wait in this tab, under the officer's own account, until sent, emptied or signed out. */
export function useDeskDrafts(): [Drafts, (id: string, text: string) => void] {
  const actor = useShellActor()?.id;
  const [drafts, setDrafts] = useState<Drafts>({});
  const latest = useRef(drafts);
  useEffect(() => {
    if (!actor) return;
    latest.current = { ...read(deskDraftKey(actor)), ...latest.current }; // what was typed before the account was known wins
    setDrafts(latest.current);
  }, [actor]);
  const setDraft = useCallback((id: string, text: string) => {
    const next = { ...latest.current };
    if (text) next[id] = text; else delete next[id];
    latest.current = next;
    setDrafts(next);
    if (!actor) return;
    try {
      if (Object.keys(next).length) window.sessionStorage.setItem(deskDraftKey(actor), JSON.stringify(next));
      else window.sessionStorage.removeItem(deskDraftKey(actor));
    } catch { /* storage refused: the text still stays while this page is open */ }
  }, [actor]);
  return [drafts, setDraft];
}
