"use client";

import React, { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { focusBack, placeOf, type Place } from "./focus";

interface AccessibleDialogProps {
  open: boolean;
  onClose: () => void;
  preventClose?: boolean;
  /** False when the dialog holds typed text a stray tap outside must not throw away. */
  closeOnBackdrop?: boolean;
  labelledBy: string;
  describedBy?: string;
  className?: string;
  testId?: string;
  children: React.ReactNode;
}

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled]):not([type='hidden'])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

// The dialogs on screen, the newest last: a confirm card can open over another dialog, and only the top one takes the keys.
const openDialogs: HTMLElement[] = [];

/** Where and when a dialog was last pressed. The second tap of a double tap lands on whatever stood behind the dialog the first one closed. */
let press = { x: 0, y: 0, at: -Infinity };
const DOUBLE_TAP_MS = 400;
function swallowSecondTap() {
  const first = press, left = DOUBLE_TAP_MS - (performance.now() - first.at);
  if (left <= 0) return;
  const swallow = (event: MouseEvent) => {
    if (!event.detail || Math.hypot(event.clientX - first.x, event.clientY - first.y) > 30) return; // the keyboard, or another place
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  window.addEventListener("click", swallow, true);
  window.setTimeout(() => window.removeEventListener("click", swallow, true), left);
}

/**
 * Small shared modal primitive for the prototype and UAT surfaces.
 * It keeps the background inert to keyboard users, moves focus into the
 * dialog (to the element marked data-autofocus, if any), traps Tab/Shift+Tab, closes on Escape and restores the trigger focus.
 */
export function AccessibleDialog({
  open,
  onClose,
  preventClose = false,
  closeOnBackdrop = true,
  labelledBy,
  describedBy,
  className = "",
  testId,
  children,
}: AccessibleDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);
  // Read while the dialog is first drawn: children that take focus by themselves do it before any effect here runs.
  const openerRef = useRef<Place | null | undefined>(undefined);
  if (!open) openerRef.current = undefined;
  else if (openerRef.current === undefined && typeof document !== "undefined") openerRef.current = placeOf(document.activeElement);
  const onCloseRef = useRef(onClose);
  const preventCloseRef = useRef(preventClose);

  useEffect(() => {
    onCloseRef.current = onClose;
    preventCloseRef.current = preventClose;
  }, [onClose, preventClose]);

  useEffect(() => {
    if (!open) return;

    const dialog = dialogRef.current;
    const overlay = overlayRef.current;
    if (!dialog || !overlay) return;
    // An opener that left the page together with an earlier dialog: that dialog has just put focus somewhere better.
    const held = placeOf(document.activeElement);
    const opener = openerRef.current?.element.isConnected || !held || dialog.contains(held.element) ? openerRef.current ?? null : held;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const background = Array.from(document.body.children)
      .filter((element): element is HTMLElement => element instanceof HTMLElement && element !== overlay)
      .map((element) => ({ element, wasInert: element.inert }));
    background.forEach(({ element }) => { element.inert = true; });

    const getFocusable = () => Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR))
      .filter((element) => element.getClientRects().length > 0 && !element.closest("[inert]"));

    const focusable = getFocusable();
    (dialog.querySelector<HTMLElement>("[data-autofocus]") || focusable[0] || dialog).focus();

    openDialogs.push(dialog);
    const handleKeyDown = (event: KeyboardEvent) => {
      if (openDialogs[openDialogs.length - 1] !== dialog) return;
      if (event.key === "Escape") {
        event.preventDefault();
        if (!preventCloseRef.current) {
          onCloseRef.current();
        }
        return;
      }

      if (event.key !== "Tab") return;

      const currentFocusable = getFocusable();
      if (currentFocusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }

      const first = currentFocusable[0];
      const last = currentFocusable[currentFocusable.length - 1];
      if (!dialog.contains(document.activeElement)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      openDialogs.splice(openDialogs.indexOf(dialog), 1);
      background.forEach(({ element, wasInert }) => { element.inert = wasInert; });
      document.body.style.overflow = previousOverflow;
      focusBack(opener);
      swallowSecondTap();
    };
  }, [open]);

  if (!open || typeof document === "undefined") return null;

  return createPortal((
    <div
      ref={overlayRef}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm animate-in fade-in"
      onMouseDownCapture={(event) => { press = { x: event.clientX, y: event.clientY, at: performance.now() }; }}
      onMouseDown={(event) => {
        if (closeOnBackdrop && !preventClose && event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        aria-describedby={describedBy}
        tabIndex={-1}
        data-testid={testId}
        className={`campus-dialog w-full max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-contain rounded-2xl border border-slate-200 bg-white text-slate-900 shadow-2xl dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 ${className}`}
      >
        {children}
      </div>
    </div>
  ), document.body);
}
