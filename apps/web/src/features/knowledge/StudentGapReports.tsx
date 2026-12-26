"use client";

import Link from "@/components/shared/PageLink";
import React, { useCallback, useEffect, useState } from "react";
import { MessageCircleQuestion } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { useT } from "@/lib/i18n";
import { whenIn } from "@/lib/vn-date";
import { ApiClientError } from "../../lib/api/client";
import { GAP_DECIDED_EVENT, answerQualityApi, type StudentGapGroup, type StudentGapReports as Reports } from "../../lib/answer-quality-api";
import { DecisionLine } from "./AnswerQualityPanel";
import { GapDecisionForm } from "./GapDecisionForm";

const FIRST = 5;

function Group({ group, onSaved }: { group: StudentGapGroup; onSaved: () => void }) {
  const t = useT();
  const [deciding, setDeciding] = useState(false);
  return (
    <li className="campus-entry" data-testid="student-report-group">
      <div className="campus-entry-what">
        <strong>{group.question}</strong>
        <span>{group.count > 1 ? `${group.count} báo cáo giống nhau, gần nhất ` : "Gửi "}{whenIn(group.last_at, t)}</span>
      </div>
      {group.decision ? <DecisionLine decision={group.decision} /> : null}
      {group.open !== false && !deciding && (
        <div className="campus-entry-actions">
          <Link href="/knowledge/documents" className="fluent-btn-secondary">Thêm nguồn</Link>
          <button type="button" className="fluent-btn-secondary" onClick={() => setDeciding(true)}>Ghi nhận xử lý</button>
        </div>
      )}
      {deciding ? (
        <GapDecisionForm defaultAction={group.decision ? "RESOLVED" : "NEEDS_SOURCE"} onCancel={() => setDeciding(false)} onSave={async (body) => {
          await answerQualityApi.decideReports(group.ids, body);
          setDeciding(false);
          window.dispatchEvent(new Event(GAP_DECIDED_EVENT));
          onSaved();
        }} />
      ) : null}
    </li>
  );
}

/**
 * Questions students chose to send with "Báo thiếu thông tin": redacted, kept 90 days, no name or account (P2). The most direct
 * signal of a missing source, so it comes first: add the source, publish, then record the release that answers it.
 */
export function StudentGapReports() {
  const [data, setData] = useState<Reports | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const [all, setAll] = useState(false);

  const load = useCallback(() => {
    let active = true;
    answerQualityApi.studentReports().then((value) => { if (active) { setData(value); setError(null); } }).catch((caught) => {
      if (!active) return;
      if (caught instanceof ApiClientError && caught.problem.status === 403) { setDenied(true); return; }
      setError("Không tải được các báo cáo của sinh viên.");
    });
    return () => { active = false; };
  }, []);
  useEffect(() => load(), [load]);

  if (denied) return null;
  const heading = <h2 id="student-reports-heading">Báo thiếu thông tin do sinh viên gửi</h2>;
  if (error) return (
    <section aria-labelledby="student-reports-heading" className="campus-panel" data-testid="student-reports-error">{heading}<AsyncState status="error" errorMessage={error} onRetry={load} /></section>
  );
  // Keep the heading in place while loading, so the panels below do not jump when the list arrives.
  if (!data) return (
    <section aria-labelledby="student-reports-heading" className="campus-panel" data-testid="student-reports-loading">
      {heading}
      {/* The list is often longer than a screen: the panels below wait off screen while it loads. */}
      <div className="min-h-[100dvh]"><AsyncState status="loading" loadingMessage="Đang tải…" /></div>
    </section>
  );
  const samples = Array.isArray(data.samples) ? data.samples : [];
  const groups: StudentGapGroup[] = Array.isArray(data.groups) && data.groups.length ? data.groups
    : samples.map((sample) => ({ question: sample.question, count: 1, ids: [sample.id], last_at: sample.at, decision: sample.decision ?? null }));
  const open = groups.filter((group) => group.open !== false);
  const closed = groups.filter((group) => group.open === false);
  return (
    <section aria-labelledby="student-reports-heading" className="campus-panel" data-testid="student-reports">
      {heading}
      <p className="campus-note">
        Sinh viên tự chọn gửi từng câu, đã ẩn số điện thoại, email và số căn cước, không kèm tên hay tài khoản. Giữ 90 ngày rồi tự xóa.
        {data.total > 0 ? ` Hiện có ${data.total} báo cáo${data.total > samples.length ? `, trong đó ${data.total - samples.length} báo cáo không giữ chữ vì có dạng mã cá nhân` : ""}.` : ""}
      </p>
      {samples.length === 0 ? (
        <div data-testid="student-reports-empty" className="campus-empty-state"><MessageCircleQuestion aria-hidden="true" /><h2>Chưa có báo cáo nào</h2></div>
      ) : (
        <>
          {open.length === 0
            ? <p data-testid="student-reports-all-closed" className="campus-alert" data-tone="success">Mọi câu hỏi được báo đều đã xử lý.</p>
            : <ul className="campus-entries" data-testid="student-reports-open">{(all ? open : open.slice(0, FIRST)).map((group) => <Group key={group.ids[0]} group={group} onSaved={load} />)}</ul>}
          {open.length > FIRST && !all && <button type="button" className="fluent-btn-secondary kb-all" onClick={() => setAll(true)}>Xem thêm {open.length - FIRST} câu hỏi</button>}
          {closed.length > 0 && (
            <details className="campus-more" data-testid="student-reports-closed">
              <summary>Đã xử lý ({closed.length})</summary>
              <ul className="campus-entries">{closed.map((group) => <Group key={group.ids[0]} group={group} onSaved={load} />)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
