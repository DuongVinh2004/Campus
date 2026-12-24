"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { ROLE_LABELS } from "@/components/AppShell";
import { useT } from "@/lib/i18n";
import { useShellRole } from "@/lib/shell-actor";
import { ClassesHome } from "./ClassesHome";
import { GradeApprovals } from "./GradeApprovals";
import { Loading } from "./shared";
import { StudentRecords } from "./StudentRecords";
import { TranscriptHome } from "./TranscriptView";

/** Read inside the shell, which knows the role. */
function ClassesTitle() {
  const role = useShellRole();
  return useT()(ROLE_LABELS[role ?? ""]?.classes ?? "nav.classes");
}
export function ClassesPageBody() {
  const t = useT();
  return <TrainingPage activeNav="classes" title={<ClassesTitle />} description={t("cls.lead")} feature="classes.workspace"><Suspense fallback={<Loading />}><ClassesHome /></Suspense></TrainingPage>;
}
export function TranscriptPageBody() {
  const t = useT();
  return <TrainingPage activeNav="grades" title={t("nav.grades")} description={t("trs.lead")} feature="grades.transcript"><TranscriptHome /></TrainingPage>;
}
export function GradeApprovalsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="gradeApprovals" title={t("nav.gradeApprovals")} description="Duyệt, công bố bảng điểm và đặt cơ cấu điểm của học phần" feature="grades.book"><Suspense fallback={<Loading />}><GradeApprovals /></Suspense></TrainingPage>;
}
export function StudentRecordsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="studentRecords" title={t("nav.studentRecords")} description="Tìm một sinh viên để xem lớp, liên hệ và học phần" feature="grades.student_record"><Suspense fallback={<Loading />}><StudentRecords /></Suspense></TrainingPage>;
}
