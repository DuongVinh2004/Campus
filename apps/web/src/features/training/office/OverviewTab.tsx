"use client";

// Tab 1: progress of the 14 steps for the chosen term, the deadlines (Điều 6.5, 6.6), the rounds and the sync state of
// the published plan. The step to do next leads; the steps that do not apply to this term are folded away.
import React from "react";
import { ArrowRight, Check, CircleAlert } from "lucide-react";
import { ROUND_KIND_LABEL, ROUND_STATE_LABEL, roundLate, roundState, trainingApi, viDate, viDateTime } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { Loading, LoadError, shortTerm, syncText, useLoad } from "../shared";
import { buildSteps, STEP_STATE_LABEL, type Step } from "../overview";

export const ROUND_TONE = { PLANNED: undefined, OPEN: "success", CLOSED: "neutral" } as const;

export function OverviewTab({ year, term, onOpenTab }: OfficeContext) {
  const key = term ? term.id : null;
  const sections = useLoad(key && `sections:${key}`, () => trainingApi.sections(term!.id));
  const sync = useLoad(key && `sync:${key}`, () => trainingApi.sync(term!.id));
  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  if (sections.loading) return <Loading label="Đang tính tiến độ…" />;
  if (sections.error) return <LoadError message={sections.error} onRetry={sections.reload} />;
  const rounds = term.rounds ?? [];
  const steps = buildSteps({ year, term, rounds, sections: sections.data ?? [] });
  const active = steps.filter(s => s.state !== "NA");
  const skipped = steps.filter(s => s.state === "NA");
  const done = active.filter(s => s.state === "DONE").length;
  const next = active.find(s => s.state !== "DONE");

  return (
    <div className="tr-cols">
      <section className="campus-panel" aria-label="Tiến độ học kỳ">
        <h2>Tiến độ {shortTerm(term.name || term.code)}</h2>
        <div className="tr-progress">
          <p><strong>{done}/{active.length}</strong> {next ? "bước đã xong" : "bước đã xong, không còn việc nào chờ"}</p>
          <div role="img" aria-label={`${done} trên ${active.length} bước đã xong`}><span style={{ width: `${(done / Math.max(active.length, 1)) * 100}%` }} /></div>
        </div>
        <ol className="tr-steps">
          {active.map(step => <StepRow key={step.no} step={step} next={step === next} onOpen={step.tab ? () => onOpenTab(step.tab!) : undefined} />)}
        </ol>
        {skipped.length > 0 && (
          <details className="campus-more">
            <summary>{skipped.length} bước khác, học kỳ này chưa cần đến</summary>
            <ul className="tr-skipped">{skipped.map(step => <li key={step.no}><strong>{step.title}</strong>{step.note && <span>{step.note}</span>}</li>)}</ul>
          </details>
        )}
      </section>
      <div className="tr-side">
        <section className="campus-panel" aria-label="Các đợt của học kỳ">
          <h2>Các đợt</h2>
          {rounds.length === 0 ? <p className="campus-note" data-testid="empty">Học kỳ chưa có đợt đăng ký nào.</p> : (
            <ul className="campus-lines">{rounds.map(r => {
              const state = roundState(r);
              return <li key={r.id}><strong>{ROUND_KIND_LABEL[r.kind]}</strong><span>{viDate(r.planned_from)} – {viDate(r.planned_to)}</span>
                <span className="campus-pill" data-tone={roundLate(r) ? "warning" : ROUND_TONE[state]}>{roundLate(r) ? "Quá ngày, chưa đóng" : ROUND_STATE_LABEL[state]}</span></li>;
            })}</ul>
          )}
          <button type="button" className="campus-text-button" onClick={() => onOpenTab("rounds")}>Xem các đợt</button>
        </section>
        <section className="campus-panel" aria-label="Lịch đã phát hành">
          <h2>Lịch đã phát hành</h2>
          {sync.loading ? <p className="campus-note" role="status">Đang kiểm tra…</p> : sync.error ? <p className="campus-field-error" role="alert">{sync.error}</p> : sync.data && (
            <>
              <p className="campus-note">{sync.data.total === 0 && term.status !== "FINALIZED" ? "Sinh viên và giảng viên có lịch cá nhân sau khi chốt danh sách lớp." : syncText(sync.data)}</p>
              {sync.data.errors.length > 0 && <p className="campus-field-error">Lỗi gần nhất: {sync.data.errors.join("; ")}</p>}
            </>
          )}
          {term.published_at && <p className="campus-note">Công bố lúc {viDateTime(term.published_at)}.</p>}
        </section>
      </div>
    </div>
  );
}

function StepRow({ step, next, onOpen }: { step: Step; next: boolean; onOpen?: () => void }) {
  return (
    <li data-state={step.state} data-next={next || undefined}>
      <span className="tr-step-mark" aria-hidden="true">{step.state === "DONE" ? <Check size={16} strokeWidth={3} /> : step.state === "LATE" ? <CircleAlert size={18} /> : null}</span>
      <div>
        <strong>{step.title}</strong>
        <span className="sr-only">{STEP_STATE_LABEL[step.state]}</span>
        <span>{step.who}{step.note ? `. ${step.note}` : "."} Căn cứ: {step.basis}.</span>
      </div>
      {step.state !== "DONE" && (
        <div className="tr-step-side">
          {step.due && <span data-late={step.state === "LATE" || undefined}>{step.state === "LATE" ? "Trễ hạn" : "Hạn"} {viDate(step.due)}</span>}
          {onOpen && <button type="button" className={next ? "fluent-btn-primary" : "campus-text-button"} onClick={onOpen}>{next ? <>Làm bước này<ArrowRight size={18} aria-hidden="true" /></> : <>Mở<span className="sr-only"> phần {step.title}</span></>}</button>}
        </div>
      )}
    </li>
  );
}
