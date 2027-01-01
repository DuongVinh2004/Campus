"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { useEffect, useState, type ReactNode } from "react";
import { PowerOff } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { AsyncState } from "../../components/AsyncState";
import { FeatureGate, refreshFeatures, useFeaturesLoaded } from "../../lib/features";
import { useT } from "../../lib/i18n";
import "@/lib/i18n/records";
import type { FeatureKey } from "../../lib/feature-registry.generated";

const FLAGS_WITHIN_MS = 8000;

/** In place of a page whose feature is off. The switches are read after the page has been drawn, so until then nothing is claimed. */
export function FeatureOff() {
  const t = useT();
  const loaded = useFeaturesLoaded();
  const [late, setLate] = useState(false);
  useEffect(() => { const timer = setTimeout(() => setLate(true), FLAGS_WITHIN_MS); return () => clearTimeout(timer); }, []);
  if (!loaded) return <AsyncState status={late ? "error" : "loading"} onRetry={() => void refreshFeatures()} />;
  return (
    <div role="status" className="campus-empty-state">
      <PowerOff aria-hidden="true" />
      <h2>{t("rec.offTitle")}</h2>
      <p>{t("rec.off")}</p>
    </div>
  );
}

/** The frame of a training office page: app shell, heading, and the screen while its feature flag is on. */
export function TrainingPage({ activeNav, title, description, feature, children }:
  { activeNav: string; title: ReactNode; description: ReactNode; feature: FeatureKey; children: ReactNode }) {
  return (
    <AppShell activeNav={activeNav}>
      <div className="campus-page campus-training">
        <header className="campus-page-heading">
          <div>
            <h1><PageMark />{title}</h1>
            <p>{description}</p>
          </div>
        </header>
        <FeatureGate feature={feature} fallback={<FeatureOff />}>{children}</FeatureGate>
      </div>
    </AppShell>
  );
}
