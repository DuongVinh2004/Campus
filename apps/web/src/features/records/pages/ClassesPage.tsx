"use client";

import React, { Suspense } from "react";
import { ROLE_LABELS } from "@/components/AppShell";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { useShellRole } from "@/lib/shell-actor";
import { ClassesHome } from "../ClassesHome";
import { Loading } from "../shared";

/** Read inside the shell, which knows the role. */
function ClassesTitle() {
  const role = useShellRole();
  return useT()(ROLE_LABELS[role ?? ""]?.classes ?? "nav.classes");
}
export function ClassesPageBody() {
  const t = useT();
  return <TrainingPage activeNav="classes" title={<ClassesTitle />} description={t("cls.lead")} feature="classes.workspace"><Suspense fallback={<Loading />}><ClassesHome /></Suspense></TrainingPage>;
}
