"use client";

import { useEffect } from "react";
import { onSending } from "@/lib/mutation-feedback";

type Box = HTMLInputElement | HTMLTextAreaElement;
const SETTLES_MS = 150; // the page empties its box right after the answer

/**
 * What is being sent stands still until the answer is there: words typed on meanwhile would be wiped with the ones that went out, or left out
 * without a word. The boxes keep the focus and look the same, they only take no letters. A write that no button started (a draft kept
 * while one types) holds nothing. Renders nothing.
 */
export function HeldWhileSending() {
  useEffect(() => {
    let form: Element | null = null, pressed = false; // the form that was sent, and whether the last thing done was to press a button
    const press = (event: Event) => {
      const at = event.target instanceof Element ? event.target : null, asked = at?.closest("[role=dialog], [role=alertdialog]");
      if (asked && form && !asked.contains(form)) return; // the question before it goes out: still the same sending
      form = null; pressed = !!at?.closest("button, [role=button]");
    };
    const submit = (event: Event) => { form = event.target instanceof Element ? event.target : null; pressed = true; };
    const typing = () => { form = null; pressed = false; };
    const held = new Map<Box, number>(); // by how many sendings
    const release = (box: Box) => {
      const left = held.get(box)! - 1;
      if (left) { held.set(box, left); return; }
      held.delete(box); box.readOnly = false; box.removeAttribute("data-held");
    };
    const letGo = onSending(went => {
      if (!pressed) return () => {};
      const boxes = [...document.querySelectorAll<Box>("textarea, input")].filter(box =>
        (held.has(box) || (!box.readOnly && !box.disabled)) && (form?.contains(box) || (!!box.value.trim() && went(box.value))));
      for (const box of boxes) { held.set(box, (held.get(box) ?? 0) + 1); box.readOnly = true; box.setAttribute("data-held", ""); }
      return () => { window.setTimeout(() => boxes.forEach(release), SETTLES_MS); };
    });
    document.addEventListener("click", press, true);
    document.addEventListener("submit", submit, true);
    document.addEventListener("input", typing, true);
    return () => {
      document.removeEventListener("click", press, true); document.removeEventListener("submit", submit, true); document.removeEventListener("input", typing, true);
      letGo();
    };
  }, []);
  return null;
}
