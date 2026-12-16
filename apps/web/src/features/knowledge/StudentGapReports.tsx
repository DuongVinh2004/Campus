"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { ApiClientError } from "../../lib/api/client";
import { GAP_DECIDED_EVENT, answerQualityApi, type StudentGapGroup, type StudentGapReports as Reports } from "../../lib/answer-quality-api";
import { DecisionLine } from "./AnswerQualityPanel";
import { GapDecisionForm } from "./GapDecisionForm";

function Group({ group, onSaved }: { group: StudentGapGroup; onSaved: () => void }) {
  const [deciding, setDeciding] = useState(false);
  return (
    <li className="campus-panel space-y-2 p-4 text-sm" data-testid="student-report-group">
      <p className="break-words font-medium text-[var(--text-primary)]">{group.question}</p>
      <p className="text-xs text-[var(--text-secondary)]">
        {group.count > 1 ? `${group.count} báo cáo giống nhau · ` : ""}gần nhất {new Date(group.last_at).toLocaleString("vi-VN")}
      </p>
      {group.decision ? <DecisionLine decision={group.decision} /> : null}
      {group.open !== false && (
        <div className="flex flex-wrap gap-2">
          <Link href="/knowledge/documents" className="fluent-btn-primary">Thêm nguồn</Link>
          {!deciding ? <button type="button" className="fluent-btn-secondary" onClick={() => setDeciding(true)}>Ghi nhận xử lý</button> : null}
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
  if (error) return <p role="alert" data-testid="student-reports-error" className="campus-panel p-4 text-sm">{error}</p>;
  // Keep the heading in place while loading, so the panels below do not jump when the list arrives.
  if (!data) return (
    <section aria-labelledby="student-reports-heading" className="space-y-3" data-testid="student-reports-loading">
      <h2 id="student-reports-heading" className="text-xl font-semibold">Báo thiếu thông tin do sinh viên gửi</h2>
      {/* The list is often longer than a screen: the panels below wait off screen while it loads. */}
      <p role="status" className="campus-panel min-h-[100dvh] p-4 text-sm">Đang tải…</p>
    </section>
  );
  const samples = Array.isArray(data.samples) ? data.samples : [];
  const groups: StudentGapGroup[] = Array.isArray(data.groups) && data.groups.length ? data.groups
    : samples.map((sample) => ({ question: sample.question, count: 1, ids: [sample.id], last_at: sample.at, decision: sample.decision ?? null }));
  const open = groups.filter((group) => group.open !== false);
  const closed = groups.filter((group) => group.open === false);
  return (
    <section aria-labelledby="student-reports-heading" className="space-y-3" data-testid="student-reports">
      <header>
        <h2 id="student-reports-heading" className="text-xl font-semibold">Báo thiếu thông tin do sinh viên gửi</h2>
        <p className="text-sm text-[var(--text-secondary)]">
          Sinh viên tự chọn gửi từng câu, đã ẩn số điện thoại, email và số căn cước, không kèm tên hay tài khoản. Giữ 90 ngày rồi tự xóa.
          Hiện có {data.total} báo cáo{data.total > samples.length ? `; ${data.total - samples.length} báo cáo không giữ chữ vì có dạng mã cá nhân` : ""}.
        </p>
      </header>
      {samples.length === 0 ? (
        <p data-testid="student-reports-empty" className="campus-panel p-4 text-sm">Chưa có báo cáo nào.</p>
      ) : (
        <>
          {open.length === 0
            ? <p data-testid="student-reports-all-closed" className="campus-panel p-4 text-sm">Mọi câu hỏi được báo đều đã xử lý.</p>
            : <ul className="space-y-2" data-testid="student-reports-open">{open.map((group) => <Group key={group.ids[0]} group={group} onSaved={load} />)}</ul>}
          {closed.length > 0 && (
            <details className="campus-panel p-4 text-sm" data-testid="student-reports-closed">
              <summary className="cursor-pointer font-medium">Đã xử lý ({closed.length})</summary>
              <ul className="mt-3 space-y-2">{closed.map((group) => <Group key={group.ids[0]} group={group} onSaved={load} />)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
