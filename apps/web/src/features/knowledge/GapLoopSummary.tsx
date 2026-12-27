"use client";

import Link from "@/components/shared/PageLink";
import { CircleCheck, CircleHelp, Flag, MessageCircleOff, type LucideIcon } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
import { CLOSED_ACTIONS, GAP_DECIDED_EVENT, answerQualityApi, type AnswerQualityReport, type GapDecision, type StudentGapReports } from "../../lib/answer-quality-api";
import { AreaIcon } from "@/components/brand/page-mark";
import { gapReason } from "./gap-reasons";

const WEEK = 7 * 24 * 3600 * 1000;
const closedWithin = (decision: GapDecision | null | undefined, since: number) =>
  !!decision && CLOSED_ACTIONS.includes(decision.action) && new Date(decision.at).getTime() >= since;

export type LoopNumbers = { open: number; closedWeek: number; reportsWeek: number; refusalsWeek: number };

/** The numbers of the knowledge loop (core feature 3), from what the two quality endpoints already return. */
export function loopNumbers(quality: AnswerQualityReport | null, reports: StudentGapReports | null, now = Date.now()): LoopNumbers {
  const since = now - WEEK;
  const clusters = quality?.gaps.clusters ?? [];
  const groups = reports?.groups?.length ? reports.groups
    : (reports?.samples ?? []).map((s) => ({ question: s.question, count: 1, ids: [s.id], last_at: s.at, decision: s.decision ?? null, open: !(s.decision && CLOSED_ACTIONS.includes(s.decision.action)) }));
  const openClusters = clusters.filter((c) => gapReason(c.reason).addSource && !(c.decision && CLOSED_ACTIONS.includes(c.decision.action))).length;
  const openGroups = groups.filter((g) => g.open !== false).length;
  return {
    open: openClusters + openGroups,
    closedWeek: clusters.filter((c) => closedWithin(c.decision, since)).length + groups.filter((g) => closedWithin(g.decision, since)).length,
    reportsWeek: reports?.recent ?? (reports?.samples ?? []).filter((s) => new Date(s.at).getTime() >= since).length,
    refusalsWeek: clusters.reduce((sum, c) => sum + c.count_7d, 0),
  };
}

const STEPS = ["Đọc câu hỏi còn thiếu", "Thêm văn bản chính thức", "Duyệt và phát hành", "Ghi nhận đã xử lý"];

/** Where the loop stands this week, and the four steps that close a gap. Hidden for people who may not read the numbers. */
export function GapLoopSummary() {
  const [numbers, setNumbers] = useState<LoopNumbers | null>(null);
  // Until the first answer the panel shows its frame with "…", so the sections below do not jump when it fills.
  const [loaded, setLoaded] = useState(false);
  const load = useCallback(async () => {
    const [quality, reports] = await Promise.all([
      answerQualityApi.report(30).catch(() => null),
      answerQualityApi.studentReports().catch(() => null),
    ]);
    setNumbers(quality || reports ? loopNumbers(quality, reports) : null);
    setLoaded(true);
  }, []);
  useEffect(() => {
    void load();
    const reload = () => { void load(); };
    window.addEventListener(GAP_DECIDED_EVENT, reload);
    return () => window.removeEventListener(GAP_DECIDED_EVENT, reload);
  }, [load]);
  if (loaded && !numbers) return null;
  const tiles: [string, number | string, string, LucideIcon, string][] = [
    ["Còn thiếu câu trả lời", numbers?.open ?? "…", "gap-loop-open", CircleHelp, "knowledge"],
    ["Đã xử lý trong 7 ngày", numbers?.closedWeek ?? "…", "gap-loop-closed", CircleCheck, "grades"],
    ["Sinh viên báo thiếu, 7 ngày", numbers?.reportsWeek ?? "…", "gap-loop-reports", Flag, "schedule"],
    ["Không trả lời được, 7 ngày", numbers?.refusalsWeek ?? "…", "gap-loop-refusals", MessageCircleOff, "services"],
  ];
  return (
    <section aria-labelledby="gap-loop-heading" aria-busy={!loaded} className="campus-panel" data-testid={loaded ? "gap-loop" : "gap-loop-loading"}>
      <h2 id="gap-loop-heading">Bổ sung điều trợ lý còn thiếu</h2>
      <div className="campus-figures">
        {tiles.map(([label, value, testId, icon, area]) => (
          <div key={testId} className="campus-figure"><span>{label}</span><AreaIcon icon={icon} area={area} size={18} /><strong data-testid={loaded ? testId : undefined}>{value.toLocaleString("vi-VN")}</strong></div>
        ))}
      </div>
      <ol className="campus-steps" aria-label="Các bước bổ sung một câu trả lời">
        {STEPS.map((step, index) => (
          <li key={step}><span>{index + 1}</span>{index === 1 ? <Link plain href="/knowledge/documents">{step}</Link> : step}</li>
        ))}
      </ol>
    </section>
  );
}
