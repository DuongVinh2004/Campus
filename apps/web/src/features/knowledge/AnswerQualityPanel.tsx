"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { ApiClientError } from "../../lib/api/client";
import { CLOSED_ACTIONS, GAP_DECIDED_EVENT, answerQualityApi, type AnswerQualityReport, type GapCluster, type GapDecision } from "../../lib/answer-quality-api";
import { GapDecisionForm } from "./GapDecisionForm";
import { ACTION_LABEL, gapReason } from "./gap-reasons";

const TIME_ZONE = "Asia/Ho_Chi_Minh";

function day(iso: string): string {
  const value = new Date(iso);
  return Number.isNaN(value.getTime()) ? iso : new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, day: "2-digit", month: "2-digit" }).format(value);
}

/** A decision in one line: what, when, why and, once resolved, which release answers it. */
export function DecisionLine({ decision }: { decision: GapDecision }) {
  const closed = CLOSED_ACTIONS.includes(decision.action);
  return (
    <p className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
      <span className="campus-pill" data-tone={closed ? "success" : "warning"}>{closed ? "Đã đóng" : "Đang xử lý"}</span>
      <span>{ACTION_LABEL[decision.action]} ({day(decision.at)}): {decision.note}{decision.release_ref ? ` · bản phát hành ${decision.release_ref}` : ""}</span>
    </p>
  );
}

function Cluster({ cluster, onSaved }: { cluster: GapCluster; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const reason = gapReason(cluster.reason);
  const names = cluster.sources.map((s) => s.title ?? "Nguồn không còn trong bản phát hành").join("; ");
  return (
    <li data-testid={`gap-${cluster.cluster_key}`} className="campus-panel space-y-3 p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words font-semibold text-[var(--text-primary)]">{reason.label}</p>
          <p className="break-words text-xs text-[var(--text-secondary)]">{names ? `Nguồn liên quan: ${names}` : "Lần từ chối không chỉ tới nguồn nào"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {cluster.is_new_trend ? <span className="campus-pill" data-tone="warning">Mới tăng</span> : null}
          <span className="campus-pill" data-tone="neutral">{cluster.count} lần · {cluster.count_7d} trong 7 ngày · gần nhất {day(cluster.last_at)}</span>
        </div>
      </div>
      <p className="text-sm text-[var(--text-secondary)]">{reason.hint}</p>
      {cluster.decision ? <DecisionLine decision={cluster.decision} /> : null}
      <div className="flex flex-wrap gap-2">
        {reason.addSource ? <Link href="/knowledge/documents" className="fluent-btn-primary">Thêm nguồn</Link> : null}
        {!open ? <button type="button" onClick={() => setOpen(true)} className={reason.addSource ? "fluent-btn-secondary" : "fluent-btn-primary"}>Ghi nhận xử lý</button> : null}
      </div>
      {open ? (
        <GapDecisionForm defaultAction={reason.defaultAction} onCancel={() => setOpen(false)} onSave={async (body) => {
          await answerQualityApi.decide(cluster.cluster_key, body);
          setOpen(false);
          window.dispatchEvent(new Event(GAP_DECIDED_EVENT));
          onSaved();
        }} />
      ) : null}
    </li>
  );
}

export function AnswerQualityPanel() {
  const [report, setReport] = useState<AnswerQualityReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);

  const load = useCallback(async () => {
    try {
      setReport(await answerQualityApi.report(30));
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.problem.status === 403) setForbidden(true);
      else setError(caught instanceof ApiClientError ? caught.message : "Không tải được thống kê chất lượng câu trả lời.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (forbidden) return <p data-testid="quality-forbidden" role="alert" className="campus-panel p-4 text-sm">Chỉ quản trị tri thức mới xem được thống kê này.</p>;
  if (!report) {
    return error ? (
      <div data-testid="quality-error" role="alert" className="campus-panel space-y-3 p-4">
        <p className="text-sm">{error}</p>
        <button type="button" onClick={() => void load()} className="min-h-[44px] rounded-lg border px-4 text-sm">Thử lại</button>
      </div>
    ) : <p data-testid="quality-loading" role="status" className="campus-panel p-4 text-sm">Đang tải thống kê…</p>;
  }

  return (
    <div data-testid="quality-panel" className="space-y-6">
      <section aria-labelledby="gaps-heading" className="space-y-3">
        <header>
          <h2 id="gaps-heading" className="text-xl font-semibold">Câu hỏi bị từ chối</h2>
          <p className="text-sm text-[var(--text-secondary)]">
            Gom theo lý do và nguồn mà lần từ chối nhắc tới. Hệ thống không lưu nội dung câu hỏi hay người hỏi; chỉ hiện nhóm có từ {report.gaps.minimum_count} lần trong {report.gaps.days} ngày. Câu hỏi cụ thể nằm ở mục báo cáo của sinh viên phía trên.
          </p>
        </header>
        {report.gaps.clusters.length === 0 ? (
          <p data-testid="gaps-empty" className="campus-panel p-4 text-sm">Chưa có nhóm nào đủ số lần để hiển thị.</p>
        ) : (
          <ul className="space-y-3">{report.gaps.clusters.map((cluster) => <Cluster key={cluster.cluster_key} cluster={cluster} onSaved={() => void load()} />)}</ul>
        )}
      </section>
      <section aria-labelledby="rated-heading" className="space-y-3">
        <header>
          <h2 id="rated-heading" className="text-xl font-semibold">Nguồn bị đánh giá &quot;chưa hữu ích&quot;</h2>
          <p className="text-sm text-[var(--text-secondary)]">Chỉ liệt kê nguồn có ít nhất {report.minimum_votes} lượt đánh giá. Đây là gợi ý đọc lại nguồn, không phải kết luận nguồn sai.</p>
        </header>
        {report.sources.length === 0 ? (
          <p data-testid="rated-empty" className="campus-panel p-4 text-sm">Chưa có nguồn nào đủ lượt đánh giá.</p>
        ) : (
          <ul className="space-y-2">
            {report.sources.map((source) => (
              <li key={source.version_id} className="campus-panel p-4 text-sm">
                <p className="break-words font-medium">{source.title ?? "Nguồn không còn trong bản phát hành"}</p>
                <p className="text-xs text-[var(--text-secondary)]">{source.owner_unit ?? ""} · {source.not_helpful} chưa hữu ích / {source.helpful + source.not_helpful} đánh giá ({Math.round(source.share_not_helpful * 100)}%)</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
