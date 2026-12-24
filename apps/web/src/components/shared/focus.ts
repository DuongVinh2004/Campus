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

export function focusBack(place: Place | null) {
  if (!place) return;
  if (usable(place.element)) { place.element.focus(); return; }
  const region = [...place.around, document.querySelector<HTMLElement>("main")].find(part => part && usable(part));
  if (!region) return;
  if (!region.hasAttribute("tabindex")) region.tabIndex = -1;
  region.focus({ preventScroll: true });
}
