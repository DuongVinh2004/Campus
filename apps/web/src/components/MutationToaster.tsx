"use client";

import { useEffect } from "react";
import { useToast } from "./Toast";
import { installMutationObserver } from "@/lib/mutation-feedback";

/** Forms render their own message within a frame or two of the response; after this long the page has had its say. */
const PAGE_SAYS_MS = 300;

/** What the page itself says where the person is looking (toasts aside). */
function visibleTexts(selector: string): string[] {
  return [...document.querySelectorAll<HTMLElement>(selector)].filter(node => {
    if (node.closest(".toast-container")) return false;
    const box = node.getBoundingClientRect();
    return box.height > 0 && box.bottom > 0 && box.top < window.innerHeight;
  }).map(node => node.textContent ?? "");
}

const DONE = '[role="status"].case-ok, [role="status"][data-tone="success"]';

/** Shows a toast for the outcome of every write to the campus API (see lib/mutation-feedback). Renders nothing. */
export function MutationToaster() {
  const { addToast, dropErrors } = useToast();
  useEffect(() => installMutationObserver(outcome => {
    // A toast repeats nothing: neither an error nor a success the page has just told in its own words.
    const place = outcome.kind === "success" ? DONE : '[role="alert"]', before = visibleTexts(place);
    window.setTimeout(() => {
      if (visibleTexts(place).some(text => !before.includes(text) || (outcome.kind === "error" && text.includes(outcome.message)))) { if (outcome.kind === "success") dropErrors(); return; }
      addToast(outcome.message, outcome.kind, outcome.kind === "success" ? 3500 : 7000);
    }, PAGE_SAYS_MS);
  }), [addToast, dropErrors]);
  return null;
}
