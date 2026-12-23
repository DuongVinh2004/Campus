"use client";

import React from "react";
import type { Intake } from "./KnowledgeIntake";

export type EvidenceView = { unit_count: number; dependency_count: number; issue_count: number; offset: number; next_offset: number | null;
  units: Array<{ id: string; kind: string; verbatim: string; locator: { page: number | null; char_start: number | null; char_end: number | null; bbox: number[] | null } }> };
export type OcrView = { text: string; confidence: number; evidence?: {
  unit_count: number; dependency_count: number; offset: number; next_offset: number | null;
  units: EvidenceView["units"];
} | null };
const KIND: Record<string, string> = { TABLE_CELL: "Ô bảng", IMAGE_REGION: "Vùng ảnh chưa đọc", GRAPHIC_OBJECT: "Nét vẽ chưa xác minh" };

const pagesOf = (item: Intake, name: "ocr_pages" | "preview_pages") => [...new Set(item.issues.flatMap(issue => issue.evidence[name] || []))];

function Pager({ offset, next, busy, what, onGo }: { offset: number; next: number | null; busy: boolean; what: string; onGo: (offset: number) => void }) {
  if (offset <= 0 && next == null) return null;
  return (
    <div className="campus-form-foot">
      {offset > 0 && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onGo(Math.max(0, offset - 20))}>{what} trước</button>}
      {next != null && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onGo(next)}>{what} tiếp theo</button>}
    </div>
  );
}

/** What the machine read from one received file, page by page. None of it is checked yet, and every part says so. */
export function IntakeEvidence({ item, busy, evidence, ocr, images, onEvidence, onCloseEvidence, onOcr, onImage, onRefreshUrl, onRecheck }: {
  item: Intake; busy: boolean; evidence: EvidenceView | null; ocr: Record<string, OcrView>; images: Record<string, string>;
  onEvidence: (offset?: number) => void; onCloseEvidence: () => void; onOcr: (page: number, offset?: number) => void; onImage: (page: number) => void;
  onRefreshUrl: () => void; onRecheck: () => void;
}) {
  const ocrPages = pagesOf(item, "ocr_pages"), imagePages = pagesOf(item, "preview_pages");
  const hasUnits = item.issues.some(issue => issue.evidence.evidence_unit_count);
  const recheckable = item.state === "NEEDS_INFORMATION" && !!item.original_sha256;
  const refreshable = !!item.can_refresh_url && !!item.original_sha256;
  const unread = item.issues.some(issue => issue.evidence.extraction_issues?.length);
  if (!hasUnits && !ocrPages.length && !imagePages.length && !recheckable && !refreshable && !unread) return null;
  return (
    <details className="campus-more kb-evidence">
      <summary>Xem phần đã đọc<span className="sr-only"> của {item.filename}</span></summary>
      <div>
        {unread && <p className="campus-warn">Có chỗ máy chưa đọc được chữ, cần đối chiếu với tệp gốc. Bổ sung thông tin không sửa được các chỗ này.</p>}
        <div className="campus-form-foot">
          {hasUnits && !evidence && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onEvidence()}>Xem các đoạn đã đọc</button>}
          {ocrPages.map(page => !ocr[`${item.id}:${page}`] && <button key={`ocr-${page}`} type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onOcr(page)}>Chữ nhận dạng trang {page}</button>)}
          {imagePages.map(page => !images[`${item.id}:${page}`] && <button key={`image-${page}`} type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onImage(page)}>Ảnh gốc trang {page}</button>)}
          {recheckable && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onRecheck}>Kiểm lại</button>}
          {refreshable && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onRefreshUrl}>Xem trang gốc có đổi không</button>}
        </div>
        {evidence && <section aria-label={`Các đoạn đã đọc của ${item.filename}`} className="kb-units">
          <div className="campus-panel-head"><h3>Các đoạn đã đọc</h3><button type="button" className="campus-text-button" onClick={onCloseEvidence}>Đóng</button></div>
          <p className="campus-note">{evidence.unit_count} đoạn, {evidence.dependency_count} liên kết giữa các đoạn, {evidence.issue_count} chỗ cần đối chiếu. Nội dung và các liên kết này chưa được xác minh.</p>
          <ol>{evidence.units.map(unit => <li key={unit.id}>
            <small>{KIND[unit.kind] ?? "Đoạn chữ"}, {unit.locator.page ? `trang ${unit.locator.page}` : "tệp chữ"}</small>
            <p>{unit.verbatim || (unit.kind === "TABLE_CELL" ? "Ô này chưa đọc được chữ, cần đối chiếu với ảnh và tiêu đề bảng."
              : "Vùng ảnh chưa được đọc nên chưa có kết luận về bảng hoặc chiều mũi tên.")}</p></li>)}</ol>
          <Pager offset={evidence.offset} next={evidence.next_offset} busy={busy} what="Các đoạn" onGo={onEvidence} />
        </section>}
        {ocrPages.map(page => { const view = ocr[`${item.id}:${page}`]; return view && (
          <section key={`text-${page}`} className="kb-units" aria-label={`Chữ nhận dạng trang ${page}`}>
            <h3>Chữ nhận dạng trang {page}</h3>
            <p className="campus-note">Máy đọc từ ảnh, chưa được xác minh. Số liệu, điều kiện, ô bảng và chiều mũi tên cần đối chiếu với ảnh gốc.</p>
            <p className="kb-text">{view.text || "Máy chưa đọc được chữ của trang này. Cần đối chiếu với ảnh gốc."}</p>
            {view.evidence && <details className="campus-more"><summary>Vị trí từng phần chữ trên ảnh ({view.evidence.unit_count})</summary>
              <ol>{view.evidence.units.map(unit => <li key={unit.id}><p>{unit.verbatim}</p>
                {unit.locator.bbox && <small>Vùng ảnh: {unit.locator.bbox.join(", ")} pixel.</small>}</li>)}</ol>
              <Pager offset={view.evidence.offset} next={view.evidence.next_offset} busy={busy} what="Phần chữ" onGo={offset => onOcr(page, offset)} /></details>}
          </section>); })}
        {imagePages.map(page => images[`${item.id}:${page}`] && <img key={`img-${page}`} src={images[`${item.id}:${page}`]} alt={`Ảnh nguyên bản trang ${page}, chưa xác minh nội dung`} />)}
        <p className="campus-note">Mã hồ sơ {item.id}</p>
      </div>
    </details>
  );
}
