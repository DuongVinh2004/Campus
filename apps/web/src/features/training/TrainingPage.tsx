"use client";

import React, { type ReactNode } from "react";
import { PowerOff } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { FeatureGate } from "../../lib/features";
import type { FeatureKey } from "../../lib/feature-registry.generated";

/** The frame of a training office page: app shell, heading, and the screen while its feature flag is on. */
export function TrainingPage({ activeNav, title, description, feature, children }:
  { activeNav: string; title: string; description: string; feature: FeatureKey; children: ReactNode }) {
  return (
    <AppShell activeNav={activeNav}>
      <div className="campus-page campus-training">
        <header className="campus-page-heading">
          <div>
            <h1>{title}</h1>
            <p>{description}</p>
          </div>
        </header>
        <FeatureGate feature={feature} fallback={
          <div role="status" className="campus-empty-state">
            <PowerOff aria-hidden="true" />
            <h2>Tính năng này đang tắt</h2>
            <p>Quản trị hệ thống có thể bật lại ở trang Quản lý tính năng.</p>
          </div>}>
          {children}
        </FeatureGate>
      </div>
    </AppShell>
  );
}
