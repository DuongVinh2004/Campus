"use client";

import React, { useEffect, useState } from "react";
import { CircleCheck } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { Field } from "@/components/shared/fields";
import { fullDate } from "@/lib/vn-date";
import { answerQualityApi, type VerificationReport } from "../../lib/answer-quality-api";
import { ApiClientError } from "../../lib/api/client";

const REASON_LABEL: Record<string, string> = {
  NUMBER_NOT_IN_SOURCE: "Số liệu không có trong nguồn", DATE_NOT_IN_SOURCE: "Ngày tháng không có trong nguồn", CODE_NOT_IN_SOURCE: "Mã không có trong nguồn",
  NEGATION_MISMATCH: "Ngược nghĩa phủ định so với nguồn", UNIT_NOT_CITED: "Không dẫn nguồn", UNIT_MISMATCH: "Sai đơn vị tính",
  SEMANTIC_UNSUPPORTED: "Nguồn không nói như vậy", SCOPE_MISMATCH: "Sai phạm vi (ngành, khóa)",
  DIRECTION_MISMATCH: "Ngược chiều giới hạn (tối đa, tối thiểu)", LAYOUT_NOT_PROVEN: "Vị trí trên sơ đồ chưa có căn cứ", UNVERIFIED: "Chưa xác minh được",
};
/**
 * The latest day's dropped statements against the average of the 7 days before it: a spike when it is more than twice that
 * average and at least MIN_SPIKE (a few drops on a quiet day are not a signal). Days with no row count as 0.
 */
export const MIN_SPIKE = 5;
export function rejectedSpike(daily: VerificationReport["daily_rejected"]): { day: string; count: number; average: number } | null {
  if (daily.length === 0) return null;
  const totals = new Map(daily.map(d => [d.day, Object.values(d.by_reason).reduce((a, b) => a + b, 0)]));
  const last = [...totals.keys()].sort().at(-1) as string;
  const count = totals.get(last) ?? 0;
  const start = new Date(`${last}T00:00:00Z`);
  let sum = 0;
  for (let i = 1; i <= 7; i++) {
    const day = new Date(start.getTime() - i * 86400000).toISOString().slice(0, 10);
    sum += totals.get(day) ?? 0;
  }
  const average = sum / 7;
  return count >= MIN_SPIKE && count > 2 * average ? { day: last, count, average: Math.round(average * 10) / 10 } : null;
}

const percent = (value: number | null) => (value === null ? "chưa có số liệu" : `${(Math.round(value * 1000) / 10).toLocaleString("vi-VN")}%`);

/** How many statements the verifier kept and dropped, and why. Counts only: no question, answer or person is behind these numbers. */
export function VerificationPanel() {
  const [days, setDays] = useState(30);
  const [report, setReport] = useState<VerificationReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let alive = true;
    setError(null);
    answerQualityApi.verification(days).then(r => { if (alive) { setReport(r); setError(null); } })
      .catch(e => {
        if (!alive) return;
        // The answer quality panel on the same page already tells a person without the role that these numbers are not theirs.
        if (e instanceof ApiClientError && e.problem.status === 403) { setDenied(true); return; }
        setError(e instanceof Error ? e.message : "Không tải được số liệu kiểm chứng.");
      });
    return () => { alive = false; };
  }, [days, turn]);

  if (denied) return null;

  const reasons = Object.entries(report?.rejected ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const most = reasons[0]?.[1] ?? 1;
  const spike = report && rejectedSpike(report.daily_rejected ?? []);
  return (
    <section aria-labelledby="verification-title" className="campus-panel">
      <div className="campus-panel-head"><h2 id="verification-title">Đối chiếu câu trả lời với nguồn</h2>
        <div className="kb-window"><Field label="Khoảng thời gian"><select value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>7 ngày</option><option value={30}>30 ngày</option></select></Field></div></div>
      <p className="campus-note">Trước khi trả lời, mỗi ý được so với nguồn. Ý nào nguồn không có thì bị bỏ đi.</p>
      {error && <AsyncState status="error" errorMessage={error} onRetry={() => setTurn(value => value + 1)} />}
      {!report && !error && <AsyncState status="loading" loadingMessage="Đang tải…" />}
      {report && (
        <>
          <div className="campus-figures">
            <div className="campus-figure"><span>Ý được giữ lại</span><strong>{report.statements.toLocaleString("vi-VN")}</strong><small>{percent(report.verbatim_share)} trùng nguyên văn với nguồn</small></div>
            <div className="campus-figure"><span>Ý bị bỏ</span><strong>{report.rejected_total.toLocaleString("vi-VN")}</strong><small>{report.rejected_share === null ? "Chưa có số liệu" : `${percent(report.rejected_share)} số ý được kiểm`}</small></div>
            <div className="campus-figure"><span>Ý phải đối chiếu nghĩa</span><strong>{report.semantic.toLocaleString("vi-VN")}</strong><small>Diễn đạt khác với nguồn</small></div>
          </div>
          {spike && <p role="status" className="campus-alert" data-tone="warning"><span><strong>Số ý bị bỏ tăng bất thường.</strong> Ngày {fullDate(spike.day)} có {spike.count.toLocaleString("vi-VN")} ý bị bỏ, hơn gấp đôi mức trung bình 7 ngày trước ({spike.average.toLocaleString("vi-VN")} ý mỗi ngày). Hãy rà nguồn mới phát hành hoặc thay đổi gần đây.</span></p>}
          {reasons.length === 0 ? <div className="campus-empty-state"><CircleCheck aria-hidden="true" /><p>Không có ý nào bị bỏ trong khoảng này.</p></div> : (
            <div><h3 className="kb-subhead">Vì sao bị bỏ</h3>
              <ul className="kb-bars">{reasons.map(([reason, n]) => <li key={reason}><strong>{REASON_LABEL[reason] ?? "Lý do khác"}</strong><span>{n} ý</span><i aria-hidden="true"><b style={{ width: `${Math.round(n / most * 100)}%` }} /></i></li>)}</ul></div>
          )}
        </>
      )}
    </section>
  );
}
