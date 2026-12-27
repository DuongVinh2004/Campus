"use client";

// What was typed is not on the server yet: closing or reloading the page, following a link and going back or forward ask first.
import React, { useContext, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DraftContext } from "@/features/chat/draft-store";
import { guardHistory, moveOf, placeOnShow } from "@/lib/history-guard";
import { useT } from "@/lib/i18n";
import { onSaved } from "@/lib/mutation-feedback";

/** Inside a form whose fields keep their own text (a reason, an answer): leaving asks first once something was typed. */
export function KeepTyped() {
  const mark = useRef<HTMLSpanElement>(null);
  const [typed, setTyped] = useState(false);
  useEffect(() => {
    const form = mark.current?.closest("form");
    if (!form) return;
    const look = (event: Event) => form.contains(event.target as Node) && setTyped([...form.querySelectorAll<HTMLTextAreaElement | HTMLInputElement>("textarea, input[name]:not([type=radio], [type=checkbox])")].some(x => x.value.trim() !== x.defaultValue.trim()));
    window.addEventListener("input", look); // after the box itself, see `begin` below
    return () => window.removeEventListener("input", look);
  }, []);
  useUnsaved(typed);
  return <span ref={mark} hidden />;
}

/** These pages keep what was typed themselves, in this tab, and show it again on return. */
const KEPT_BY_THE_PAGE = /^\/(chat|learning|knowledge\/sources)(\/|$)/;

/**
 * Every other box a person writes a sentence or more in, wherever it stands: a new form is covered without having to remember this.
 * `data-keeps-text` marks a box whose text comes back by itself, `data-ask` one on the pages above whose text does not (`="switch"`: it does
 * after another page, but not after another item of the same one). All live in the memory of the tab: reloading or closing it asks as well,
 * but for `data-keeps-text="reload"`, a box the browser stores.
 */
export function TypedTextGuard() {
  const pathname = usePathname();
  const typed = useRef(new Map<Box, string>());
  const drafts = useContext(DraftContext), kept = drafts?.unsent; // drafts of pages that may not be on show any more
  const [any, setAny] = useState(0); // which bout of typing this is; 0: none
  useEffect(() => {
    const before = new WeakMap<Box, string>();
    const focus = (event: Event) => { if (isBox(event.target) && !before.has(event.target)) before.set(event.target, event.target.value); };
    let begins = false;
    const input = (event: Event) => {
      if (!isBox(event.target)) return;
      if (typed.current.has(event.target)) return;
      begins = ![...typed.current.keys()].some(box => box.isConnected); // it begins here, not where words that were let go of stood
      typed.current.set(event.target, before.get(event.target) ?? "");
    };
    // Only when the box itself has heard of the letter. A state set any earlier draws the page between two listeners, with whatever else was
    // waiting to be drawn, and React puts the old value back into a box it draws: on a busy page the first letter typed was gone.
    const begin = () => { if (begins) setAny(bout => bout + 1); begins = false; };
    // Only the boxes whose words went out: approving one request says nothing about the reason being typed for another.
    // The same words in two of them, sent with one button: the box nearest to that button went out, the other is still being written.
    let pressed: EventTarget[] = [];
    const press = (event: Event) => { if (!(event.target as Element | null)?.closest?.(".confirm-card")) pressed = event.composedPath(); };
    const near = (box: Element) => pressed.findIndex(up => up instanceof Element && up.contains(box));
    const saved = (went: (text: string) => boolean) => {
      const gone = [...typed.current.keys()].filter(box => went(box.value));
      const twins = gone.filter(box => gone.some(other => other !== box && box.isConnected && other.isConnected && words(other).includes(words(box)) && near(other) < near(box)));
      for (const box of gone) if (!twins.includes(box)) { before.set(box, box.value); typed.current.delete(box); }
      if (!typed.current.size && !kept?.size) setAny(0);
    };
    document.addEventListener("focusin", focus);
    document.addEventListener("input", input, true);
    window.addEventListener("input", begin);
    document.addEventListener("click", press, true);
    const letGo = onSaved(saved);
    return () => { document.removeEventListener("focusin", focus); document.removeEventListener("input", input, true); window.removeEventListener("input", begin); document.removeEventListener("click", press, true); letGo(); };
  }, [kept]);
  const unsent = (way: Way = "leave", within?: Element | null) => (way === "unload" && !!kept?.size) || [...typed.current].some(([old, was]) => {
    if (!words(old) || words(old) === flat(was)) return false;
    // A part shown again draws its boxes anew: the same words in one of them are still the ones that were typed.
    const box = old.isConnected ? old : [...document.querySelectorAll("textarea, input")].filter(isBox).find(other => !typed.current.has(other) && words(other) === words(old));
    if (box !== old && drafts && holds([...drafts.spoken].map(key => drafts.values.get(key)), words(old))) return false; // asked about above, unless it was saved
    if (!box) return way === "unload" && !!drafts && holds(drafts.values.values(), words(old)); // not on show, but its page would have shown it again
    if (box !== old) { typed.current.delete(old); typed.current.set(box, was); }
    return (!within || within.contains(box))
    && (way === "unload" ? !box.closest("[data-keeps-text=reload]")
      : !box.closest("[data-keeps-text]") && (!KEPT_BY_THE_PAGE.test(pathname ?? "") || !!box.closest(way === "switch" ? "[data-ask]" : "[data-ask]:not([data-ask=switch])")));
  });
  useUnsaved(any, unsent);
  return null;
}

/** A line that takes 200 letters or more is there for a sentence as well: a reason, a note, a title. Not a search, and not what signs a person in. */
type Box = HTMLTextAreaElement | HTMLInputElement;
const isBox = (target: unknown): target is Box => target instanceof HTMLTextAreaElement
  || (target instanceof HTMLInputElement && target.type === "text" && target.maxLength >= 200 && target.name !== "q" && !/username|password/.test(target.autocomplete));

const flat = (text: string) => text.replace(/\s+/g, " ").trim();
const words = (box: Box) => flat(box.value);
const holds = (values: Iterable<unknown>, text: string): boolean => [...values].some(value =>
  typeof value === "string" ? flat(value) === text : !!value && typeof value === "object" && holds(Object.values(value), text));

/** Another page, another part of this one, or the tab itself, and its memory with it. */
type Way = "leave" | "switch" | "unload";

/** A "yes" lets that one click or step back through: every other guard hears of it too, and none of them asks again. */
let passing: "" | "click" | "back" | "page" = "";
function letPass(way: "click" | "back" | "page", go: () => void | Promise<void>) {
  passing = way;
  const done = go();
  if (way === "click") passing = "page"; // heard by all by now; a link to a page of its own unloads this one a moment later
  void Promise.resolve(done).finally(() => window.setTimeout(() => { passing = ""; }, 1000)); // or it led nowhere
}

const guards = new Set<{ look: (way?: Way, within?: Element | null) => boolean; ask: () => Promise<boolean> }>();

/**
 * For a screen that leaves by itself (a search result, signing out) or puts another part of itself in the place of a form (a tab that is a
 * button, a term, the same form for another row): asks when something typed would be lost, then goes. `within`: only what stands there is.
 */
export async function leaveBy(go: () => void | Promise<void>, way: Way = "leave", within?: Element | null): Promise<void> {
  const stands = [...guards].reverse().find(guard => guard.look(way, within));
  if (!stands) await go();
  else if (await stands.ask()) letPass("page", go);
}

/**
 * Asks before the page is left while `dirty`; `still` looks again at that moment.
 * A `router.push` of the screen itself (after a save) is not asked about.
 */
export function useUnsaved(dirty: boolean | number, still?: (way?: Way, within?: Element | null) => boolean) {
  const confirm = useConfirm();
  const t = useT();
  const ask = useRef<() => Promise<boolean>>(async () => true);
  const look = useRef<(way?: Way, within?: Element | null) => boolean>(() => true);
  ask.current = () => confirm({ title: t("rec.leaveTitle"), description: t("rec.leaveText"), confirmLabel: t("rec.leaveYes"), cancelLabel: t("rec.leaveStay"), destructive: true });
  look.current = still ?? (() => true);
  useEffect(() => {
    if (!dirty) return;
    const first = window.location.pathname + window.location.search;
    const guard = { look: (way?: Way, within?: Element | null) => look.current(way, within), ask: () => ask.current() };
    guards.add(guard);
    const unload = (event: BeforeUnloadEvent) => { if (!passing && look.current("unload")) event.preventDefault(); };
    // Capture on the window: before React (and so Next's Link) hears of the click.
    const click = (event: MouseEvent) => {
      if (passing === "click") return;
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
        letPass("click", () => { if (link.isConnected) link.click(); else window.location.assign(to.href); });
      });
    };
    // Back or forward has already moved: keep Next from drawing that page, put this one back, then ask.
    const pop = (event: PopStateEvent) => {
      if (passing === "back") { window.setTimeout(() => { passing = ""; }); return false; }
      const { href, state } = placeOnShow(), here = new URL(href), to = window.location.pathname + window.location.search, way = moveOf(here, new URL(window.location.href));
      // The same page, or its tab in which the typing began.
      if (to === here.pathname + here.search || way === "close" || (way === "leave" && to === first && window.location.pathname === here.pathname) || !look.current(way)) return false;
      event.stopImmediatePropagation();
      window.history.pushState(state, "", href);
      void ask.current().then(yes => { if (yes) letPass("back", () => window.history.back()); });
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
