"use client";

import React, { createContext, useCallback, useContext, useId, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, ShieldQuestion } from "lucide-react";
import { AccessibleDialog } from "./AccessibleDialog";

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
        <AccessibleDialog open onClose={() => answer(false)} labelledBy={titleId} describedBy={descriptionId}
          className="confirm-card relative w-full max-w-md rounded-2xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 text-[var(--text-primary)] shadow-2xl">
          <div className="flex items-start gap-3">
            <span className={`mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${options.destructive ? "bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300" : "bg-blue-100 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"}`}>
              {options.destructive ? <AlertTriangle size={18} aria-hidden="true" /> : <ShieldQuestion size={18} aria-hidden="true" />}
            </span>
            <div className="min-w-0 flex-1">
              <h2 id={titleId} className="text-base font-semibold">{options.title}</h2>
              <div id={descriptionId} className="mt-1 text-sm text-[var(--text-secondary)]">{options.description}</div>
            </div>
          </div>
          {options.details && options.details.length > 0 && (
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-xl bg-[var(--bg-subtle,rgba(0,0,0,0.03))] p-3 text-sm">
              {options.details.map(row => (
                <React.Fragment key={row.label}>
                  <dt className="text-[var(--text-secondary)]">{row.label}</dt>
                  <dd className="min-w-0 break-words font-medium">{row.value}</dd>
                </React.Fragment>
              ))}
            </dl>
          )}
          <div className="mt-6 flex items-center justify-end gap-3">
            <button type="button" className="fluent-btn-secondary" onClick={() => answer(false)}>{options.cancelLabel ?? "Quay lại"}</button>
            <button type="button" autoFocus onClick={() => answer(true)}
              className={options.destructive ? "btn-danger rounded-lg px-4 py-2 text-sm font-medium transition-colors" : "fluent-btn-primary"}>
              {options.confirmLabel ?? "Xác nhận"}
            </button>
          </div>
        </AccessibleDialog>
      )}
    </ConfirmContext.Provider>
  );
}
