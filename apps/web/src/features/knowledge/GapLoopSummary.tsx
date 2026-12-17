"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { CLOSED_ACTIONS, GAP_DECIDED_EVENT, answerQualityApi, type AnswerQualityReport, type GapDecision, type StudentGapReports } from "../../lib/answer-quality-api";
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
    reportsWeek: (reports?.samples ?? []).filter((s) => new Date(s.at).getTime() >= since).length,
    refusalsWeek: clusters.reduce((sum, c) => sum + c.count_7d, 0),
  };
}

const STEPS = ["Đọc câu hỏi còn thiếu", "Thêm văn bản chính thức", "Duyệt và phát hành", "Ghi nhận đã xử lý kèm bản phát hành"];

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
  const tiles: [string, number | string, string][] = [
    ["Khoảng trống đang mở", numbers?.open ?? "…", "gap-loop-open"],
    ["Đã đóng trong 7 ngày", numbers?.closedWeek ?? "…", "gap-loop-closed"],
    ["Báo cáo mới của sinh viên (7 ngày)", numbers?.reportsWeek ?? "…", "gap-loop-reports"],
    ["Lần từ chối (7 ngày)", numbers?.refusalsWeek ?? "…", "gap-loop-refusals"],
  ];
  return (
    <section aria-labelledby="gap-loop-heading" aria-busy={!loaded} className="campus-panel space-y-4 p-4 sm:p-5" data-testid={loaded ? "gap-loop" : "gap-loop-loading"}>
      <h2 id="gap-loop-heading" className="text-lg font-semibold">Vòng bổ sung tri thức</h2>
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map(([label, value, testId]) => (
          <div key={testId} className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3">
            <dt className="text-xs font-medium text-[var(--text-secondary)]">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums" data-testid={loaded ? testId : undefined}>{value}</dd>
          </div>
        ))}
      </dl>
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--text-secondary)]" aria-label="Các bước đóng một khoảng trống">
        {STEPS.map((step, index) => (
          <li key={step} className="flex items-center gap-2">
            <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-primary-light)] font-semibold text-[var(--color-primary)]">{index + 1}</span>
            {index === 1 ? <Link className="inline-flex min-h-6 items-center underline" href="/knowledge/documents">{step}</Link> : <span>{step}</span>}
            {index < STEPS.length - 1 ? <span aria-hidden="true">→</span> : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
