"use client";

import React, { useState } from "react";
import { AsyncState } from "@/components/AsyncState";

type Quoted = { value: string; quote: string };
type Review = {
  title: string;
  metadata: Record<string, Quoted | Quoted[]>;
  metadata_counts: { proposed: number; kept: number };
  conflicts: { kind: string; title: string; quote?: string }[];
  cases: { question: string; required_facts: string[] }[];
  case_counts: { proposed: number; kept: number };
  retrieval: { checked: number; found: number; missed: string[] } | null;
};

const FIELD_LABELS: Record<string, string> = {
  doc_type: "Loại văn bản", number: "Số hiệu", issued_date: "Ngày ban hành", effective_from: "Hiệu lực từ",
  effective_until: "Hiệu lực đến", cohorts: "Khóa áp dụng", programs: "Ngành/hệ áp dụng", supersedes: "Văn bản được thay thế",
  topics: "Chủ đề",
};
const CONFLICT_LABELS: Record<string, string> = {
  same_number: "Trùng số hiệu với", replaces: "Có thể thay thế", similar_title: "Có thể là bản mới của",
};

/** AG1 advisory review of one document: what the assistant found, each value with its quote. It changes nothing. */
export function AgentReview({ versionId }: { versionId: string }) {
  const [review, setReview] = useState<Review | null>(null);
  const [message, setMessage] = useState("");
  const [loaded, setLoaded] = useState(false);

  async function load() {
    if (loaded) return;
    setLoaded(true);
    const response = await fetch(`/v1/knowledge/platform/documents/${encodeURIComponent(versionId)}/agent-review`,
      { credentials: "include", cache: "no-store" }).catch(() => null);
    if (!response) return setMessage("Không tải được báo cáo.");
    if (response.status === 404) {
      const body = await response.json().catch(() => ({}));
      return setMessage(typeof body.detail === "string" ? body.detail : "Chưa có báo cáo của trợ lý.");
    }
    if (!response.ok) return setMessage(`Không tải được báo cáo (${response.status}).`);
    setReview(await response.json());
  }

  return (
    <details className="campus-more" onToggle={(event) => { if ((event.target as HTMLDetailsElement).open) void load(); }} data-testid={`agent-review-${versionId}`}>
      <summary>Gợi ý của trợ lý rà soát</summary>
      {!review && !message && <AsyncState status="loading" loadingMessage="Đang tải gợi ý…" />}
      {message && <p className="campus-note" role="status">{message}</p>}
      {review && <div className="kb-review">
        <p className="campus-note">Chỉ để tham khảo, không tự thay đổi tài liệu. Trợ lý giữ lại {review.metadata_counts.kept} trong {review.metadata_counts.proposed} thông tin vì khớp nguyên văn.</p>
        {review.conflicts.length > 0 && <div role="alert" className="campus-alert" data-tone="warning"><div>
          <strong>Cần người duyệt xem</strong>
          <ul>{review.conflicts.map((c, i) => <li key={i}>{CONFLICT_LABELS[c.kind] ?? "Có thể liên quan tới"} &quot;{c.title}&quot;</li>)}</ul></div></div>}
        <dl className="campus-facts">{Object.entries(review.metadata).flatMap(([key, value]) =>
          (Array.isArray(value) ? value : [value]).map((item, index) =>
            <div key={`${key}-${index}`}><dt>{FIELD_LABELS[key] ?? key}</dt><dd>{item.value}<q>{item.quote}</q></dd></div>))}
        </dl>
        <p className="campus-note">Trợ lý tự soạn {review.case_counts.kept} câu hỏi thử có căn cứ nguyên văn.
          {review.retrieval ? ` Tìm đúng đoạn nguồn cho ${review.retrieval.found} trong ${review.retrieval.checked} câu.` : " Kết quả tìm nguồn có sau khi tài liệu dùng được."}</p>
        {review.cases.length > 0 && <ul className="campus-lines">{review.cases.slice(0, 5).map((c, i) => <li key={i}><strong>{c.question}</strong><span>{c.required_facts[0]}</span></li>)}</ul>}
        {review.retrieval && review.retrieval.missed.length > 0 && <p className="campus-warn">Chưa tìm được nguồn cho: {review.retrieval.missed.slice(0, 3).join("; ")}</p>}
      </div>}
    </details>
  );
}
