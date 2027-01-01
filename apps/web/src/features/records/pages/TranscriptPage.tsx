"use client";

import React from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { TranscriptHome } from "../TranscriptView";

export function TranscriptPageBody() {
  const t = useT();
  return <TrainingPage activeNav="grades" title={t("nav.grades")} description={t("trs.lead")} feature="grades.transcript"><TranscriptHome /></TrainingPage>;
}
