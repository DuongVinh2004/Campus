"use client";

import React, { type ReactNode } from "react";
import { AppShell } from "../../components/AppShell";
import { FeatureGate } from "../../lib/features";
import type { FeatureKey } from "../../lib/feature-registry.generated";

/** The frame of a training office page: app shell, heading, and the screen while its feature flag is on. */
export function TrainingPage({ activeNav, eyebrow, title, description, feature, children }:
  { activeNav: string; eyebrow: string; title: string; description: string; feature: FeatureKey; children: ReactNode }) {
  return (
    <AppShell activeNav={activeNav}>
      <div className="campus-page campus-training space-y-6">
        <header className="campus-page-heading">
          <div data-eyebrow={eyebrow}>
            <h1>{title}</h1>
            <p>{description}</p>
          </div>
        </header>
        <FeatureGate feature={feature} fallback={<p role="status" className="campus-card text-sm">Tính năng này đang tắt. Quản trị hệ thống bật ở mục Cờ tính năng.</p>}>
          {children}
        </FeatureGate>
      </div>
    </AppShell>
  );
}
