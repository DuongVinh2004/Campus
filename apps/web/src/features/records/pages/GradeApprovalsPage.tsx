"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import { GradeApprovals } from "../GradeApprovals";
import { Loading } from "../shared";

export function GradeApprovalsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="gradeApprovals" title={t("nav.gradeApprovals")} description="Duyệt, công bố bảng điểm và đặt cơ cấu điểm của học phần." feature="grades.book"><Suspense fallback={<Loading />}><GradeApprovals /></Suspense></TrainingPage>;
}
