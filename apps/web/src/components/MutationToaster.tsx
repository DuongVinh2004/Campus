"use client";

import { useEffect } from "react";
import { useToast } from "./Toast";
import { installMutationObserver } from "@/lib/mutation-feedback";

/** Shows a toast for the outcome of every write to the campus API (see lib/mutation-feedback). Renders nothing. */
export function MutationToaster() {
  const { addToast } = useToast();
  useEffect(() => installMutationObserver(outcome =>
    addToast(outcome.message, outcome.kind === "success" ? "success" : "error", outcome.kind === "success" ? 3500 : 7000)), [addToast]);
  return null;
}
