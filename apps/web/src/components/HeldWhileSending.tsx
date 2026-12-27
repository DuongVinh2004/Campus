"use client";

import { useEffect } from "react";
import { onSending } from "@/lib/mutation-feedback";

type Box = HTMLInputElement | HTMLTextAreaElement;
interface Sending { parts: Element[]; boxes: Set<Box>; lists: Map<HTMLSelectElement, string>; answered: boolean }
const SETTLES_MS = 150; // the page empties its box right after the answer
const TEXT = "textarea, input:not([type=checkbox]):not([type=radio]):not([type=file])";
/** The keys that change a list, and those that change a tick; the others (Tab, Escape, F5, Ctrl+F) do what they always do. */
const TURNS_LIST = /^(.|Enter|Arrow.*|Home|End|Page.*)$/u, TURNS_TICK = /^( |Enter|Arrow.*)$/;
const CHOICE = "select, input[type=checkbox], input[type=radio], input[type=file], [aria-pressed], [role=radio], [role=checkbox], [role=switch], [role=option]";

/**
 * What is being sent stands still until the answer is there: words typed on meanwhile, or a choice changed, would be wiped with the ones
 * that went out, or left out without a word. That is the whole form that was sent, or the part of the page marked `data-one-save` around the
 * button; elsewhere the boxes whose words go out. They keep the focus and look the same, they only take nothing. A write that no button
 * started (a draft kept while one types) holds nothing. Renders nothing.
 */
export function HeldWhileSending() {
  useEffect(() => {
    let parts: Element[] = [], pressed = false; // the part of the page that is about to go out, and whether the last thing done was to press a button
    const asking = new Set<Element>(); // the part that was sent off last: the question before it is saved may still come
    const checked = new WeakMap<object, Element[]>(); // what was on its way with each check: a confirmation names the check it is for
    const going = new Set<Sending>();
    const asksFor = (at: Element | null) => { const card = at?.closest("[role=dialog], [role=alertdialog]"); return card ? [...asking].filter(part => !card.contains(part)) : []; };
    const press = (event: Event) => {
      const at = event.target instanceof Element ? event.target : null, before = asksFor(at), button = at?.closest("button, [role=button]");
      if (before.length) { parts = before; pressed = true; return; } // still the same sending
      const part = button?.closest("[data-one-save]");
      parts = part ? [part] : []; pressed = !!button;
      if (button) { asking.clear(); parts.forEach(one => asking.add(one)); }
    };
    const submit = (event: Event) => {
      const form = event.target instanceof Element ? event.target : null, before = asksFor(form);
      if (!before.length) asking.clear();
      parts = form ? [form, ...before] : before; pressed = true;
      if (form) asking.add(form);
    };
    const typing = () => { parts = []; pressed = false; };

    const held = new Map<Box, number>(); // by how many sendings
    // A page can shut a box itself meanwhile, until it knows what became of the sending: that one is not opened here.
    const shut = new Set<Box>();
    const seen = (changes: MutationRecord[]) => changes.forEach(({ target }) => {
      const box = target as Box;
      if (held.has(box)) { if (box.readOnly) shut.add(box); else shut.delete(box); }
    });
    const watch = new MutationObserver(seen);
    const hold = (box: Box, sending: Sending) => {
      if (sending.boxes.has(box) || (!held.has(box) && (box.readOnly || box.disabled))) return;
      sending.boxes.add(box);
      const times = held.get(box) ?? 0;
      held.set(box, times + 1);
      if (times) return;
      seen(watch.takeRecords());
      box.readOnly = true; box.setAttribute("data-held", "");
      watch.observe(box, { attributes: true, attributeFilter: ["readonly"] });
    };
    const release = (box: Box) => {
      const left = held.get(box)! - 1;
      if (left) { held.set(box, left); return; }
      seen(watch.takeRecords());
      held.delete(box); box.removeAttribute("data-held");
      if (!shut.delete(box)) box.readOnly = false;
      if (!held.size) watch.disconnect();
    };
    const letGo = onSending((went, mark, confirms) => {
      // The next step of something that was just answered is part of it, also when the person clicked elsewhere meanwhile.
      const step = [...going].filter(one => one.answered), before = confirms.flatMap(check => checked.get(check) ?? []);
      if (!pressed && !step.length && !before.length) return () => {};
      const sent = [...new Set([...(pressed ? parts : []), ...step.flatMap(one => one.parts), ...before])], sending: Sending = { parts: sent, boxes: new Set(), lists: new Map(), answered: false };
      going.add(sending); checked.set(mark, sent);
      for (const box of document.querySelectorAll<Box>(TEXT)) if (sent.some(part => part.contains(box)) || (!!box.value.trim() && went(box.value))) hold(box, sending);
      for (const list of sent.flatMap(part => [...part.querySelectorAll("select")])) sending.lists.set(list, list.value);
      return () => { sending.answered = true; window.setTimeout(() => { going.delete(sending); sending.boxes.forEach(release); }, SETTLES_MS); };
    });

    const holding = (at: Element) => [...going].filter(one => one.parts.some(part => part.contains(at)));
    /** A choice takes no click and no key; a list that the phone opens by itself gets its old choice back. */
    const choose = (event: Event) => {
      const at = event.target instanceof Element ? event.target.closest(CHOICE) : null, by = at ? holding(at) : [];
      if (!by.length) return;
      if (event instanceof KeyboardEvent && (event.ctrlKey || event.metaKey || !(at instanceof HTMLSelectElement ? TURNS_LIST : TURNS_TICK).test(event.key))) return;
      if (event.type === "mousedown" && !(at instanceof HTMLSelectElement)) return;
      if (at instanceof HTMLSelectElement) { const was = by.map(one => one.lists.get(at)).find(value => value !== undefined); if (was !== undefined) at.value = was; }
      event.preventDefault(); event.stopImmediatePropagation();
    };
    /** A line added to the form meanwhile takes no words either. */
    const enter = (event: Event) => { if (event.target instanceof Element && event.target.matches(TEXT)) holding(event.target).forEach(one => hold(event.target as Box, one)); };

    const choices = ["click", "mousedown", "keydown", "input", "change"];
    choices.forEach(name => window.addEventListener(name, choose, true));
    document.addEventListener("focusin", enter, true);
    document.addEventListener("click", press, true);
    document.addEventListener("submit", submit, true);
    document.addEventListener("input", typing, true);
    return () => {
      choices.forEach(name => window.removeEventListener(name, choose, true));
      document.removeEventListener("focusin", enter, true);
      document.removeEventListener("click", press, true); document.removeEventListener("submit", submit, true); document.removeEventListener("input", typing, true);
      watch.disconnect(); letGo();
    };
  }, []);
  return null;
}
