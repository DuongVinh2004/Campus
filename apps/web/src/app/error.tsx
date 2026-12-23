"use client";

import React from "react";
import { PageProblem } from "@/components/shared/PageProblem";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return <PageProblem onRetry={reset} />;
}
