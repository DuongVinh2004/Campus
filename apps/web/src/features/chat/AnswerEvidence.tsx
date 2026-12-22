"use client";

import React, { useEffect, useId, useState } from "react";
import { AlertTriangle, ShieldCheck, X } from "lucide-react";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { answerReceiptsApi, type AnswerReceipt } from "../../lib/answer-receipts-api";

function badge(checks: AnswerReceipt["statements"][number]["checks"]): { word: string; why: string } {
  if (checks.verbatim) return { word: "Nguyên văn", why: "Ý này trùng nguyên văn với đoạn nguồn được dẫn." };
  if (checks.semantic === "PASSED") return { word: "Đã đối chiếu", why: "Số liệu, ngày tháng và ý nghĩa của ý này đã được đối chiếu với nguồn." };
  return { word: "Đã kiểm số liệu", why: "Số liệu và ngày tháng của ý này đã được đối chiếu với nguồn." };
}

const SOURCE_NOW: Record<string, string> = { UNCHANGED: "Nguồn không đổi", CHANGED: "Nguồn đã được sửa", REMOVED: "Nguồn đã bị gỡ" };

// Reason codes of dropped statements, in words, for staff only (decision D5).
// The codes are rag_v2/verification/deterministic.py REASON_CODES plus "UNVERIFIED" (compose.py, no reason given).
const REASONS: Record<string, string> = {
  NUMBER_NOT_IN_SOURCE: "số không có trong nguồn", CODE_NOT_IN_SOURCE: "mã không có trong nguồn", DATE_NOT_IN_SOURCE: "ngày không có trong nguồn",
  NEGATION_MISMATCH: "đảo phủ định so với nguồn", UNIT_NOT_CITED: "không dẫn nguồn", SEMANTIC_UNSUPPORTED: "ý không được nguồn đỡ",
  SCOPE_MISMATCH: "nguồn thuộc phạm vi khác", UNIT_MISMATCH: "đơn vị đo khác nguồn", UNVERIFIED: "chưa kiểm được",
};

/** What each point of an answer went through, from the stored receipt. Shows nothing when there is no receipt (feature off, old answer). */
export function AnswerEvidence({ conversationId, messageId }: { conversationId: string; messageId: string }) {
  const [receipt, setReceipt] = useState<AnswerReceipt | null>(null);
  const [open, setOpen] = useState(false);
  const titleId = useId();
  useEffect(() => {
    let alive = true;
    answerReceiptsApi.forMessage(conversationId, messageId).then(r => { if (alive) setReceipt(r); }).catch(() => { if (alive) setReceipt(null); });
    return () => { alive = false; };
  }, [conversationId, messageId]);
  if (!receipt || receipt.statements.length === 0) return null;
  const dropped = Object.values(receipt.rejected_counts).reduce((a, b) => a + b, 0);
  const stale = receipt.now.sources_changed + receipt.now.sources_removed;
  const summary = `${receipt.statements.length} ý đã kiểm với nguồn${dropped > 0 ? ` · ${dropped} ý bị loại vì không đủ nguồn` : ""}`;
  const staff = Boolean(receipt.show_reason_codes);
  return (
    // `contents`: one small button in the answer's action row; the rare warnings wrap to a line of their own.
    <section aria-label="Bằng chứng của câu trả lời" className="contents">
      <button type="button" onClick={() => setOpen(true)} aria-label={`Xem cách kiểm tra: ${summary}`} className="chat-act" data-wide>
        <ShieldCheck size={18} aria-hidden="true" />
        <span>{receipt.statements.length} ý đã kiểm{dropped > 0 ? ` · ${dropped} bị loại` : ""}</span>
      </button>
      {stale > 0 && <p role="status" className="chat-note" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" />Nguồn đã được sửa hoặc gỡ sau câu trả lời này. Hãy hỏi lại để có thông tin mới nhất.</p>}
      {staff && dropped > 0 && (
        <p className="chat-note">Ý bị loại: {Object.entries(receipt.rejected_counts).map(([code, n]) => `${n} × ${REASONS[code] ?? code}`).join(" · ")}</p>
      )}
      <AccessibleDialog open={open} onClose={() => setOpen(false)} labelledBy={titleId} className="campus-sheet">
        <header className="campus-sheet-head">
          <h2 id={titleId}>Câu trả lời này được kiểm thế nào</h2>
          <button type="button" className="campus-icon-btn" onClick={() => setOpen(false)} aria-label="Đóng"><X size={20} aria-hidden="true" /></button>
        </header>
        <p className="campus-sheet-lead">Từng ý được so với văn bản nguồn trước khi hiện ra cho bạn, lúc {new Date(receipt.created_at).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" })}.{dropped > 0 ? ` ${dropped} ý khác đã bị bỏ vì nguồn không đủ căn cứ.` : ""}</p>
        <ol className="chat-checks">
          {receipt.statements.map(s => {
            const b = badge(s.checks);
            return <li key={s.index}>
              <p><strong>Ý {s.index}</strong><span className="campus-pill" data-tone="success">{b.word}</span></p>
              <p>{b.why}</p>
              {s.sources.length > 0 && <ul>{s.sources.map((src, i) => (
                <li key={`${src.unit_id}-${i}`}>{[src.doc_title ?? "Nguồn", src.path, src.page && `trang\u00a0${src.page}`].filter(Boolean).join(", ")}
                  <em data-tone={src.status_now === "UNCHANGED" ? undefined : "warning"}>{SOURCE_NOW[src.status_now] ?? src.status_now}</em></li>
              ))}</ul>}
            </li>;
          })}
        </ol>
        {staff && <details className="campus-more"><summary>Thông tin kỹ thuật</summary>
          <dl className="campus-facts">
            <div><dt>Bản dữ liệu đã dùng</dt><dd><code>{receipt.release_id}</code></dd></div>
            {receipt.now.release_id && receipt.now.release_id !== receipt.release_id && <div><dt>Bản dữ liệu hiện tại</dt><dd><code>{receipt.now.release_id}</code></dd></div>}
          </dl></details>}
      </AccessibleDialog>
    </section>
  );
}
