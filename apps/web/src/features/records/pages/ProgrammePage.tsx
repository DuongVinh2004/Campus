"use client";

import React from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { ProgrammeHome } from "../ProgrammeView";

export function ProgrammePageBody() {
  const t = useT();
  return <TrainingPage activeNav="programme" title={t("nav.programme")} description={t("prg.lead")} feature="grades.programme"><ProgrammeHome /></TrainingPage>;
}
