import type { KeyboardEvent } from "react";

/** The keys of a row of tabs (WAI-ARIA): left and right go round, Home and End to the ends, and the tab that opens takes the focus. */
export const tabKeys = <T,>(tabs: readonly T[], current: T, open: (next: T) => void) => (event: KeyboardEvent<HTMLElement>) => {
  const at = tabs.indexOf(current), last = tabs.length - 1;
  const next = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at === 0 ? last : at - 1, Home: 0, End: last }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  open(tabs[next]);
  event.currentTarget.querySelectorAll<HTMLElement>("[role=tab]")[next]?.focus();
};
