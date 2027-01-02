"use client";

import React, { createContext, useCallback, useContext, useId, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, ShieldQuestion } from "lucide-react";
import { AccessibleDialog } from "./AccessibleDialog";
import "@/lib/history-guard"; // read with the root layout, before the router listens

/** What will happen, without the sentence that only says the title once more ("Hủy đăng ký Toán rời rạc?" and "Hủy đăng ký Toán rời rạc."). */
export function beyondTitle(title: string, effects: string[]): string[] {
  const plain = (words: string) => words.trim().replace(/[?.!]+$/, "").toLowerCase();
  return effects.filter(line => plain(line) !== plain(title));
}

export interface ConfirmOptions {
  title: string;
  /** What will happen, in one or two sentences. */
  description?: ReactNode;
  /** Rows shown as a short summary (record, person, room, time...). */
  details?: { label: string; value: ReactNode }[];
  confirmLabel?: string;
  cancelLabel?: string;
  /** Red confirm button for deleting, cancelling, rejecting, withdrawing. */
  destructive?: boolean;
}

type Ask = (options: ConfirmOptions) => Promise<boolean>;
const ConfirmContext = createContext<Ask | null>(null);

/**
 * `const confirm = useConfirm(); if (!(await confirm({ title: "Đóng hồ sơ?" }))) return;`
 * Opens a floating card that the person must answer before an important action runs. Outside the provider (unit tests
 * of a single component) it answers yes, so components keep working where no shell is mounted.
 */
export function useConfirm(): Ask {
  return useContext(ConfirmContext) ?? (async () => true);
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [options, setOptions] = useState<ConfirmOptions | null>(null);
  const resolver = useRef<((value: boolean) => void) | null>(null);
  const titleId = useId();
  const descriptionId = useId();

  const ask = useCallback<Ask>(next => new Promise<boolean>(resolve => {
    resolver.current?.(false);
    resolver.current = resolve;
    setOptions(next);
  }), []);

  const answer = useCallback((value: boolean) => {
    resolver.current?.(value);
    resolver.current = null;
    setOptions(null);
  }, []);

  return (
    <ConfirmContext.Provider value={ask}>
      {children}
      {options && (
        <AccessibleDialog open onClose={() => answer(false)} labelledBy={titleId} describedBy={options.description ? descriptionId : undefined}
          className="campus-sheet confirm-card">
          <span className="confirm-mark" data-tone={options.destructive ? "danger" : undefined}>
            {options.destructive ? <AlertTriangle size={24} aria-hidden="true" /> : <ShieldQuestion size={24} aria-hidden="true" />}
          </span>
          <h2 id={titleId}>{options.title}</h2>
          {options.description && <div id={descriptionId} className="confirm-text">{options.description}</div>}
          {options.details && options.details.length > 0 && (
            <dl className="campus-facts confirm-facts">
              {options.details.map(row => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}
            </dl>
          )}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" autoFocus={options.destructive} onClick={() => answer(false)}>{options.cancelLabel ?? "Quay lại"}</button>
            <button type="button" autoFocus={!options.destructive} onClick={() => answer(true)} className={options.destructive ? "btn-danger" : "fluent-btn-primary"}>
              {options.confirmLabel ?? "Xác nhận"}
            </button>
          </div>
        </AccessibleDialog>
      )}
    </ConfirmContext.Provider>
  );
}
