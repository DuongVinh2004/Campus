"use client";

import React from "react";
import { useT } from "@/lib/i18n";

/**
 * How many a search or a filter left, told to somebody who cannot see the list change (WCAG 4.1.3). The sighted reader has the list
 * itself, so nothing is drawn. `count` is null while the list is still on its way: nothing is said then.
 */
export function ResultCount({ count, of }: { count: number | null; of?: string }) {
  const t = useT();
  return (
    <p aria-live="polite" aria-atomic="true" className="sr-only" data-result-count>
      {count === null ? "" : `${of ? `${of}: ` : ""}${count === 0 ? t("found.none") : t("found.count", { n: count })}`}
    </p>
  );
}
