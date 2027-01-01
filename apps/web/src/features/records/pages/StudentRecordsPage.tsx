"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { useT } from "@/lib/i18n";
import { StudentRecords } from "../StudentRecords";
import { Loading } from "../shared";

export function StudentRecordsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="studentRecords" title={t("nav.studentRecords")} description="Tìm một sinh viên để xem lớp, liên hệ và học phần." feature="grades.student_record"><Suspense fallback={<Loading />}><StudentRecords /></Suspense></TrainingPage>;
}
