"use client";

import React, { Suspense } from "react";
import { TrainingPage } from "@/features/training/TrainingPage";
import { ROLE_LABELS } from "@/components/AppShell";
import { useT } from "@/lib/i18n";
import { useShellRole } from "@/lib/shell-actor";
import { TeachingChanges } from "@/features/training/TeachingChanges";
import { AdvisingHome } from "./Advising";
import { BoardWeek } from "./BoardWeek";
import { ClassesHome } from "./ClassesHome";
import { ExamsHome } from "./ExamsHome";
import { GradeApprovals } from "./GradeApprovals";
import { ProgrammeHome } from "./ProgrammeView";
import { Loading } from "./shared";
import { StudentRecords } from "./StudentRecords";
import { TranscriptHome } from "./TranscriptView";

/** What the page of exams is about depends on who opens it. */
function ExamsLead() {
  return useT()(useShellRole() === "student" ? "exm.lead" : "exm.leadStaff");
}
export function ProgrammePageBody() {
  const t = useT();
  return <TrainingPage activeNav="programme" title={t("nav.programme")} description={t("prg.lead")} feature="grades.programme"><ProgrammeHome /></TrainingPage>;
}
export function AdvisingPageBody() {
  const t = useT();
  return <TrainingPage activeNav="advising" title={t("nav.advising")} description="Lớp hành chính được phân công và tình hình học tập của từng sinh viên" feature="advising.workspace"><Suspense fallback={<Loading />}><AdvisingHome /></Suspense></TrainingPage>;
}
export function ExamsPageBody() {
  const t = useT();
  return <TrainingPage activeNav="exams" title={t("nav.exams")} description={<ExamsLead />} feature="exams.lists"><Suspense fallback={<Loading />}><ExamsHome /></Suspense></TrainingPage>;
}
export function OverviewPageBody() {
  const t = useT();
  return <TrainingPage activeNav="overview" title={t("nav.overview")} description="Dạy, học, thi, điểm và hồ sơ trong tuần này" feature="overview.weekly"><BoardWeek /></TrainingPage>;
}
export function TeachingPageBody() {
  const t = useT();
  return <TrainingPage activeNav="teaching" title={t("nav.teaching")} description="Xin nghỉ một buổi dạy và xếp buổi dạy bù" feature="training.teaching_changes"><TeachingChanges /></TrainingPage>;
}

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
