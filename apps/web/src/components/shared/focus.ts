// Where focus goes back to after what held it has gone or cannot take it: the control itself, else the part of the page around it,
// so a keyboard or screen reader user is never dropped at the top of the document (WCAG 2.4.3).
import { useEffect, useRef, type RefObject } from "react";

export interface Place { element: HTMLElement; around: HTMLElement[] }

const REGION = "section, [role=dialog], [role=group], main";
const usable = (element: HTMLElement) => element.isConnected && !element.matches(":disabled") && !element.closest("[inert]");

export const focusLost = () => !document.activeElement || document.activeElement === document.body;

/** A form that closes takes the focused control along, and a button that waits is disabled: after `step` changed, focus that was lost goes to `to`. */
export function useFocusKept(step: unknown, to: RefObject<HTMLElement | null>) {
  const before = useRef(step);
  useEffect(() => {
    if (before.current === step) return;
    before.current = step;
    if (focusLost() && to.current && usable(to.current)) to.current.focus();
  }, [step, to]);
}

/** Taken while the control is still on the page: the parts around it cannot be found once it has been removed. */
export function placeOf(node: Element | null): Place | null {
  if (!(node instanceof HTMLElement) || node === document.body) return null;
  const around: HTMLElement[] = [];
  for (let part = node.parentElement?.closest<HTMLElement>(REGION); part; part = part.parentElement?.closest<HTMLElement>(REGION)) around.push(part);
  return { element: node, around };
}

let last: Place | null = null;
if (typeof window !== "undefined") window.addEventListener("focusin", event => { last = placeOf(event.target as Element); }, true);
/** The control in use now. A button that was pressed and waits for the answer is disabled, so the browser says that nothing is in use. */
export const placeInUse = () => focusLost() && last?.element.matches(":disabled") ? last : placeOf(document.activeElement);

/** The control that had focus last, when it is free again after a wait and nothing has focus. */
export const freeAgain = () => focusLost() && last && usable(last.element) ? last.element : null;

/** The control in use was taken off the page, and nothing has focus since: a button that only waits is still there and gets it back. */
export const focusGone = () => focusLost() && last !== null && !last.element.isConnected;

/** As `focusBack`, for a dialog that closes: the button that asked is free again a moment after a "no". */
export function focusBackSoon(place: Place | null, forMs = 300) {
  if (!place?.element.isConnected || !place.element.matches(":disabled")) { focusBack(place); return; }
  const until = Date.now() + forMs;
  const look = () => {
    if (typeof document === "undefined" || !focusLost()) return;
    if (usable(place.element) || Date.now() >= until) focusBack(place); else setTimeout(look, 20);
  };
  setTimeout(look, 0);
}

/** A panel that was drawn anew under the same name stands for the one that is gone. */
const standing = (part: HTMLElement) => {
  const name = part.getAttribute("aria-label");
  return usable(part) || !name ? part : [...document.querySelectorAll<HTMLElement>(REGION)].find(other => other.getAttribute("aria-label") === name) ?? part;
};

/**
 * After a write the page is drawn anew, once for the answer and once more for the list: while that goes on, focus that was dropped is
 * put back. Nothing is taken from somebody who has moved on.
 */
export function keepFocus(place: Place | null, forMs = 2500) {
  if (!place) return;
  const until = Date.now() + forMs;
  const look = () => {
    if (typeof document === "undefined") return;
    if (focusLost()) focusBack(place);
    if (Date.now() < until) setTimeout(look, 150);
  };
  setTimeout(look, 0);
}

export function focusBack(place: Place | null) {
  if (!place) return;
  if (usable(place.element)) { place.element.focus(); return; }
  const region = [...place.around.map(standing), document.querySelector<HTMLElement>("main")].find(part => part && usable(part));
  if (!region) return;
  if (!region.hasAttribute("tabindex")) region.tabIndex = -1;
  region.focus({ preventScroll: true });
}
