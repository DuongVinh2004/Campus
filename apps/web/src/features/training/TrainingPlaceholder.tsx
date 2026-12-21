"use client";

import React from "react";
import { AppShell } from "../../components/AppShell";

/** Holds a menu entry of the training office module until its screen is built (docs/TIMETABLE_BUSINESS_PLAN_20261221.md
 * section 7, phases 3 and 4), so the link opens a page instead of a 404. */
export function TrainingPlaceholder({ activeNav, eyebrow, title }: { activeNav: string; eyebrow: string; title: string }) {
  return (
    <AppShell activeNav={activeNav}>
      <div className="campus-page space-y-6">
        <header className="campus-page-heading">
          <div data-eyebrow={eyebrow}>
            <h1>{title}</h1>
            <p>Đang xây dựng.</p>
          </div>
        </header>
      </div>
    </AppShell>
  );
}
