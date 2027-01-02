"use client";

import { KeepCodes } from "@/components/shared/Code";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { problemMessage } from "@/lib/campus-ops-api";
import { privacyApi, type PrivacyDeskRow, type PrivacyRequestStatus, type PrivacyRequestType } from "@/lib/privacy-api";
import { clock, fullDate } from "@/lib/vn-date";

const KIND: Record<PrivacyRequestType, string> = { EXPORT: "Nhận bản sao dữ liệu", CORRECTION: "Sửa dữ liệu", DELETION: "Xóa dữ liệu" };
const STATUS: Record<PrivacyRequestStatus, { label: string; tone: string }> = {
  RECEIVED: { label: "Chưa có người nhận", tone: "warning" }, UNDER_REVIEW: { label: "Đang xử lý", tone: "info" },
  COMPLETED: { label: "Đã thực hiện", tone: "success" }, REJECTED: { label: "Không thực hiện", tone: "danger" }, CANCELLED: { label: "Người gửi đã hủy", tone: "neutral" },
};
const HOW: Record<PrivacyRequestType, string> = {
  EXPORT: "Người gửi tải được bản sao dữ liệu ngay ở trang Quyền riêng tư; chỉ cần hướng dẫn.",
  CORRECTION: "Đối chiếu với hồ sơ gốc, sửa ở nơi lưu dữ liệu đó rồi trả lời.",
  DELETION: "Hồ sơ học vụ phải giữ theo quy định. Chỉ gỡ phần được phép xóa ở mục Xóa, khôi phục rồi trả lời đã gỡ những gì.",
};
type View = "OPEN" | "CLOSED";

/** Requests about personal data (UAM privacy.process). Nothing is deleted from here: the administrator does the work, then answers. */
export function PrivacyDeskPanel() {
  const [view, setView] = useState<View>("OPEN");
  const [items, setItems] = useState<PrivacyDeskRow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [message, setMessage] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [answering, setAnswering] = useState<{ row: PrivacyDeskRow; action: "COMPLETE" | "REJECT" } | null>(null);
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current;
    try {
      const page = await privacyApi.desk(view);
      if (request === latest.current) { setItems(page.items); setTotal(page.total); }
    } catch (error) {
      if (request === latest.current) { setItems([]); setMessage(problemMessage(error, "Không tải được danh sách yêu cầu.")); }
    }
  }, [view]);
  useEffect(() => { void load(); }, [load]);

  const take = async (row: PrivacyDeskRow) => {
    setBusy(true); setMessage(""); setNotice("");
    try { await privacyApi.handle(row, "TAKE"); setNotice(`Bạn đang xử lý yêu cầu của ${row.requester_name}.`); }
    catch (error) { setMessage(problemMessage(error, "Chưa nhận được yêu cầu.")); }
    finally { setBusy(false); await load(); }
  };

  return (
    <section aria-label="Yêu cầu về dữ liệu cá nhân" className="adm" data-testid="privacy-desk">
      <p className="campus-data-note">Yêu cầu sửa, xóa hoặc nhận bản sao dữ liệu mà mọi người gửi từ trang Quyền riêng tư. Người gửi đọc được câu trả lời.</p>
      <div className="campus-quick" role="group" aria-label="Loại danh sách">
        <button type="button" aria-pressed={view === "OPEN"} onClick={() => { setView("OPEN"); setItems(null); setNotice(""); setMessage(""); }}>Đang chờ</button>
        <button type="button" aria-pressed={view === "CLOSED"} onClick={() => { setView("CLOSED"); setItems(null); setNotice(""); setMessage(""); }}>Đã xong</button>
      </div>
      {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
      {message && <div role="alert" className="campus-alert" data-tone="danger"><AlertTriangle size={18} aria-hidden="true" />
        <p>{message} <button type="button" className="campus-text-button" onClick={() => { setMessage(""); void load(); }}>Tải lại danh sách</button></p></div>}
      <div className="campus-panel">
        {!items ? (
          <div role="status"><span className="sr-only">Đang tải yêu cầu…</span>{[0, 1, 2].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</div>
        ) : items.length === 0 ? (
          !message && <div className="campus-empty-state"><ShieldCheck aria-hidden="true" /><p>{view === "OPEN" ? "Không có yêu cầu nào đang chờ." : "Chưa có yêu cầu nào đã xong."}</p></div>
        ) : (
          <ul className="campus-entries">
            {items.map((row) => (
              <li key={row.id} className="campus-entry">
                <div className="campus-entry-what">
                  <strong><KeepCodes text={`${KIND[row.request_type]} · ${row.requester_name}${row.requester_code ? ` (${row.requester_code})` : ""}`} /></strong>
                  {row.correction_summary && <span>{row.correction_summary}</span>}
                  {row.requester_note && <span>{row.requester_note}</span>}
                  <small>Gửi lúc {clock(row.received_at)}, {fullDate(row.received_at)}{row.handler_name ? ` · Người xử lý: ${row.handler_name}` : ""}</small>
                  {row.answer && <span>Trả lời: {row.answer}</span>}
                  {row.own_request && !row.can_handle && view === "OPEN" && <small>Đây là yêu cầu của bạn; một quản trị hệ thống khác sẽ xử lý.</small>}
                </div>
                <div className="campus-entry-actions">
                  <span className="campus-pill" data-tone={STATUS[row.status].tone}>{STATUS[row.status].label}</span>
                  {view === "OPEN" && row.can_handle && <>
                    {!row.mine && <button type="button" className="campus-text-button" disabled={busy} onClick={() => void take(row)}>{row.handler_name ? "Nhận thay" : "Nhận xử lý"}<span className="sr-only"> yêu cầu của {row.requester_name}</span></button>}
                    <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => { setNotice(""); setAnswering({ row, action: "COMPLETE" }); }}>Ghi nhận đã làm<span className="sr-only"> yêu cầu của {row.requester_name}</span></button>
                    <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => { setNotice(""); setAnswering({ row, action: "REJECT" }); }}>Từ chối<span className="sr-only"> yêu cầu của {row.requester_name}</span></button>
                  </>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {items && total > items.length && <p className="campus-data-note">Đang hiện {items.length} trong {total} yêu cầu.</p>}
      </div>
      {answering && <AnswerDialog {...answering} onClose={() => setAnswering(null)}
        onDone={async () => { setNotice(`Đã trả lời ${answering.row.requester_name}.`); setAnswering(null); await load(); }} />}
    </section>
  );
}

function AnswerDialog({ row, action, onClose, onDone }: { row: PrivacyDeskRow; action: "COMPLETE" | "REJECT"; onClose: () => void; onDone: () => Promise<void> }) {
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (answer.trim().length < 8) { setError("Viết câu trả lời cho người gửi (ít nhất 8 ký tự)."); return; }
    setBusy(true); setError("");
    try { await privacyApi.handle(row, action, answer.trim()); await onDone(); }
    catch (caught) { setError(problemMessage(caught, "Chưa gửi được câu trả lời.")); setBusy(false); }
  };
  return (
    <AccessibleDialog open onClose={onClose} preventClose={busy} closeOnBackdrop={false} labelledBy="privacy-answer-title" describedBy="privacy-answer-desc" className="campus-sheet">
      <form onSubmit={(event) => void submit(event)} noValidate>
        <div className="campus-sheet-head"><h2 id="privacy-answer-title">{action === "COMPLETE" ? "Yêu cầu đã được thực hiện?" : "Không thực hiện yêu cầu này?"}</h2></div>
        <p id="privacy-answer-desc" className="campus-sheet-lead">{KIND[row.request_type]} của <strong>{row.requester_name}</strong>. {HOW[row.request_type]}</p>
        <div className="campus-field">
          <label htmlFor="privacy-answer">{action === "COMPLETE" ? "Đã làm gì" : "Vì sao không thực hiện"}</label>
          <textarea id="privacy-answer" data-autofocus rows={4} maxLength={2000} value={answer} onChange={(event) => { setAnswer(event.target.value); setError(""); }} aria-invalid={Boolean(error) || undefined} />
          <small>Người gửi nhận được nguyên văn câu trả lời này.</small>
        </div>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <div className="campus-sheet-foot">
          <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onClose}>Quay lại</button>
          <button type="submit" className={action === "COMPLETE" ? "fluent-btn-primary" : "btn-danger"} disabled={busy}>{busy ? "Đang gửi…" : "Gửi trả lời"}</button>
        </div>
      </form>
    </AccessibleDialog>
  );
}
