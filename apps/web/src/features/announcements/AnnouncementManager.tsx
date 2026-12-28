"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ROLE_LABEL } from "../../lib/role-labels";
import { Megaphone, X } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { IconButton } from "@/components/shared/IconButton";
import { ApiClientError } from "@/lib/api/client";
import { useT } from "@/lib/i18n";
import { confirmOnce } from "@/lib/one-key";
import { whenIn, whenText } from "@/lib/vn-date";
import { announcementsApi, type AnnouncementLink, type AnnouncementStats, type ApprovalItem, type Audience, type AuthoredItem, type PendingAck } from "../../lib/announcements-api";
import { useFeature } from "../../lib/features";
import { useConfirm } from "@/components/shared/ConfirmProvider";

export const ANNOUNCEMENT_STATUS: Record<string, { label: string; tone: "neutral" | "info" | "warning" | "success" | "danger" }> = {
  DRAFT: { label: "Bản nháp", tone: "neutral" }, PENDING_APPROVAL: { label: "Chờ duyệt", tone: "warning" },
  SCHEDULED: { label: "Đã hẹn giờ", tone: "info" }, PUBLISHING: { label: "Đang phát", tone: "info" },
  PUBLISHED: { label: "Đã phát hành", tone: "success" }, WITHDRAWN: { label: "Đã thu hồi", tone: "danger" },
  EXPIRED: { label: "Hết hạn", tone: "neutral" }, REJECTED: { label: "Bị từ chối", tone: "danger" },
};
const PRIORITY: Record<string, string> = { NORMAL: "Thường", IMPORTANT: "Quan trọng", URGENT: "Khẩn" };

/** Fired after an announcement is sent, revised or withdrawn, so every list on the page reloads. */
export const ANNOUNCEMENTS_CHANGED = "campus:announcements-changed";

function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "Không thực hiện được. Hãy thử lại.";
}

export function StatusPill({ status }: { status: string }) {
  const s = ANNOUNCEMENT_STATUS[status] ?? { label: status, tone: "neutral" as const };
  return <span className="campus-pill" data-tone={s.tone}>{s.label}</span>;
}

function Stats({ id }: { id: string }) {
  const [stats, setStats] = useState<AnnouncementStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { announcementsApi.stats(id).then(setStats).catch(e => setError(message(e))); }, [id]);
  if (error) return <p role="alert" className="campus-alert" data-tone="danger">{error}</p>;
  if (!stats) return <p role="status" className="case-none">Đang tải số liệu…</p>;
  const rows = (label: string, items: AnnouncementStats["by_faculty"]) => items.length > 0 && (
    <table className="campus-table">
      <caption>{label}</caption>
      <thead><tr><th scope="col">Nhóm</th><th scope="col">Đã gửi</th><th scope="col">Đã đọc</th><th scope="col">Đã xác nhận</th></tr></thead>
      <tbody>{items.map(r => <tr key={r.key}><th scope="row">{r.key === "khác" ? "Nhóm nhỏ (gộp)" : r.key}</th><td>{r.delivered}</td><td>{r.read}</td><td>{r.acked}</td></tr>)}</tbody>
    </table>
  );
  const rate = Math.round(stats.read_rate * 100);
  return (
    <section className="reach" aria-label="Số liệu">
      <p className="sr-only">Đã gửi {stats.delivered} · đã đọc {stats.read} ({rate}%) · đã xác nhận {stats.acked}</p>
      <div aria-hidden="true">
        <p className="reach-line"><strong>{rate}%</strong> người nhận đã đọc</p>
        <div className="reach-bar"><span style={{ width: `${rate}%` }} /></div>
        <p className="reach-parts"><span>Đã gửi <b>{stats.delivered}</b></span><span>Đã đọc <b>{stats.read}</b></span><span>Đã xác nhận <b>{stats.acked}</b></span></p>
      </div>
      {(stats.by_faculty?.length > 0 || stats.by_cohort?.length > 0) && (
        <details className="campus-more">
          <summary>Xem theo khoa và khóa</summary>
          <div className="reach">
            {rows("Theo khoa", stats.by_faculty ?? [])}
            {rows("Theo khóa", stats.by_cohort ?? [])}
            <small>Nhóm dưới 5 người được gộp thành “Nhóm nhỏ” để không lộ từng người.</small>
          </div>
        </details>
      )}
    </section>
  );
}

function Withdraw({ item, onDone }: { item: AuthoredItem; onDone: () => void }) {
  const confirm = useConfirm();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setError(null); setBusy(true);
    try {
      const preview = await announcementsApi.withdrawPreview(item.id, reason.trim());
      const ok = await confirm({
        title: "Thu hồi thông báo này?",
        description: <p>Thu hồi <strong>{item.title}</strong>: {preview.summary.delivered} người đã nhận sẽ thấy thông báo là đã thu hồi
          {preview.summary.knowledge_revoked ? "; bản trong nguồn của trợ lý cũng được gỡ" : ""}.</p>,
        details: [{ label: "Mã", value: item.code }, { label: "Lý do", value: reason.trim() }],
        confirmLabel: "Thu hồi", destructive: true,
      });
      if (!ok) return;
      if (!(await confirmOnce(key => announcementsApi.withdrawConfirm(preview.preview_id, preview.confirmation_token, key), setError))) return;
      setError(null); onDone();
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };
  return (
    <details className="campus-more">
      <summary>Thu hồi thông báo</summary>
      <div className="campus-form" data-one-save>
        <div className="campus-field">
          <label htmlFor="withdraw-reason">Lý do thu hồi</label>
          <input id="withdraw-reason" value={reason} maxLength={300} onChange={e => setReason(e.target.value)} aria-describedby="withdraw-hint" />
          <small id="withdraw-hint">Người nhận sẽ thấy lý do này. Viết ít nhất 10 ký tự.</small>
        </div>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <button type="button" className="btn-danger" disabled={busy || reason.trim().length < 10} onClick={() => void run()}>Thu hồi thông báo</button>
      </div>
    </details>
  );
}

function Revise({ item, onDone }: { item: AuthoredItem; onDone: () => void }) {
  const confirm = useConfirm();
  const [title, setTitle] = useState(item.title);
  const [body, setBody] = useState(item.body);
  const [note, setNote] = useState("");
  const [material, setMaterial] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const edits = { ...(title.trim() !== item.title ? { title: title.trim() } : {}), ...(body.trim() !== item.body.trim() ? { body: body.trim() } : {}) };
  const need = !title.trim() ? "Tiêu đề không được để trống." : !body.trim() ? "Nội dung không được để trống."
    : !Object.keys(edits).length ? "Bạn chưa đổi tiêu đề hay nội dung." : note.trim().length < 5 ? "Hãy ghi thay đổi điều gì (ít nhất 5 ký tự)." : "";
  const run = async () => {
    setError(null); setBusy(true);
    const changes = { change_note: note.trim(), material, ...edits };
    try {
      const preview = await announcementsApi.revisionPreview(item.id, changes);
      const ok = await confirm({
        title: "Lưu bản sửa này?",
        description: preview.summary.needs_approval
          ? `Bản sửa cần người thứ hai duyệt. Người nhận vẫn thấy bản hiện tại cho tới khi được duyệt${preview.summary.material ? ", sau đó được báo lại" : ""}.`
          : `Lưu thành lần cập nhật ${preview.summary.revision - 1}${preview.summary.material ? "; người đã nhận sẽ được báo lại" : ""}.`,
        details: [{ label: "Mã", value: item.code }, { label: "Ghi chú thay đổi", value: note.trim() }],
        confirmLabel: "Lưu bản sửa",
      });
      if (!ok) return;
      if (!(await confirmOnce(key => announcementsApi.revisionConfirm(preview.preview_id, preview.confirmation_token, key), setError))) return;
      setError(null); onDone();
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };
  return (
    <details className="campus-more">
      <summary>Sửa thông báo đã gửi</summary>
      <div className="campus-form" data-one-save>
        <div className="campus-field"><label htmlFor="revise-title">Tiêu đề</label><input id="revise-title" value={title} maxLength={200} onChange={e => setTitle(e.target.value)} /></div>
        <div className="campus-field"><label htmlFor="revise-body">Nội dung</label><textarea id="revise-body" value={body} rows={7} onChange={e => setBody(e.target.value)} /></div>
        <div className="campus-field">
          <label htmlFor="revise-note">Thay đổi điều gì?</label>
          <input id="revise-note" value={note} maxLength={300} onChange={e => setNote(e.target.value)} aria-describedby="revise-hint" />
          <small id="revise-hint">Người nhận sẽ thấy ghi chú này, ví dụ “Đổi phòng thi sang H3-204”.</small>
        </div>
        <label className="campus-check"><input type="checkbox" checked={material} onChange={e => setMaterial(e.target.checked)} /><span>Thay đổi quan trọng, báo lại cho người đã nhận</span></label>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <button type="button" className="fluent-btn-primary" disabled={busy || !!need} aria-describedby={need ? "revise-need" : undefined} onClick={() => void run()}>Lưu bản sửa</button>
        {need && <small id="revise-need">{need}</small>}
      </div>
    </details>
  );
}


/** The audience in words. `labels` names its class sections, which the audience itself holds by id. */
export function audienceText(audience: Audience, labels: Record<string, string> = {}): string {
  const groups = audience.groups.map(g => [
    g.roles?.length ? g.roles.map(r => ROLE_LABEL[r] ?? r).join(", ") : "",
    g.faculty_codes?.length ? `khoa ${g.faculty_codes.join(", ")}` : "",
    g.cohorts?.length ? `khóa ${g.cohorts.join(", ")}` : "",
    g.class_codes?.length ? `lớp ${g.class_codes.join(", ")}` : "",
    g.offering_ids?.length ? `lớp học phần ${g.offering_ids.map(id => labels[id] ?? "không còn mở").join(", ")}` : "",
    g.subjects?.length ? `${g.subjects.length} người được chọn đích danh` : "",
  ].filter(Boolean).join(" · ") || "Toàn trường");
  return groups.join("; hoặc ") + (audience.include_guests ? " (gồm cả khách)" : "");
}

interface Version { title: string; body: string; links: AnnouncementLink[]; expires_at: string; ack_deadline: string | null }

function Content({ label, version, heading }: { label: string; version: Version; heading?: string }) {
  const t = useT();
  return (
    <section aria-label={label} className="ann-version">
      <h4>{label}</h4>
      {version.title !== heading && <strong>{version.title}</strong>}
      <p>{version.body}</p>
      {version.links.length > 0 && (
        <ul>{version.links.map((link, i) => <li key={i}>{link.url ? <>{link.label}: <a href={link.url} target="_blank" rel="noopener noreferrer">{link.url}</a></> : link.label}</li>)}</ul>
      )}
      <small>Hết hạn: {whenText(version.expires_at, t)}{version.ack_deadline ? ` · Hạn xác nhận: ${whenText(version.ack_deadline, t)}` : ""}</small>
    </section>
  );
}

function Approval({ item, onDone }: { item: ApprovalItem; onDone: () => void }) {
  const t = useT();
  const confirm = useConfirm();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const revision = item.kind === "REVISION", sent = item.kind === "SENT_FIRST"; // the second: already with its recipients
  const act = async (approve: boolean) => {
    setError(null);
    const what = revision ? "bản sửa" : "thông báo";
    const ok = await confirm({
      title: sent ? (approve ? "Đồng ý với thông báo đã gửi?" : "Thu hồi thông báo đã gửi?") : approve ? `Duyệt ${what}?` : `Từ chối ${what}?`,
      description: sent ? (approve ? "Thông báo giữ nguyên. Người trực được báo là bạn đã xem lại." : "Mọi người đã nhận sẽ được báo là thông báo bị thu hồi, kèm lý do bạn ghi.")
        : !approve ? "Người soạn sẽ thấy ghi chú từ chối của bạn."
        : revision ? "Bản sửa sẽ thay bản đang phát ngay sau khi duyệt." : "Thông báo sẽ được gửi tới người nhận ngay sau khi duyệt.",
      details: [{ label: "Tiêu đề", value: item.proposed?.title ?? item.title }, { label: "Đơn vị", value: item.issuer_unit }, ...(note.trim() ? [{ label: "Ghi chú", value: note.trim() }] : [])],
      confirmLabel: sent ? (approve ? "Đồng ý" : "Thu hồi") : approve ? "Duyệt" : "Từ chối", destructive: !approve,
    });
    if (!ok) return;
    try { await (approve ? announcementsApi.approve : announcementsApi.reject)(item.id, note.trim(), item.row_version); onDone(); }
    catch (e) { setError(message(e)); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); } // somebody else, or this very press, may have settled it
  };
  return (
    <li className="campus-panel campus-form ann-approval">
      <header>
        <p className="news-row">
          {revision && <span className="campus-pill" data-tone="info">Bản sửa</span>}
          {sent && <span className="campus-pill" data-tone="warning">Đã gửi, chờ xem lại</span>}
          <span className="campus-pill" data-tone={item.priority === "URGENT" ? "danger" : item.priority === "IMPORTANT" ? "warning" : "neutral"}>{PRIORITY[item.priority] ?? item.priority}</span>
          <span>{item.issuer_unit}</span>
        </p>
        <h3>{item.title}</h3>
        <p className="case-none">Đối tượng nhận: {audienceText(item.audience, item.section_labels)} ({item.audience_total} người)
          {item.publish_at && !revision ? ` · Hẹn gửi: ${whenText(item.publish_at, t)}` : ""}{item.requires_ack ? " · Yêu cầu xác nhận đã đọc" : ""}</p>
      </header>
      {item.sent_first && <p className="case-none">{item.sent_first.by || "Người trực"} gửi {whenIn(item.sent_first.at, t)}. Lý do gửi ngay: {item.sent_first.reason}</p>}
      {(item.proposed ?? item).injection_flagged && <p className="campus-alert" data-tone="danger">Nội dung có dấu hiệu chèn lệnh cho trợ lý. Đọc kỹ trước khi duyệt.</p>}
      {item.proposed ? (
        <>
          <p className="case-none">Ghi chú thay đổi: {item.proposed.change_note}{item.proposed.material ? " (báo lại cho người đã nhận)" : ""}</p>
          <div className="ann-versions"><Content label="Bản đang phát" version={item} /><Content label="Bản sửa đề nghị" version={item.proposed} /></div>
        </>
      ) : <Content label={sent ? "Nội dung đã gửi" : "Nội dung chờ duyệt"} version={item} heading={item.title} />}
      <div className="campus-field">
        <label htmlFor={`approve-note-${item.id}`}>Ghi chú của người duyệt</label>
        <input id={`approve-note-${item.id}`} value={note} maxLength={300} onChange={e => setNote(e.target.value)} aria-describedby={`approve-hint-${item.id}`} />
        <small id={`approve-hint-${item.id}`}>{sent ? "Nếu thu hồi, hãy ghi lý do (ít nhất 10 ký tự). Người nhận sẽ đọc lý do này." : "Nếu từ chối, hãy ghi lý do (ít nhất 8 ký tự) để người soạn sửa."}</small>
      </div>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      <div className="draft-foot">
        <button type="button" className="fluent-btn-secondary" disabled={note.trim().length < (sent ? 10 : 8)} onClick={() => void act(false)}>{sent ? "Thu hồi" : "Từ chối"}</button>
        <button type="button" className="fluent-btn-primary" onClick={() => void act(true)}>{sent ? "Đồng ý" : "Duyệt"}</button>
      </div>
    </li>
  );
}

/** Who has not confirmed reading, read only when asked for: the list names people and each reading of it is logged. */
function PendingAcks({ item }: { item: AuthoredItem }) {
  const t = useT();
  const [list, setList] = useState<{ items: PendingAck[]; total: number } | null>(null);
  const [state, setState] = useState<"idle" | "loading" | string>("idle");
  const load = async () => {
    setState("loading");
    try { setList(await announcementsApi.pendingAcks(item.id)); setState("idle"); }
    catch (e) { setState(message(e)); }
  };
  return (
    <section className="reach" aria-label="Người chưa xác nhận">
      {item.ack_deadline && <p className="case-none">Hạn xác nhận: {whenText(item.ack_deadline, t)}</p>}
      {list === null ? <button type="button" className="fluent-btn-secondary" disabled={state === "loading"} onClick={() => void load()}>{state === "loading" ? "Đang tải…" : "Xem ai chưa xác nhận"}</button>
        : list.total === 0 ? <p role="status" className="case-none">Mọi người nhận đã xác nhận.</p> : (
          <>
            <p role="status">{list.total} người chưa xác nhận{list.items.length < list.total ? `, dưới đây là ${list.items.length} người` : ""}.</p>
            <div className="ann-pending" tabIndex={0} role="group" aria-label="Danh sách chưa xác nhận">
              <table className="campus-table">
                <thead><tr><th scope="col">Người nhận</th><th scope="col">Lớp</th></tr></thead>
                <tbody>{list.items.map(p => <tr key={p.subject_id}><th scope="row">{p.display_name || "Tài khoản không còn trong danh bạ"}</th><td>{p.class_code || "Không thuộc lớp"}</td></tr>)}</tbody>
              </table>
            </div>
          </>
        )}
      {state !== "idle" && state !== "loading" && <p role="alert" className="campus-field-error">{state}</p>}
    </section>
  );
}

/** Reach numbers of one announcement, with editing and withdrawal folded below while it is still out. */
function Sent({ item, onClose, onDone }: { item: AuthoredItem; onClose: () => void; onDone: () => void }) {
  return (
    <AccessibleDialog closeOnBackdrop={false} open onClose={onClose} labelledBy="ann-sent-title" className="campus-sheet">
      <div className="campus-sheet-head">
        <div><p className="news-row"><StatusPill status={item.status} /><span>{item.code}</span></p><h2 id="ann-sent-title">{item.title}</h2></div>
        <IconButton label="Đóng" icon={<X size={20} />} onClick={onClose} />
      </div>
      <Stats id={item.id} />
      {item.requires_ack && item.status === "PUBLISHED" && <PendingAcks item={item} />}
      {item.pending_revision && (
        <>
          <p className="campus-alert" data-tone="warning">Bản sửa này đang chờ người thứ hai duyệt. Người nhận vẫn thấy bản hiện tại.</p>
          <p className="case-none">Ghi chú thay đổi: {item.pending_revision.change_note}</p>
          <Content label="Bản sửa chờ duyệt" version={item.pending_revision} />
        </>
      )}
      {item.status === "PUBLISHED" && <Revise item={item} onDone={onDone} />}
      {item.status === "PUBLISHED" && <Withdraw item={item} onDone={onDone} />}
    </AccessibleDialog>
  );
}

/** What can still be done with one that has not gone out: take a draft up again or delete it, call a scheduled one back. */
function Unsent({ item, onEdit, onDone, onError }: { item: AuthoredItem; onEdit?: (item: AuthoredItem) => void; onDone: () => void; onError: (message: string) => void }) {
  const t = useT();
  const confirm = useConfirm();
  const run = async (call: () => Promise<unknown>) => { try { await call(); onDone(); } catch (e) { onDone(); onError(message(e)); } }; // read again: it may have changed, or be done
  const remove = async () => {
    if (await confirm({ title: "Xóa bản nháp này?", description: <p>Bản nháp <strong>{item.title}</strong> sẽ không còn trong danh sách của bạn. Chưa ai nhận thông báo này.</p>,
      details: [{ label: "Mã", value: item.code }], confirmLabel: "Xóa bản nháp", destructive: true })) await run(() => announcementsApi.deleteDraft(item.id));
  };
  const hold = async () => {
    if (await confirm({ title: "Hủy lịch gửi?", description: <p>Thông báo <strong>{item.title}</strong> sẽ không tự gửi nữa và trở lại thành bản nháp để bạn sửa.</p>,
      details: [{ label: "Đang hẹn gửi", value: whenText(item.publish_at, t) }], confirmLabel: "Hủy lịch gửi" })) await run(() => announcementsApi.unschedule(item.id));
  };
  const takeBack = async () => {
    if (await confirm({ title: "Lấy lại thông báo đang chờ duyệt?", description: <p>Thông báo <strong>{item.title}</strong> sẽ rời hàng chờ duyệt và trở lại thành bản nháp để bạn sửa.</p>,
      details: [{ label: "Mã", value: item.code }], confirmLabel: "Lấy lại để sửa" })) await run(() => announcementsApi.unschedule(item.id));
  };
  if (item.status === "PENDING_APPROVAL") return <button type="button" className="fluent-btn-secondary" onClick={() => void takeBack()}>Lấy lại để sửa</button>;
  if (item.status === "SCHEDULED") return <button type="button" className="fluent-btn-secondary" onClick={() => void hold()}>Hủy lịch gửi</button>;
  if (item.status !== "DRAFT") return null;
  return (
    <div className="campus-entry-actions">
      <button type="button" className="campus-text-button" data-tone="danger" onClick={() => void remove()}>Xóa bản nháp</button>
      {onEdit && <button type="button" className="fluent-btn-secondary" onClick={() => onEdit(item)}>Soạn tiếp</button>}
    </div>
  );
}

/** For announcement authors and approvers: what they sent with reach numbers, withdraw with a confirm step, and the approval queue.
 *  `show` narrows it to one of the two (the page puts them behind tabs); `approver` is false for lecturers, who write but do not approve (UAM announcement.approve); `onApprovals` tells the page how many wait, `onEdit` takes a draft up again. */
export function AnnouncementManager({ show, approver = true, onApprovals, onEdit }: { show?: "sent" | "approvals"; approver?: boolean; onApprovals?: (count: number) => void; onEdit?: (item: AuthoredItem) => void }) {
  const t = useT();
  const secondApproval = useFeature("announcements.second_approval");
  const [authored, setAuthored] = useState<AuthoredItem[] | null>(null);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [queueFailed, setQueueFailed] = useState(false); // "could not be read" is not "nothing waits"
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const load = useCallback(() => {
    setFailed(null);
    announcementsApi.authored().then(r => { setAuthored(r.items); setError(null); }).catch(e => setError(message(e)));
    // The queue exists only while second approval is on (otherwise the route is closed, 404).
    if (secondApproval && approver) announcementsApi.approvals().then(r => { setApprovals(r.items); setQueueFailed(false); })
      .catch(e => { setApprovals([]); setQueueFailed(!(e instanceof ApiClientError && (e.status === 403 || e.status === 404))); });
    else { setApprovals([]); setQueueFailed(false); }
  }, [secondApproval, approver]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { onApprovals?.(approvals.length); }, [approvals.length, onApprovals]);
  useEffect(() => {
    window.addEventListener(ANNOUNCEMENTS_CHANGED, load);
    return () => window.removeEventListener(ANNOUNCEMENTS_CHANGED, load);
  }, [load]);
  const changed = () => { setOpen(null); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); };
  const opened = authored?.find(item => item.id === open);
  return (
    <>
      {queueFailed && <p role="alert" className="campus-alert" data-tone="warning"><span>Chưa tải được danh sách thông báo chờ duyệt.</span> <button type="button" className="campus-text-button" onClick={load}>Thử lại</button></p>}
      {approvals.length > 0 && (
        <section aria-label="Chờ duyệt" hidden={show === "sent"}>
          {!show && <h2 className="ann-heading">Chờ duyệt ({approvals.length})</h2>}
          <ul className="ann-approvals">{approvals.map(item => <Approval key={item.id} item={item} onDone={changed} />)}</ul>
        </section>
      )}
      <section aria-label="Thông báo đã soạn" className="campus-panel" hidden={show === "approvals"}>
        {error ? (
          <div role="alert" className="campus-empty-state"><Megaphone aria-hidden="true" /><p>{error}</p><button type="button" className="fluent-btn-secondary" onClick={load}>Thử lại</button></div>
        ) : !authored ? (
          <div role="status"><span className="sr-only">Đang tải…</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /></div>
        ) : authored.length === 0 ? (
          <div className="campus-empty-state"><Megaphone aria-hidden="true" /><h2>Bạn chưa soạn thông báo nào</h2><p>Thông báo bạn gửi sẽ hiện ở đây, kèm số người đã đọc.</p></div>
        ) : (
          <>
          {failed && <p role="alert" className="campus-alert" data-tone="danger">{failed}</p>}
          <ul className="campus-entries">{authored.map(item => (
            <li key={item.id} className="campus-entry">
              <div className="campus-entry-what">
                <strong>{item.title}</strong>
                <span className="news-row">
                  <StatusPill status={item.status} />
                  {item.revision_pending && <span className="campus-pill" data-tone="warning">Bản sửa chờ duyệt</span>}
                  {item.sent_first === "WAITING" && item.status !== "WITHDRAWN" && <span className="campus-pill" data-tone="warning">Chờ người thứ hai xem lại</span>}
                  <span>{item.code}</span>
                </span>
                <small>{item.published_at ? `Gửi ${whenIn(item.published_at, t)} · ` : item.publish_at && item.status !== "DRAFT" ? `Hẹn gửi ${whenText(item.publish_at, t)} · ` : ""}Hết hạn {whenIn(item.expires_at, t)}</small>
                {item.review_note && <small className="ann-returned">Bị trả lại: {item.review_note}</small>}
              </div>
              {["PUBLISHED", "WITHDRAWN", "EXPIRED"].includes(item.status) && (
                <button type="button" className="fluent-btn-secondary" aria-haspopup="dialog" onClick={() => setOpen(item.id)}>{item.status === "PUBLISHED" ? "Số liệu, sửa, thu hồi" : "Xem số liệu"}</button>
              )}
              <Unsent item={item} onEdit={onEdit} onDone={changed} onError={setFailed} />
            </li>
          ))}</ul>
          </>
        )}
      </section>
      {opened && <Sent item={opened} onClose={() => setOpen(null)} onDone={changed} />}
    </>
  );
}
