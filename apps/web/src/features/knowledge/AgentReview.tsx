"use client";

import React, { useState } from "react";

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

  return <details className="text-xs" onToggle={(event) => { if ((event.target as HTMLDetailsElement).open) void load(); }}
    data-testid={`agent-review-${versionId}`}>
    <summary className="cursor-pointer">Báo cáo của trợ lý rà soát (tham khảo)</summary>
    {message && <p className="mt-1" role="status">{message}</p>}
    {review && <div className="mt-2 space-y-2">
      <p>Thông tin trích từ văn bản ({review.metadata_counts.kept}/{review.metadata_counts.proposed} giá trị có trích dẫn khớp nguyên văn):</p>
      <ul className="list-disc pl-5">{Object.entries(review.metadata).flatMap(([key, value]) =>
        (Array.isArray(value) ? value : [value]).map((item, index) =>
          <li key={`${key}-${index}`}><strong>{FIELD_LABELS[key] ?? key}:</strong> {item.value} <q className="opacity-70">{item.quote}</q></li>))}
      </ul>
      {review.conflicts.length > 0 && <div role="alert">
        <p className="font-semibold">Cần người duyệt xem:</p>
        <ul className="list-disc pl-5">{review.conflicts.map((c, i) => <li key={i}>{CONFLICT_LABELS[c.kind] ?? c.kind} «{c.title}»</li>)}</ul>
      </div>}
      <p>Câu kiểm thử do trợ lý soạn: {review.case_counts.kept} câu có căn cứ nguyên văn
        {review.retrieval ? `; chatbot tìm đúng đoạn nguồn cho ${review.retrieval.found}/${review.retrieval.checked} câu` : "; kiểm truy hồi sau khi tài liệu dùng được"}.</p>
      {review.cases.length > 0 && <ul className="list-disc pl-5">{review.cases.slice(0, 5).map((c, i) =>
        <li key={i}>{c.question} — <em>{c.required_facts[0]}</em></li>)}</ul>}
      {review.retrieval && review.retrieval.missed.length > 0 && <p>Chưa tìm được nguồn cho: {review.retrieval.missed.slice(0, 3).join(" · ")}</p>}
    </div>}
  </details>;
}
