"use client";

// A whole page that could not be shown: what happened, and a way on. Used by the error and not-found pages.
import React, { type ReactNode } from "react";
import { SearchX, TriangleAlert } from "lucide-react";
import { useT } from "@/lib/i18n";

export function PageProblem({ missing, onRetry }: { missing?: boolean; onRetry?: () => void }) {
  const t = useT();
  const Icon: typeof SearchX = missing ? SearchX : TriangleAlert;
  const actions: ReactNode = onRetry && <>
    <button type="button" className="fluent-btn-primary" onClick={onRetry}>{t("asx.retry")}</button>
    <button type="button" className="fluent-btn-secondary" onClick={() => window.location.reload()}>{t("asx.reload")}</button>
  </>;
  return (
    <main className="offline" data-campus-ui="v2">
      <section role={missing ? undefined : "alert"}>
        <span className="offline-mark"><Icon size={30} aria-hidden="true" /></span>
        <h1>{t(missing ? "page.missingTitle" : "page.errorTitle")}</h1>
        <p>{t(missing ? "page.missingText" : "page.errorText")}</p>
        {actions}
        {/* A full load on purpose: after a crash or a new release the running page cannot be trusted to route. */}
        <a href="/">{t("page.home")}</a>
      </section>
    </main>
  );
}
