"use client";

import React from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import { BoardWeek } from "../BoardWeek";

export function OverviewPageBody() {
  const t = useT();
  return <TrainingPage activeNav="overview" title={t("nav.overview")} description="Dạy, học, thi, điểm và hồ sơ trong tuần này." feature="overview.weekly"><BoardWeek /></TrainingPage>;
}
