"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { useShellRole } from "@/lib/shell-actor";
import { ExamsHome } from "../ExamsHome";
import { Loading } from "../shared";

/** What the page of exams is about depends on who opens it. */
function ExamsLead() {
  return useT()(useShellRole() === "student" ? "exm.lead" : "exm.leadStaff");
}
export function ExamsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="exams" title={t("nav.exams")} description={<ExamsLead />} feature="exams.lists"><Suspense fallback={<Loading />}><ExamsHome /></Suspense></TrainingPage>;
}
