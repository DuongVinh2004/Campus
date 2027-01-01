"use client";

import React from "react";
import { TeachingChanges } from "@/features/training/TeachingChanges";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";

export function TeachingPageBody() {
  const t = useT();
  return <TrainingPage activeNav="teaching" title={t("nav.teaching")} description="Xin nghỉ một buổi dạy và xếp buổi dạy bù." feature="training.teaching_changes"><TeachingChanges /></TrainingPage>;
}
