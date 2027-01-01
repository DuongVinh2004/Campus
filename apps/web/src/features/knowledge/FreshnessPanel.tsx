"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CalendarCheck2 } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { CheckedForm, Field } from "@/components/shared/fields";
import { fullDate } from "@/lib/vn-date";
import { ApiClientError } from "../../lib/api/client";
import { freshnessApi, type FreshnessItem, type FreshnessReport, type FreshnessState } from "../../lib/knowledge-freshness-api";

const STATES: Record<FreshnessState, { text: string; tone: string }> = {
  EXPIRED: { text: "Đã hết hiệu lực", tone: "danger" },
  OVERDUE: { text: "Quá hạn rà soát", tone: "danger" },
  DUE_SOON: { text: "Sắp đến hạn", tone: "warning" },
  OK: { text: "Còn hạn", tone: "success" },
};
const ORDER: FreshnessState[] = ["EXPIRED", "OVERDUE", "DUE_SOON", "OK"];
const MIN_NOTE = 10;

function dueText(item: FreshnessItem): string {
  if (item.due_at === null || item.days_left === null) return "Chưa có mốc rà soát";
  const what = item.reason === "EFFECTIVE_UNTIL" ? "Hết hiệu lực" : "Cần rà soát lại";
  const left = item.days_left;
  return `${what} ngày ${fullDate(item.due_at)}, ${left < 0 ? `quá ${-left} ngày` : left === 0 ? "đúng hôm nay" : `còn ${left} ngày`}`;
}

function Row({ item, onReviewed, onForm }: { item: FreshnessItem; onReviewed: () => void; onForm: (open: boolean) => void }) {
  const [open, setOpen] = useState(false);
  const told = useRef(onForm); told.current = onForm;
  useEffect(() => { if (!open) return; told.current(true); return () => told.current(false); }, [open]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // An expired source is already left out of answers; checking it again would not bring it back, so no button.
  const canReview = item.state !== "EXPIRED";
  const urgent = item.state === "OVERDUE" || item.state === "DUE_SOON";
  const made = /[0-9a-f]{8}-[0-9a-f]{4}-/.test(item.version_label ?? ""); // a name the system gave the version, not one printed on the document

  async function submit() {
    setBusy(true); setError(null);
    try {
      await freshnessApi.reviewed(item.source_id, note.trim());
      setOpen(false); setNote("");
      onReviewed();
    } catch (caught) {
      setError(caught instanceof ApiClientError ? caught.message : "Không ghi nhận được. Hãy thử lại.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li data-testid={`freshness-${item.source_id}`} data-state={item.state} className="campus-entry">
      <div className="campus-entry-what">
        <strong>{item.title}</strong>
        <span>{[item.owner_unit, made ? "" : item.version_label].filter(Boolean).join(", ")}</span>
        <span className={urgent ? "campus-warn" : undefined}>{dueText(item)}</span>
        {item.applicability_unknown && <small>Chưa rõ nguồn này áp dụng cho ai.</small>}
        {item.last_review && <small>Rà soát gần nhất {fullDate(item.last_review.reviewed_at)}: {item.last_review.note}</small>}
      </div>
      <span className="campus-pill" data-tone={STATES[item.state].tone}>{STATES[item.state].text}</span>
      {canReview && !open && <div className="campus-entry-actions"><button type="button" onClick={() => setOpen(true)} className={urgent ? "fluent-btn-secondary" : "campus-text-button"}>Đã rà soát<span className="sr-only"> {item.title}</span></button></div>}
      {open && (
        <div className="campus-entry-form">
          {made && <p className="campus-note">Mã bản: {item.version_label}</p>}
          <CheckedForm label={`Rà soát ${item.title}`} submit={busy ? "Đang ghi…" : "Ghi nhận"} busy={busy} onClose={() => { setOpen(false); setError(null); }} onSubmit={() => void submit()}
            note="Mở văn bản gốc, so với bản trợ lý đang dùng rồi ghi lại kết quả.">
            <Field label="Ghi chú rà soát" wide><textarea value={note} onChange={event => setNote(event.target.value)} rows={3} maxLength={1000} required data-min={MIN_NOTE}
              data-need={`Ghi chú rà soát (ít nhất ${MIN_NOTE} ký tự)`} placeholder="Ví dụ: Đã so với bản đăng trên trang đào tạo, không có thay đổi." /></Field>
          </CheckedForm>
          {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
        </div>
      )}
    </li>
  );
}

export function FreshnessPanel() {
  const [report, setReport] = useState<FreshnessReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [filter, setFilter] = useState<"ALL" | FreshnessState>("ALL");
  const [writing, setWriting] = useState<string[]>([]); // a source with its form open stays, whatever is chosen: its words would go with it

  const load = useCallback(async () => {
    try {
      setReport(await freshnessApi.report());
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.problem.status === 403) setForbidden(true);
      else setError(caught instanceof ApiClientError ? caught.message : "Không tải được hiệu lực của nguồn.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const items = useMemo(() => [...(report?.items ?? [])].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state)), [report]);
  const shown = items.filter(item => filter === "ALL" || item.state === filter || writing.includes(item.source_id));

  if (forbidden) return <p data-testid="freshness-forbidden" role="alert" className="campus-alert" data-tone="warning">Chỉ quản trị tri thức mới xem được hiệu lực của nguồn.</p>;
  if (!report) return (
    <div className="campus-panel" data-testid={error ? "freshness-error" : "freshness-loading"}>
      <AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang tải hiệu lực của nguồn…" onRetry={() => void load()} />
    </div>
  );

  // Chips only for states that hold something, plus the one that is chosen, so nobody opens an empty list by mistake.
  const pick = (next: typeof filter) => next !== filter && setFilter(next);
  const chips = ORDER.filter(state => report.summary[state] > 0 || state === filter);
  return (
    <section data-testid="freshness-panel" aria-labelledby="freshness-heading" className="campus-panel">
      <h2 id="freshness-heading">Các nguồn trợ lý đang dùng</h2>
      <p className="campus-note">Nguồn hết hiệu lực không còn xuất hiện trong câu trả lời. Nguồn không ghi ngày hết hạn được nhắc rà soát lại sau 12 tháng.{report.summary.applicability_unknown > 0 && ` Có ${report.summary.applicability_unknown} nguồn chưa rõ phạm vi áp dụng.`}</p>
      {report.items.length > 0 && (
        <div className="campus-quick" role="group" aria-label="Lọc theo trạng thái">
          <button type="button" aria-pressed={filter === "ALL"} onClick={() => pick("ALL")}>Tất cả ({report.items.length})</button>
          {chips.map(state => <button key={state} type="button" aria-pressed={filter === state} onClick={() => pick(state)}>{STATES[state].text} ({report.summary[state]})</button>)}
        </div>
      )}
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {report.items.length === 0 ? (
        <div className="campus-empty-state" data-testid="freshness-empty"><CalendarCheck2 aria-hidden="true" /><h2>Chưa có nguồn nào được phát hành</h2><p>Khi trợ lý có tài liệu để dùng, hạn hiệu lực của từng tài liệu sẽ hiện ở đây.</p></div>
      ) : shown.length === 0 ? <p data-testid="freshness-empty" className="campus-note">Không còn nguồn nào ở mục này.</p> : (
        <ul className="campus-entries">{shown.map((item) => <Row key={item.source_id} item={item} onReviewed={() => void load()}
          onForm={on => setWriting(now => [...now.filter(id => id !== item.source_id), ...(on ? [item.source_id] : [])])} />)}</ul>
      )}
    </section>
  );
}
