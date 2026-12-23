"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { useFeaturesLoaded } from "../../lib/features";
import { useT } from "../../lib/i18n";

export type Loaded<T> = { state: "loading" } | { state: "error" } | { state: "ready"; value: T };

export function useLoaded<T>(load: () => Promise<T>, active: boolean): [Loaded<T>, () => void] {
  const [result, setResult] = useState<Loaded<T>>({ state: "loading" });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (!active) return;
    let live = true;
    load().then((value) => { if (live) setResult({ state: "ready", value }); }).catch(() => { if (live) setResult({ state: "error" }); });
    return () => { live = false; };
  }, [active, load, turn]);
  return [result, useCallback(() => { setResult({ state: "loading" }); setTurn(n => n + 1); }, [])];
}

/** Whether it is known which cards are switched on. A server that does not say so in three seconds is taken at its defaults. */
export function useFlagsSettled(): boolean {
  const loaded = useFeaturesLoaded();
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (loaded) return;
    const timer = window.setTimeout(() => setLate(true), 3000);
    return () => window.clearTimeout(timer);
  }, [loaded]);
  return loaded || late;
}

export function LoadProblem({ text, onRetry }: { text: string; onRetry: () => void }) {
  const t = useT();
  return (
    <div className="today-empty" role="alert">
      <p>{text}</p>
      <button type="button" className="fluent-btn-secondary" onClick={onRetry}><RefreshCw size={16} aria-hidden="true" />{t("today.retry")}</button>
    </div>
  );
}

export function Rows({ n }: { n: number }) {
  return <div aria-hidden="true" className="today-skeleton">{Array.from({ length: n }, (_, i) => <span key={i} className="skeleton" />)}</div>;
}
