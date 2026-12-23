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
  const { addToast } = useToast();
  useEffect(() => installMutationObserver(outcome => {
    // A toast repeats nothing: not the error already under the form, nor a success the page has just told in its own words.
    const before = outcome.kind === "success" ? visibleTexts(DONE) : [];
    window.setTimeout(() => {
      if (outcome.kind === "success") {
        if (!visibleTexts(DONE).some(text => !before.includes(text))) addToast(outcome.message, "success", 3500);
      } else if (!visibleTexts('[role="alert"]').some(text => text.includes(outcome.message))) addToast(outcome.message, "error", 7000);
    }, PAGE_SAYS_MS);
  }), [addToast]);
  return null;
}
