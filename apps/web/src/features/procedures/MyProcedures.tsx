"use client";

import Link from "@/components/shared/PageLink";
import React, { useEffect, useState } from "react";
import { useT, type MessageKey } from "@/lib/i18n";
import { whenIn } from "@/lib/vn-date";
import { TICKET_TONE } from "@/lib/ticket-labels";
import { proceduresApi, type ProcedureRun } from "../../lib/procedures-api";
import { PROCEDURES_CHANGED } from "./ProcedureRunner";

const STATE: Record<string, { label: MessageKey; tone: string }> = {
  STARTED: { label: "proc.state.STARTED", tone: "info" }, COLLECTING: { label: "proc.state.COLLECTING", tone: "info" },
  BLOCKED: { label: "proc.state.BLOCKED", tone: "warning" }, READY_FOR_PREVIEW: { label: "proc.state.READY", tone: "info" },
  PREVIEWED: { label: "proc.state.READY", tone: "info" }, SUBMITTED: { label: "proc.state.SUBMITTED", tone: "success" },
  CANCELLED: { label: "proc.state.CANCELLED", tone: "neutral" }, EXPIRED: { label: "proc.state.EXPIRED", tone: "neutral" },
};
const OPEN = new Set(["STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED"]);
const isEnded = (run: ProcedureRun) => run.state === "CANCELLED" || run.state === "EXPIRED";

/** "Thủ tục của tôi": the student's procedure runs, unfinished ones first, with a link to continue or to the case. */
export function MyProcedures({ currentRunId }: { currentRunId?: string }) {
  const t = useT();
  const [runs, setRuns] = useState<ProcedureRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => proceduresApi.list().then(r => { if (alive) { setRuns(r.items ?? []); setError(null); } })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : t("proc.listError")); });
    void load();
    // A run cancelled or sent above on the same page still showed as "Mới bắt đầu" until a reload.
    window.addEventListener(PROCEDURES_CHANGED, load);
    return () => { alive = false; window.removeEventListener(PROCEDURES_CHANGED, load); };
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps -- t only words the error
  if (error) return <p role="alert" className="campus-alert" data-tone="danger">{error}</p>;
  if (!runs) return <p role="status" className="sr-only">{t("stx.5")}</p>;
  // Cancelled and expired runs are history: folded away, so open and sent ones stay visible.
  const ended = runs.filter(isEnded);
  const ordered = runs.filter(r => !isEnded(r)).sort((a, b) => Number(OPEN.has(b.state)) - Number(OPEN.has(a.state)));
  const row = (run: ProcedureRun) => {
    // Once sent, what counts is where the case stands: a case taken back or closed still read "Đã gửi".
    const sent = run.state === "SUBMITTED" ? run.ticket?.status as keyof typeof TICKET_TONE | undefined : undefined;
    const state = sent && sent in TICKET_TONE ? { label: `ticket.status.${sent}` as MessageKey, tone: TICKET_TONE[sent] } : STATE[run.state];
    const open = OPEN.has(run.state);
    const current = run.id === currentRunId;
    return (
      <li key={run.id} className="campus-entry" data-muted={isEnded(run) || undefined} aria-current={current ? "true" : undefined}>
        <div className="campus-entry-what">
          <strong>{run.title || t("proc.closed")}</strong>
          <small>{[run.ticket?.code, open && run.expires_at ? t("proc.expires", { when: whenIn(run.expires_at, t) }) : null].filter(Boolean).join(" · ")}</small>
        </div>
        <span className="campus-pill" data-tone={state?.tone ?? "neutral"}>{state ? t(state.label) : run.state}</span>
        {open && !current && <a className="fluent-btn-secondary" href={`/services/procedures?run=${encodeURIComponent(run.id)}`}>{t("proc.continue")}</a>}
        {run.state === "SUBMITTED" && <Link className="fluent-btn-secondary" href={run.ticket?.id ? `/tickets?id=${encodeURIComponent(run.ticket.id)}` : "/tickets"}>{t("proc.openCase")}</Link>}
      </li>
    );
  };
  return (
    <section aria-labelledby="my-procedures" className="campus-panel">
      <h2 id="my-procedures">{t("proc.mine")}</h2>
      {ordered.length === 0 ? <p className="case-none">{t(runs.length === 0 ? "proc.none" : "proc.noneOpen")}</p> : <ul className="campus-entries">{ordered.map(row)}</ul>}
      {ended.length > 0 && <details className="campus-more"><summary>{t("proc.ended", { n: ended.length })}</summary><ul className="campus-entries">{ended.map(row)}</ul></details>}
    </section>
  );
}
