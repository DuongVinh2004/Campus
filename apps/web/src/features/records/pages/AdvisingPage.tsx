"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import { AdvisingHome } from "../Advising";
import { Loading } from "../shared";

export function AdvisingPageBody() {
  const t = useT();
  return <TrainingPage activeNav="advising" title={t("nav.advising")} description="Lớp hành chính được phân công và tình hình học tập của từng sinh viên." feature="advising.workspace"><Suspense fallback={<Loading />}><AdvisingHome /></Suspense></TrainingPage>;
}
