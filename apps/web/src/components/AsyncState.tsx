"use client";

import React, { type ReactNode, useEffect, useRef } from "react";
import { isSessionExpired } from "@/lib/api/session-message";
import { focusLost } from "@/components/shared/focus";
import { useT } from "@/lib/i18n";
import { useErrorWords } from "@/lib/shell-actor";
import { sessionLoginHref } from "@/features/chat/local-session";
import { AlertTriangle, Inbox, LockKeyhole, SearchX, WifiOff } from "lucide-react";

export type AsyncStatus = "loading" | "empty" | "zero-result" | "error" | "offline" | "stale" | "degraded" | "unauthorized" | "result-unknown" | "success";

export interface AsyncStateProps {
  status: AsyncStatus;
  loadingMessage?: string;
  emptyMessage?: string;
  errorMessage?: string;
  onRetry?: () => void;
  children?: ReactNode;
}

let askedAgain = 0; // when, for all of them: the one that shows the next failure may be drawn anew
const ANSWER_MS = 30_000; // no call waits longer, so a failure after that is another matter

/** What a page shows instead of its content (loading, nothing there, failed) or above it (old data, slow service). */
export function AsyncState({
  status,
  loadingMessage,
  emptyMessage,
  errorMessage,
  onRetry,
  children,
}: AsyncStateProps) {
  const t = useT();
  const said = useErrorWords(errorMessage);
  const retryRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (status === "success" || status === "empty") askedAgain = 0; // that try worked
    // Only after "Thử lại" that failed again, which took the pressed button away: a part that fails while the page opens must
    // not pull a keyboard past the rest of it.
    if (!retryRef.current || Date.now() - askedAgain > ANSWER_MS) return;
    askedAgain = 0;
    if (focusLost()) retryRef.current.focus({ preventScroll: true });
  }, [status]);

  const retry = (text: string) => onRetry && (
    <button ref={retryRef} type="button" className="fluent-btn-secondary" onClick={() => { askedAgain = Date.now(); onRetry(); }}>{text}</button>
  );

  switch (status) {
    case "success":
      return <>{children}</>;
    case "loading":
      return (
        <div role="status" aria-live="polite" className="campus-async-loading">
          <div aria-hidden="true">
            {[0, 1, 2].map(row => <span key={row} className="campus-skeleton animate-pulse" />)}
          </div>
          <p>{loadingMessage ?? t("asx.loading")}</p>
        </div>
      );
    case "empty":
      return <div role="status" aria-live="polite" className="campus-empty-state"><Inbox aria-hidden="true" /><p>{emptyMessage ?? t("asx.empty")}</p></div>;
    case "zero-result":
      return <div role="status" aria-live="polite" className="campus-empty-state"><SearchX aria-hidden="true" /><p>{t("asx.noMatch")}</p></div>;
    case "stale":
      return (
        <>
          <div role="status" aria-live="polite" className="campus-alert campus-async-note" data-tone="warning">
            <p>{t("asx.stale")}</p>
            {onRetry && <button type="button" onClick={onRetry} className="campus-text-button">{t("asx.reload")}</button>}
          </div>
          {children}
        </>
      );
    case "degraded":
      return (
        <>
          <div role="status" aria-live="polite" className="campus-alert campus-async-note" data-tone="warning">
            <p>{t("asx.slow")}</p>
          </div>
          {children}
        </>
      );
    case "unauthorized":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <LockKeyhole aria-hidden="true" />
          <h2>{t("asx.deniedTitle")}</h2>
          <p>{t("asx.denied")}</p>
        </div>
      );
    case "result-unknown":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <AlertTriangle aria-hidden="true" />
          <h2>{t("asx.unknownTitle")}</h2>
          <p>{t("asx.unknown")}</p>
          {retry(t("asx.check"))}
        </div>
      );
    case "offline":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <WifiOff aria-hidden="true" />
          <h2>{t("asx.offlineTitle")}</h2>
          <p>{t("asx.offline")}</p>
          {retry(t("asx.retry"))}
        </div>
      );
    case "error":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="danger">
          <AlertTriangle aria-hidden="true" />
          {!isSessionExpired(errorMessage) && <h2>{t("asx.errorTitle")}</h2>}
          <p>{said ?? t("asx.error")}</p>
          {/* Asking again without an account gets the same answer. */}
          {isSessionExpired(errorMessage) ? <a className="fluent-btn-primary" href={sessionLoginHref()}>{t("asx.signIn")}</a> : retry(t("asx.retry"))}
        </div>
      );
  }
}
