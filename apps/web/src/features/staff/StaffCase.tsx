"use client";

import React, { useState } from "react";
import { ArrowLeft, Lock, Reply } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { keepFocus, placeInUse } from "@/components/shared/focus";
import { CaseAttachments, type FileMessage } from "@/features/tickets/CaseAttachments";
import { CaseStatus, DESK_WAITING, isOpenStatus } from "@/features/tickets/CaseStatus";
import { CaseThread } from "@/features/tickets/CaseThread";
import { caseFacts } from "@/features/tickets/TicketDetailView";
import { ApiClientError, ATTACHMENT_MAX_BYTES, problemMessage, staffApi, TICKET_STATUS_LABEL, uploadTicketAttachment, type TicketDetail } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { whenIn } from "@/lib/vn-date";
import { AgentBriefPanel } from "./AgentBriefPanel";
import { ReplyTemplatePicker } from "./ReplyTemplates";
import { TransferUnitForm } from "./TransferUnitForm";
import { Code } from "@/components/shared/Code";
import { dueText } from "./due-text";

const MAX_TEXT = 2000;
/** The blank a template leaves for the officer: dots that stand alone, not those that end a word. */
const UNFILLED = /(^|\s)(\.{3,}|…)(?=\s|$)/;
type Outcome = "" | "NEED_INFO" | "RESOLVED" | "REJECTED";
const OUTCOMES: { value: Outcome; label: string; send: string }[] = [
  { value: "", label: "Giữ nguyên trạng thái", send: "Gửi trả lời" },
  { value: "NEED_INFO", label: DESK_WAITING, send: "Gửi và chờ bổ sung" },
  { value: "RESOLVED", label: "Đã giải quyết", send: "Gửi và đóng hồ sơ" },
  { value: "REJECTED", label: "Từ chối", send: "Gửi và từ chối" },
];
const changed = () => window.dispatchEvent(new Event("campus:notifications-changed"));

type Props = {
  /** The student wrote after this case was opened. */
  news?: boolean;
  detail: TicketDetail; draft: string; onDraft: (text: string) => void;
  /** Reads the case and the queue again after a change. */
  onReload: () => Promise<void>;
  /** The server already sent the case as it now is. */
  onReplaced: (next: TicketDetail) => void;
  onBack: () => void;
};

/** One case at the officers' desk. Mount it with key={detail.id}. */
export function StaffCase({ detail, news, draft, onDraft, onReload, onReplaced, onBack }: Props) {
  const t = useT();
  const [uploading, setUploading] = useState(false);
  const [fileMessage, setFileMessage] = useState<FileMessage>(null);
  const can = (action: TicketDetail["allowed_actions"][number]) => detail.allowed_actions.includes(action);
  const open = isOpenStatus(detail.status);
  const facts = caseFacts(detail);
  const due = open && !detail.sla_paused && detail.due_at ? dueText(detail.due_at) : null;

  const addFile = async (file?: File) => {
    if (!file) return;
    if (file.size > ATTACHMENT_MAX_BYTES) { setFileMessage({ ok: false, text: t("stx.50") }); return; }
    try {
      setUploading(true);
      setFileMessage(null);
      await uploadTicketAttachment(detail.id, file);
      setFileMessage({ ok: true, text: t("stx.51", { name: file.name }) });
      await onReload();
    } catch (err) {
      setFileMessage({ ok: false, text: err instanceof Error ? err.message : problemMessage(err) });
    } finally {
      setUploading(false);
    }
  };

  const hasFiles = Boolean(detail.attachments?.length);
  const files = <CaseAttachments files={detail.attachments ?? []} canAdd={can("attach")} uploading={uploading} message={fileMessage} inputId="staff-attach-input" onFile={(file) => void addFile(file)} />;
  return (
    <article className="campus-panel case-detail" aria-labelledby="desk-case-title">
      <button type="button" className="case-back" onClick={onBack}><ArrowLeft size={18} aria-hidden="true" />Hàng đợi</button>
      <header>
        <div className="case-row-state">
          <CaseStatus status={detail.status} desk />
          {detail.priority === "HIGH" && <span className="campus-pill" data-tone="warning">Ưu tiên cao</span>}
          {due?.late && <span className="campus-pill" data-tone="danger">{due.text}</span>}
        </div>
        <h2 id="desk-case-title" tabIndex={-1}>{detail.title}</h2>
        {can("reply") && <button type="button" className="fluent-btn-secondary desk-reply" aria-keyshortcuts="r" onClick={focusReply}><Reply size={18} aria-hidden="true" />Trả lời</button>}
        <p className="case-meta"><span><Code>{detail.code}</Code></span>{detail.service_label !== detail.title && <span>{detail.service_label}</span>}<span>Gửi {whenIn(detail.created_at, t)}</span></p>
      </header>

      <div className="case-columns">
        <div className="case-main">
          {can("claim") && <ClaimCase detail={detail} onReload={onReload} />}

          <section>
            <h3>Nội dung sinh viên gửi</h3>
            {facts.text && <p className="case-summary">{facts.text}</p>}
            {facts.rows.length > 0 && <dl className="campus-facts">{facts.rows.map(([label, value], index) => <div key={index}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
          </section>

          {hasFiles && files}

          <section>
            <h3>Trao đổi</h3>
            <CaseThread events={detail.events} mine={(event) => event.is_mine ?? event.actor_role === "STAFF"} />
            {news && <p role="status" className="campus-alert" data-tone="warning">Sinh viên vừa gửi thêm nội dung. Hãy đọc phần trao đổi ở trên trước khi trả lời.</p>}
            {(can("reply") || can("note")) && <Composer detail={detail} draft={draft} onDraft={onDraft} onReload={onReload} canReply={can("reply")} canNote={can("note")} />}
          </section>
          {/* Nothing to read yet: the button to add a file waits below, so the conversation starts higher. */}
          {!hasFiles && can("attach") && files}
        </div>
        <aside className="case-side" aria-label="Thông tin hồ sơ">
          <dl className="desk-facts">
            <div><dt>Sinh viên</dt><dd>{detail.owner_display}<small>{detail.owner_code}</small></dd></div>
            <div><dt>Người xử lý</dt><dd>{detail.assignee_display ?? "Chưa có ai nhận"}</dd></div>
            {detail.unit_label && <div><dt>Đơn vị</dt><dd>{detail.unit_label}</dd></div>}
            {detail.rating && <div><dt>Sinh viên đánh giá</dt><dd>{detail.rating.score}/5 sao{detail.rating.comment && <small>{detail.rating.comment}</small>}</dd></div>}
            {open && detail.due_at && (
              <div>
                <dt>Hạn xử lý</dt>
                <dd>
                  {whenIn(detail.due_at, t).replace(/^./, (letter) => letter.toUpperCase())}
                  {detail.sla_paused ? <small data-testid="staff-sla-paused">Tạm dừng tính hạn trong lúc chờ sinh viên bổ sung</small> : due && !due.late && <small>{due.text}</small>}
                </dd>
              </div>
            )}
          </dl>

          {can("takeover") && <TakeOverCase detail={detail} onReload={onReload} />}
          {can("transfer") && <TransferUnitForm key={detail.unit} detail={detail} onDone={onReplaced} />}
        </aside>
      </div>
    </article>
  );
}

type FormProps = { detail: TicketDetail; onReload: () => Promise<void> };

function ClaimCase({ detail, onReload }: FormProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const claim = async () => {
    const place = placeInUse();
    try {
      setBusy(true);
      setError(null);
      await staffApi.claim(detail.id);
      changed();
      keepFocus(place); // the button goes with the answer
      await onReload();
    } catch (err) {
      const taken = err instanceof ApiClientError && err.status === 409;
      if (taken) await onReload();
      setError(taken ? "Hồ sơ đã có người khác nhận xử lý." : problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="desk-claim">
      <div>
        <strong>Hồ sơ đang chờ người nhận</strong>
        <p>Nhận xử lý hoặc trả lời luôn ở dưới, hồ sơ sẽ mang tên bạn và sinh viên được báo.</p>
      </div>
      <button type="button" data-testid="staff-claim-button" className="fluent-btn-primary" disabled={busy} onClick={() => void claim()}>{busy ? "Đang nhận…" : "Nhận xử lý"}</button>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
    </div>
  );
}

function TakeOverCase({ detail, onReload }: FormProps) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (reason.trim().length < 5) { setError("Ghi lý do nhận thay (ít nhất 5 ký tự) để người đang xử lý được biết."); return; }
    try {
      setBusy(true);
      setError(null);
      await staffApi.takeover(detail.id, reason.trim());
      changed();
      await onReload();
    } catch (err) {
      await onReload();
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="campus-more desk-more">
      <summary>Nhận thay {detail.assignee_display ?? "người đang xử lý"}</summary>
      <form onSubmit={(event) => void submit(event)} noValidate data-testid="staff-takeover-form" className="campus-form">
        <div className="campus-field">
          <label htmlFor="staff-takeover-reason">Lý do nhận thay</label>
          <input id="staff-takeover-reason" value={reason} onChange={(event) => setReason(event.target.value)} maxLength={300} placeholder="Ví dụ: người xử lý nghỉ phép tuần này" aria-invalid={Boolean(error) || undefined} aria-describedby={error ? "staff-takeover-error" : undefined} />
          {error && <p id="staff-takeover-error" role="alert" className="campus-field-error">{error}</p>}
        </div>
        <button type="submit" data-testid="staff-takeover-button" className="fluent-btn-secondary" disabled={busy}>{busy ? "Đang nhận…" : "Nhận thay"}</button>
      </form>
    </details>
  );
}

/** Straight to the box where the answer is written, from the button at the top of the case or the R key. */
export function focusReply() {
  document.getElementById("desk-write-reply")?.click(); // the internal note may be the one on screen
  window.requestAnimationFrame(() => {
    const box = document.getElementById("staff-reply-input");
    box?.closest(".desk-composer")?.scrollIntoView?.({ block: "nearest" });
    box?.focus({ preventScroll: true });
  });
}

/** One place to write, for the student or for colleagues only. The two look different so that neither is sent as the other. */
function Composer({ detail, draft, onDraft, onReload, canReply, canNote }: FormProps & { draft: string; onDraft: (text: string) => void; canReply: boolean; canNote: boolean }) {
  // Nothing chosen yet: the reply as soon as it is allowed, so taking a case over opens the box the officer took it for.
  const [mode, setMode] = useState<"reply" | "note" | null>(null);
  const showing = canReply && mode !== "note" ? "reply" : canNote ? "note" : "reply";
  return (
    <div className="desk-composer" data-mode={showing}>
      {canReply && canNote && (
        <div className="campus-segments" role="group" aria-label="Viết cho ai">
          <button type="button" id="desk-write-reply" aria-pressed={showing === "reply"} onClick={() => setMode("reply")}>Trả lời sinh viên</button>
          <button type="button" aria-pressed={showing === "note"} onClick={() => setMode("note")}><Lock size={16} aria-hidden="true" />Ghi chú nội bộ</button>
        </div>
      )}
      {canReply && <div hidden={showing !== "reply"}><ReplyForm detail={detail} draft={draft} onDraft={onDraft} onReload={onReload} /></div>}
      {canNote && <div hidden={showing !== "note"}><NoteForm detail={detail} onReload={onReload} /></div>}
    </div>
  );
}

function ReplyForm({ detail, draft, onDraft, onReload }: FormProps & { draft: string; onDraft: (text: string) => void }) {
  const confirm = useConfirm();
  const [outcome, setOutcome] = useState<Outcome>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const option = OUTCOMES.find((item) => item.value === outcome)!;
  /** A template or a suggestion joins what is already written; it never replaces it. */
  const add = (text: string) => {
    const joined = draft.trim() ? `${draft.trimEnd()}\n\n${text}` : text;
    if (joined.length > MAX_TEXT) { setError(`Chưa chèn: ô trả lời chỉ nhận ${MAX_TEXT.toLocaleString("vi-VN")} ký tự, chèn thêm sẽ thành ${joined.length.toLocaleString("vi-VN")}. Rút bớt nội dung rồi chèn lại.`); return; }
    onDraft(joined); setError(null);
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) { setError("Viết nội dung trả lời trước khi gửi."); return; }
    if (UNFILLED.test(text)) { setError("Mẫu trả lời còn chỗ “...” chưa điền. Điền hoặc xóa chỗ đó rồi gửi."); return; }
    const closing = outcome === "RESOLVED" || outcome === "REJECTED";
    const lastEvent = detail.events[detail.events.length - 1]?.id; // what was on screen when the officer decided
    const ok = await confirm({
      title: outcome === "REJECTED" ? "Từ chối hồ sơ này?" : closing ? "Đóng hồ sơ?" : "Gửi trả lời cho sinh viên?",
      description: closing
        ? outcome === "REJECTED" ? "Hồ sơ sẽ đóng và sinh viên được thông báo. Sinh viên không mở lại được hồ sơ này, chỉ gửi được hồ sơ mới."
          : `${detail.caution ? `${detail.caution} ` : ""}Hồ sơ sẽ đóng và sinh viên được thông báo. Nếu chưa hài lòng, sinh viên mở lại được trong 14 ngày.`
        : "Sinh viên sẽ nhận được nội dung này trong hồ sơ và thông báo.",
      details: [
        { label: "Hồ sơ", value: `${detail.code} · ${detail.title}` },
        { label: "Sinh viên", value: detail.owner_display },
        ...(outcome ? [{ label: "Trạng thái mới", value: outcome === "NEED_INFO" ? DESK_WAITING : TICKET_STATUS_LABEL[outcome] }] : []),
      ],
      confirmLabel: closing ? (outcome === "REJECTED" ? "Từ chối và đóng" : "Đóng hồ sơ") : "Gửi trả lời",
      destructive: outcome === "REJECTED",
    });
    if (!ok) return;
    try {
      setBusy(true);
      setError(null);
      await staffApi.reply(detail.id, text, outcome || undefined, lastEvent);
      changed();
      onDraft("");
      setOutcome("");
      await onReload();
    } catch (err) {
      const moved = err instanceof ApiClientError && err.status === 409;
      if (moved) await onReload();
      setError(!moved ? problemMessage(err) : err.code === "TICKET_CHANGED" ? err.message : "Hồ sơ vừa được cán bộ khác thay đổi. Bạn đọc lại rồi gửi.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="campus-form" onSubmit={(event) => void submit(event)} noValidate>
      <AgentBriefPanel ticketId={detail.id} onUseDraft={add} />
      <div className="campus-field">
        <div className="desk-field-head">
          <label htmlFor="staff-reply-input">Nội dung trả lời</label>
          <ReplyTemplatePicker ticket={detail} onPick={add} disabled={busy} />
        </div>
        <textarea id="staff-reply-input" data-keeps-text="reload" data-testid="staff-reply-input" value={draft} onChange={(event) => { onDraft(event.target.value); setError(null); }} maxLength={MAX_TEXT} rows={5} placeholder="Viết rõ việc đã làm và việc sinh viên cần làm tiếp" />
        {draft.length > MAX_TEXT * 0.8 && <small>{draft.length}/{MAX_TEXT} ký tự</small>}
      </div>
      <fieldset className="desk-outcome">
        <legend>Sau khi gửi, hồ sơ</legend>
        <div className="campus-options">
          {OUTCOMES.map((item) => (
            <label key={item.value}><input type="radio" name="desk-outcome" value={item.value} checked={outcome === item.value} onChange={() => setOutcome(item.value)} />{item.label}</label>
          ))}
        </div>
      </fieldset>
      {outcome === "RESOLVED" && detail.caution && <p role="status" className="campus-alert" data-tone="warning">{detail.caution}</p>}
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      <button type="submit" data-testid="staff-reply-submit" className={outcome === "REJECTED" ? "btn-danger" : "fluent-btn-primary"} disabled={busy}>{busy ? "Đang gửi…" : option.send}</button>
    </form>
  );
}

function NoteForm({ detail, onReload }: FormProps) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!text.trim()) { setError("Viết ghi chú trước khi lưu."); return; }
    try {
      setBusy(true);
      setError(null);
      await staffApi.note(detail.id, text.trim());
      changed();
      setText("");
      await onReload();
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="campus-form" onSubmit={(event) => void submit(event)} noValidate>
      <div className="campus-field">
        <label htmlFor="staff-note-input">Ghi chú cho cán bộ</label>
        <textarea id="staff-note-input" data-testid="staff-note-input" value={text} onChange={(event) => { setText(event.target.value); setError(null); }} maxLength={MAX_TEXT} rows={4} />
        <small>Chỉ cán bộ đọc được, sinh viên không thấy.</small>
      </div>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      <button type="submit" data-testid="staff-note-submit" className="fluent-btn-primary" disabled={busy}>{busy ? "Đang lưu…" : "Lưu ghi chú"}</button>
    </form>
  );
}
