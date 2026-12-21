"use client";

// Tab 1: progress of the 14 steps for the chosen term, the deadlines (Điều 6.5, 6.6), the rounds and the sync state of
// the published plan.
import React from "react";
import { ROUND_KIND_LABEL, ROUND_STATE_LABEL, roundState, trainingApi, viDate, viDateTime } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { Loading, LoadError, useLoad } from "../shared";
import { buildSteps, STEP_STATE_LABEL } from "../overview";

const TONE = { DONE: "text-green-700 dark:text-green-300", TODO: "", LATE: "text-red-700 dark:text-red-300 font-semibold", NA: "opacity-70" } as const;
const OUTBOX_LABEL: Record<string, string> = { MATERIALIZE: "Phát hành lịch", LEARNING_SYNC: "Lớp học liệu", NOTIFY: "Thông báo" };

export function OverviewTab({ year, term }: OfficeContext) {
  const key = term ? term.id : null;
  const sections = useLoad(key && `sections:${key}`, () => trainingApi.sections(term!.id));
  const sync = useLoad(key && `sync:${key}`, () => trainingApi.sync(term!.id));
  if (!term) return <NeedTerm term={term} />;
  if (sections.loading) return <Loading label="Đang tính tiến độ…" />;
  if (sections.error) return <LoadError message={sections.error} onRetry={sections.reload} />;
  const rounds = term.rounds ?? [];
  const steps = buildSteps({ year, term, rounds, sections: sections.data ?? [] });
  const done = steps.filter(s => s.state === "DONE").length;
  const applicable = steps.filter(s => s.state !== "NA").length;

  return (
    <div className="space-y-4">
      <section className="campus-card space-y-2" aria-label="Tiến độ 14 bước">
        <h2 className="text-base font-semibold">Tiến độ {term.name || term.code}: {done}/{applicable} bước áp dụng đã xong</h2>
        <table className="campus-table w-full text-sm">
          <thead><tr><th>#</th><th>Bước</th><th>Người làm</th><th>Hạn</th><th>Tình trạng</th><th>Căn cứ</th></tr></thead>
          <tbody>{steps.map(step => (
            <tr key={step.no} data-state={step.state}>
              <td>{step.no}</td>
              <td>{step.title}{step.note && <span className="block text-xs opacity-75">{step.note}</span>}</td>
              <td>{step.who}</td>
              <td>{step.due ? viDate(step.due) : "—"}</td>
              <td className={TONE[step.state]}>{STEP_STATE_LABEL[step.state]}</td>
              <td>{step.basis}</td>
            </tr>
          ))}</tbody>
        </table>
      </section>
      <section className="campus-card space-y-2" aria-label="Các đợt của học kỳ">
        <h2 className="text-base font-semibold">Các đợt</h2>
        {rounds.length === 0 ? <p className="text-sm" data-testid="empty">Học kỳ chưa có đợt nào.</p> : (
          <ul className="text-sm">{rounds.map(r => (
            <li key={r.id}>{ROUND_KIND_LABEL[r.kind]}: {viDate(r.planned_from)}–{viDate(r.planned_to)} · {ROUND_STATE_LABEL[roundState(r)]}</li>
          ))}</ul>
        )}
      </section>
      <section className="campus-card text-sm" aria-label="Đồng bộ lịch">
        <h2 className="text-base font-semibold">Đồng bộ lịch đã phát hành</h2>
        {sync.loading ? <p role="status">Đang kiểm…</p> : sync.error ? <p role="alert">{sync.error}</p> : sync.data ? (
          <>
            <p>{sync.data.total === 0 ? "Không còn việc chờ đồng bộ." : `Còn ${sync.data.total} việc chờ: `
              + Object.entries(sync.data.pending).map(([k, n]) => `${OUTBOX_LABEL[k] ?? k} ${n}`).join(", ")}</p>
            {sync.data.errors.length > 0 && <p className="text-red-700 dark:text-red-300">Lỗi gần nhất: {sync.data.errors.join("; ")}</p>}
          </>
        ) : null}
        {term.published_at && <p>Công bố lúc {viDateTime(term.published_at)}</p>}
      </section>
    </div>
  );
}
