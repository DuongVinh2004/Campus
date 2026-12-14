"use client";

import React, { useEffect, useState } from "react";
import { proceduresApi, type ProcedureRun } from "../../lib/procedures-api";
import { PROCEDURES_CHANGED } from "./ProcedureRunner";

const STATE: Record<string, string> = {
  STARTED: "Mới bắt đầu", COLLECTING: "Đang điền", BLOCKED: "Chưa đủ điều kiện", READY_FOR_PREVIEW: "Sẵn sàng xem trước",
  PREVIEWED: "Đã xem trước, chưa gửi", SUBMITTED: "Đã gửi", CANCELLED: "Đã hủy", EXPIRED: "Đã hết hạn",
};
const OPEN = new Set(["STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED"]);

/** "Thủ tục của tôi": the student's procedure runs, unfinished ones first, with a link to continue or to the ticket. */
export function MyProcedures({ currentRunId }: { currentRunId?: string }) {
  const [runs, setRuns] = useState<ProcedureRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showEnded, setShowEnded] = useState(false);
  useEffect(() => {
    let alive = true;
    const load = () => proceduresApi.list().then(r => { if (alive) { setRuns(r.items ?? []); setError(null); } })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : "Không tải được danh sách thủ tục."); });
    void load();
    // A run cancelled or sent above on the same page still showed as "Mới bắt đầu" until a reload.
    window.addEventListener(PROCEDURES_CHANGED, load);
    return () => { alive = false; window.removeEventListener(PROCEDURES_CHANGED, load); };
  }, []);
  if (error) return <p role="alert">{error}</p>;
  if (!runs) return <p role="status">Đang tải thủ tục của bạn…</p>;
  // Cancelled and expired runs are history: hidden unless asked for, so open and sent ones stay visible.
  const ended = runs.filter(r => r.state === "CANCELLED" || r.state === "EXPIRED").length;
  const ordered = [...runs].filter(r => showEnded || !(r.state === "CANCELLED" || r.state === "EXPIRED"))
    .sort((a, b) => Number(OPEN.has(b.state)) - Number(OPEN.has(a.state)));
  return (
    <section aria-labelledby="my-procedures" className="campus-card space-y-2">
      <h2 id="my-procedures">Thủ tục của tôi</h2>
      {ended > 0 && (
        <label className="flex min-h-11 items-center gap-2">
          <input type="checkbox" checked={showEnded} onChange={e => setShowEnded(e.target.checked)} /> Hiện cả {ended} thủ tục đã hủy hoặc hết hạn
        </label>
      )}
      {ordered.length === 0 ? <p>{runs.length === 0 ? "Bạn chưa bắt đầu thủ tục nào." : "Không có thủ tục đang làm hoặc đã gửi."}</p> : (
        <ul>
          {ordered.map(run => (
            <li key={run.id} aria-current={run.id === currentRunId ? "true" : undefined}>
              <strong>{run.title || run.procedure_id}</strong> · {STATE[run.state] ?? run.state}
              {run.ticket?.code && <> · mã hồ sơ {run.ticket.code}</>}
              {OPEN.has(run.state) && run.id !== currentRunId && <> · <a className="inline-flex min-h-6 items-center" href={`/services/procedures?run=${encodeURIComponent(run.id)}`}>Làm tiếp</a></>}
              {run.state === "SUBMITTED" && <> · <a className="inline-flex min-h-6 items-center" href="/tickets">Xem hồ sơ</a></>}
              {OPEN.has(run.state) && run.expires_at && <small> (hết hạn {new Date(run.expires_at).toLocaleDateString("vi-VN")})</small>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
