"use client";

import Link from "@/components/shared/PageLink";
import React, { useCallback, useEffect, useState } from "react";
import { MessageCircleQuestion, ThumbsUp } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { useT } from "@/lib/i18n";
import { fullDate, whenIn } from "@/lib/vn-date";
import { ApiClientError } from "../../lib/api/client";
import { CLOSED_ACTIONS, GAP_DECIDED_EVENT, answerQualityApi, type AnswerQualityReport, type GapCluster, type GapDecision } from "../../lib/answer-quality-api";
import { GapDecisionForm } from "./GapDecisionForm";
import { ACTION_LABEL, gapReason } from "./gap-reasons";

/** What was decided about a gap: the outcome, when and why; the release that answers it only as a code to look up. */
export function DecisionLine({ decision }: { decision: GapDecision }) {
  const closed = CLOSED_ACTIONS.includes(decision.action);
  return (
    <p className="campus-quote kb-decision">
      <span className="campus-pill" data-tone={closed ? "success" : "warning"}>{closed ? "Đã đóng" : "Đang xử lý"}</span>
      <span>{ACTION_LABEL[decision.action]} ({fullDate(decision.at)}): {decision.note}{decision.release_ref && <small> Bản phát hành {decision.release_ref}</small>}</span>
    </p>
  );
}

function Cluster({ cluster, onSaved }: { cluster: GapCluster; onSaved: () => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const reason = gapReason(cluster.reason);
  const names = cluster.sources.map((s) => s.title ?? "Nguồn không còn trong bản phát hành").join("; ");
  return (
    <li data-testid={`gap-${cluster.cluster_key}`} className="campus-entry">
      <div className="campus-entry-what">
        <strong>{reason.label}</strong>
        <span>{names ? `Nguồn liên quan: ${names}` : "Không gắn với nguồn nào"}</span>
        <span>{cluster.count.toLocaleString("vi-VN")} lần trong 30 ngày, {cluster.count_7d.toLocaleString("vi-VN")} lần trong 7 ngày qua. Gần nhất {whenIn(cluster.last_at, t)}.</span>
        <small>{reason.hint}</small>
      </div>
      {cluster.is_new_trend && <span className="campus-pill" data-tone="warning">Mới tăng</span>}
      {cluster.decision && <DecisionLine decision={cluster.decision} />}
      {!open && <div className="campus-entry-actions">
        {reason.addSource && <Link href="/knowledge/documents" className="fluent-btn-secondary">Thêm nguồn</Link>}
        <button type="button" onClick={() => setOpen(true)} className="fluent-btn-secondary">Ghi nhận xử lý</button>
      </div>}
      {open && (
        <GapDecisionForm defaultAction={reason.defaultAction} onCancel={() => setOpen(false)} onSave={async (body) => {
          await answerQualityApi.decide(cluster.cluster_key, body);
          setOpen(false);
          window.dispatchEvent(new Event(GAP_DECIDED_EVENT));
          onSaved();
        }} />
      )}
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

  if (forbidden) return <p data-testid="quality-forbidden" role="alert" className="campus-alert" data-tone="warning">Chỉ quản trị tri thức mới xem được thống kê này.</p>;
  if (!report) return (
    <div className="campus-panel" data-testid={error ? "quality-error" : "quality-loading"}>
      <AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang tải thống kê…" onRetry={() => void load()} />
    </div>
  );

  return (
    <div data-testid="quality-panel" className="kb-documents">
      <section aria-labelledby="gaps-heading" className="campus-panel">
        <h2 id="gaps-heading">Câu hỏi trợ lý không trả lời được</h2>
        <p className="campus-note">
          Gom theo lý do và nguồn liên quan. Hệ thống không lưu nội dung câu hỏi hay người hỏi, chỉ hiện nhóm có từ {report.gaps.minimum_count} lần trong {report.gaps.days} ngày.
        </p>
        {report.gaps.clusters.length === 0 ? (
          <div data-testid="gaps-empty" className="campus-empty-state"><MessageCircleQuestion aria-hidden="true" /><h2>Chưa có nhóm nào đủ số lần để hiển thị</h2></div>
        ) : (
          <ul className="campus-entries">{report.gaps.clusters.map((cluster) => <Cluster key={cluster.cluster_key} cluster={cluster} onSaved={() => void load()} />)}</ul>
        )}
      </section>
      <section aria-labelledby="rated-heading" className="campus-panel">
        <h2 id="rated-heading">Nguồn bị đánh giá “chưa hữu ích”</h2>
        <p className="campus-note">Chỉ tính nguồn có ít nhất {report.minimum_votes} lượt đánh giá. Đây là gợi ý để đọc lại, không phải kết luận nguồn sai.</p>
        {report.sources.length === 0 ? (
          <div data-testid="rated-empty" className="campus-empty-state"><ThumbsUp aria-hidden="true" /><h2>Chưa có nguồn nào đủ lượt đánh giá</h2></div>
        ) : (
          <ul className="kb-bars">
            {report.sources.map((source) => (
              <li key={source.version_id}>
                <strong>{source.title ?? "Nguồn không còn trong bản phát hành"}</strong>
                <span>{source.not_helpful} trong {source.helpful + source.not_helpful} lượt chưa hữu ích ({Math.round(source.share_not_helpful * 100)}%){source.owner_unit ? `, ${source.owner_unit}` : ""}</span>
                <i aria-hidden="true"><b style={{ width: `${Math.round(source.share_not_helpful * 100)}%` }} /></i>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
