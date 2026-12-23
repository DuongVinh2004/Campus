"use client";

import { createContext, useContext } from "react";
import type { AssistantRuntime } from "./unified-assistant-runtime";

// Apart from the provider (unified-assistant-runtime.tsx), which only the prototype build mounts: the app shell reads this on
// every page and must not bring the whole runtime with it.
export const AssistantRuntimeContext = createContext<AssistantRuntime | null>(null);

export function useUnifiedAssistant() {
  const value = useContext(AssistantRuntimeContext);
  if (!value) throw new Error("UnifiedAssistantProvider required");
  return value;
}
export function useOptionalUnifiedAssistant() { return useContext(AssistantRuntimeContext); }
