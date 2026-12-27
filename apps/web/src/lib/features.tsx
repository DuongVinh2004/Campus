"use client";

import React, { useEffect, useSyncExternalStore } from "react";
import { FEATURE_DEFAULTS, PAGE_FEATURE, type FeatureKey } from "./feature-registry.generated";
import { featuresApi } from "./features-api";

/**
 * Runtime feature flags. The server (GET /v1/features) is the source of truth; until it answers, and whenever it cannot be reached,
 * the last value we saw is kept, and the registry default (generated at build time) is used when we saw none. That keeps the menu
 * from flickering and never hides everything because of one failed request.
 */
type Values = Record<string, boolean | string>;
const REFRESH_MS = 60_000;

/** `agents` is null until a server that reports agent switches answers: an agent's controls stay visible until then. */
interface Snapshot { values: Values; loaded: boolean; agents: Record<string, string> | null }
// What the server-rendered page was drawn with. The page hydrates in parts, and a part may hydrate after the flags were
// fetched: it must start from this snapshot too, or its HTML does not match.
const INITIAL: Snapshot = { values: { ...FEATURE_DEFAULTS }, loaded: false, agents: null };

let current = INITIAL;
let started = false;
// Other component tests script `fetch` call by call; an extra request from the menu would shift their mocks, so tests opt in.
let autoFetch = process.env.NODE_ENV !== "test";
export function enableFeatureFetchForTests() { autoFetch = true; }
const listeners = new Set<() => void>();

function emit() { listeners.forEach(listener => listener()); }

export async function refreshFeatures(): Promise<void> {
  try {
    const snapshot = await featuresApi.snapshot();
    current = { values: { ...FEATURE_DEFAULTS, ...snapshot.features }, loaded: true, agents: snapshot.agents ?? null };
    emit();
  } catch {
    /* keep the last known values */
  }
}

// Every part of a page that reads a flag calls start() when it mounts, a dozen of them on "Hôm nay": one request answers them all.
let starting = false;

function start() {
  if (typeof window === "undefined" || !autoFetch) return;
  if (!current.loaded && !starting) {
    starting = true;
    void refreshFeatures().finally(() => { starting = false; });
  }
  if (started) return;
  started = true;
  window.setInterval(() => void refreshFeatures(), REFRESH_MS);
  window.addEventListener("focus", () => void refreshFeatures());
}

/** Test helper: back to registry defaults, nothing fetched yet. */
export function resetFeaturesForTests() {
  current = INITIAL;
  starting = false;
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

function useSnapshot(): Snapshot {
  useEffect(() => { start(); }, []);
  return useSyncExternalStore(subscribe, () => current, () => INITIAL);
}

/** True when the feature is on for the current user; the registry default while nothing has been fetched yet. */
export function useFeature(key: FeatureKey): boolean {
  const value = useSnapshot().values[key];
  return typeof value === "string" ? value !== "off" : Boolean(value);
}

/** The same answer for a list of keys known only at run time. */
export function useFeatureCheck(): (key: FeatureKey) => boolean {
  const { values } = useSnapshot();
  return key => typeof values[key] === "string" ? values[key] !== "off" : Boolean(values[key]);
}

/** Drawing a part of a page by its switch: false only once the server said the feature is off, so nothing flickers away and back. */
export function useFeatureSwitch(): (key: FeatureKey) => boolean {
  const { values, loaded } = useSnapshot();
  return key => !loaded || (typeof values[key] === "string" ? values[key] !== "off" : Boolean(values[key]));
}

/** Whether an address of ours leads to a page: false only once the server said the switch of that page is off. */
export function usePageOpen(): (href: string) => boolean {
  const on = useFeatureSwitch();
  return href => {
    if (!href.startsWith("/")) return true;
    const parts = href.slice(1).split(/[?#]/)[0].split("/");
    for (let n = parts.length; n > 0; n--) {
      const feature = PAGE_FEATURE[parts.slice(0, n).join("/")];
      if (feature) return on(feature);
    }
    return true;
  };
}

export function useFeatureValue(key: FeatureKey): boolean | string {
  return useSnapshot().values[key];
}

/** False only when the server said this AI agent is off; true before it answers, so a control never flickers away and back. */
export function useAgentEnabled(name: string): boolean {
  const { agents } = useSnapshot();
  return agents === null || (agents[name] ?? "off") !== "off";
}

export function useFeaturesLoaded(): boolean {
  return useSnapshot().loaded;
}

/** Whether a navigation key is shown: a nav key with no feature is always shown. */
export function useNavEnabled(navFeature: Record<string, FeatureKey>): (navKey: string) => boolean {
  const { values } = useSnapshot();
  return navKey => {
    const feature = navFeature[navKey];
    if (!feature) return true;
    const value = values[feature];
    return typeof value === "string" ? value !== "off" : value !== false;
  };
}

export function FeatureGate({ feature, fallback = null, children }: { feature: FeatureKey; fallback?: React.ReactNode; children: React.ReactNode }) {
  return useFeature(feature) ? <>{children}</> : <>{fallback}</>;
}
