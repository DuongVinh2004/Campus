"use client";

// What was typed is not on the server yet: closing or reloading the page, following a link and going back or forward ask first.
import React, { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { guardHistory } from "@/lib/history-guard";
import { useT } from "@/lib/i18n";
import { onSaved } from "@/lib/mutation-feedback";

/** Inside a form whose fields keep their own text (a reason, an answer): leaving asks first once something was typed. */
export function KeepTyped() {
  const mark = useRef<HTMLSpanElement>(null);
  const [typed, setTyped] = useState(false);
  useEffect(() => {
    const form = mark.current?.closest("form");
    if (!form) return;
    const look = () => setTyped([...form.querySelectorAll<HTMLTextAreaElement | HTMLInputElement>("textarea, input[name]:not([type=radio], [type=checkbox])")].some(x => x.value.trim() !== x.defaultValue.trim()));
    form.addEventListener("input", look);
    return () => form.removeEventListener("input", look);
  }, []);
  useUnsaved(typed);
  return <span ref={mark} hidden />;
}

/** These pages keep what was typed themselves, in this tab, and show it again on return. */
const KEPT_BY_THE_PAGE = /^\/(chat|learning|knowledge\/sources)(\/|$)/;

/**
 * Every other box a person writes a paragraph in, wherever it stands: a new form is covered without having to remember this.
 * `data-keeps-text` marks a box whose text comes back by itself, `data-ask` one on the pages above whose text does not.
 */
export function TypedTextGuard() {
  const pathname = usePathname();
  const typed = useRef(new Map<HTMLTextAreaElement, string>());
  const [any, setAny] = useState(false);
  useEffect(() => {
    const before = new WeakMap<HTMLTextAreaElement, string>();
    const focus = (event: Event) => { if (event.target instanceof HTMLTextAreaElement && !before.has(event.target)) before.set(event.target, event.target.value); };
    const input = (event: Event) => {
      if (!(event.target instanceof HTMLTextAreaElement)) return;
      if (!typed.current.has(event.target)) typed.current.set(event.target, before.get(event.target) ?? "");
      setAny(true);
    };
    // Only the boxes whose words went out: approving one request says nothing about the reason being typed for another.
    const saved = (went: (text: string) => boolean) => {
      for (const box of [...typed.current.keys()]) if (!box.isConnected || went(box.value)) { before.set(box, box.value); typed.current.delete(box); }
      if (!typed.current.size) setAny(false);
    };
    document.addEventListener("focusin", focus);
    document.addEventListener("input", input, true);
    const letGo = onSaved(saved);
    return () => { document.removeEventListener("focusin", focus); document.removeEventListener("input", input, true); letGo(); };
  }, []);
  const unsent = () => [...typed.current].some(([box, was]) => box.isConnected && !!box.value.trim() && box.value.trim() !== was.trim()
    && !box.closest('[data-keeps-text], [hidden], [style*="display: none"]') && (!KEPT_BY_THE_PAGE.test(pathname ?? "") || !!box.closest("[data-ask]")));
  useUnsaved(any, unsent);
  return null;
}

/** A "yes" lets the page go: every other guard hears of the same click or step back, and none of them asks again. */
let passing = false;
function letPass(go: () => void | Promise<void>) {
  passing = true;
  // A step back or a new page is heard of a moment later, and may lead nowhere.
  void Promise.resolve(go()).finally(() => window.setTimeout(() => { passing = false; }, 1000));
}

const guards = new Set<{ look: () => boolean; ask: () => Promise<boolean> }>();

/** For a screen that leaves by itself (a search result, signing out): asks when something typed would be lost, then goes. */
export async function leaveBy(go: () => void | Promise<void>): Promise<void> {
  const holds = [...guards].reverse().find(guard => guard.look());
  if (!holds) await go();
  else if (await holds.ask()) letPass(go);
}

/**
 * Asks before the page is left while `dirty`; `still` looks again at that moment.
 * A `router.push` of the screen itself (after a save) is not asked about.
 */
export function useUnsaved(dirty: boolean, still?: () => boolean) {
  const confirm = useConfirm();
  const t = useT();
  const ask = useRef<() => Promise<boolean>>(async () => true);
  const look = useRef<() => boolean>(() => true);
  ask.current = () => confirm({ title: t("rec.leaveTitle"), description: t("rec.leaveText"), confirmLabel: t("rec.leaveYes"), cancelLabel: t("rec.leaveStay"), destructive: true });
  look.current = still ?? (() => true);
  useEffect(() => {
    if (!dirty) return;
    const here = window.location.pathname + window.location.search, href = window.location.href, state = window.history.state;
    const guard = { look: () => look.current(), ask: () => ask.current() };
    guards.add(guard);
    const unload = (event: BeforeUnloadEvent) => { if (!passing && look.current()) event.preventDefault(); };
    // Capture on the window: before React (and so Next's Link) hears of the click.
    const click = (event: MouseEvent) => {
      if (passing) return;
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = (event.target as Element | null)?.closest?.<HTMLAnchorElement>("a[href]");
      if (!link || (link.target && link.target !== "_self") || link.hasAttribute("download")) return;
      const to = new URL(link.href, window.location.href);
      if (to.origin !== window.location.origin || to.pathname + to.search === window.location.pathname + window.location.search) return;
      if (!look.current()) return;
      event.preventDefault();
      event.stopPropagation();
      void ask.current().then(yes => {
        if (!yes) return;
        letPass(() => { if (link.isConnected) link.click(); else window.location.assign(to.href); });
      });
    };
    // Back or forward has already moved: keep Next from drawing that page, put this one back, then ask.
    const pop = (event: PopStateEvent) => {
      if (passing || window.location.pathname + window.location.search === here || !look.current()) return false;
      event.stopImmediatePropagation();
      window.history.pushState(state, "", href);
      void ask.current().then(yes => { if (yes) letPass(() => window.history.back()); });
      return true;
    };
    const letGo = guardHistory(pop);
    const stop = () => {
      guards.delete(guard);
      window.removeEventListener("beforeunload", unload);
      window.removeEventListener("click", click, true);
      letGo();
    };
    window.addEventListener("beforeunload", unload);
    window.addEventListener("click", click, true);
    return stop;
  }, [dirty]);
}
