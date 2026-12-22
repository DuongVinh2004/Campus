"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, ChevronDown, Megaphone, PencilLine, Undo2 } from "lucide-react";
import { announcementsApi, type AnnouncementLink, type AnnouncementStats, type AnnouncementSummary, type ApprovalItem, type Audience } from "../../lib/announcements-api";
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

const FIELD = "fluent-input mt-1 block w-full px-3 py-2 text-sm";
const LABEL = "block text-sm font-medium text-[var(--text-primary)]";

function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "Không thực hiện được. Hãy thử lại.";
}

function dateTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function StatusPill({ status }: { status: string }) {
  const s = ANNOUNCEMENT_STATUS[status] ?? { label: status, tone: "neutral" as const };
  return <span className="campus-pill" data-tone={s.tone}>{s.label}</span>;
}

function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] px-3 py-2">
      <p className="text-xs text-[var(--text-secondary)]">{label}</p>
      <p className="text-lg font-semibold text-[var(--text-primary)]">{value}</p>
      {hint && <p className="text-xs text-[var(--text-secondary)]">{hint}</p>}
    </div>
  );
}

function Stats({ id }: { id: string }) {
  const [stats, setStats] = useState<AnnouncementStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { announcementsApi.stats(id).then(setStats).catch(e => setError(message(e))); }, [id]);
  if (error) return <p role="alert" className="campus-alert text-sm" data-tone="danger">{error}</p>;
  if (!stats) return <p role="status" className="text-sm text-[var(--text-secondary)]">Đang tải số liệu…</p>;
  const rows = (label: string, items: AnnouncementStats["by_faculty"]) => items.length > 0 && (
    <table className="w-full text-left text-sm">
      <caption className="mb-1 text-left text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">{label}</caption>
      <thead className="text-xs text-[var(--text-secondary)]">
        <tr><th scope="col" className="py-1 font-medium">Nhóm</th><th scope="col" className="py-1 font-medium">Đã gửi</th><th scope="col" className="py-1 font-medium">Đã đọc</th><th scope="col" className="py-1 font-medium">Đã xác nhận</th></tr>
      </thead>
      <tbody className="divide-y divide-[var(--border-color)]">
        {items.map(r => <tr key={r.key}><th scope="row" className="py-1 font-medium">{r.key === "khác" ? "Nhóm nhỏ (gộp)" : r.key}</th><td>{r.delivered}</td><td>{r.read}</td><td>{r.acked}</td></tr>)}
      </tbody>
    </table>
  );
  return (
    <div className="space-y-3">
      <p className="sr-only">Đã gửi {stats.delivered} · đã đọc {stats.read} ({Math.round(stats.read_rate * 100)}%) · đã xác nhận {stats.acked}</p>
      <div className="grid grid-cols-3 gap-2" aria-hidden="true">
        <Stat label="Đã gửi" value={stats.delivered} />
        <Stat label="Đã đọc" value={stats.read} hint={`${Math.round(stats.read_rate * 100)}%`} />
        <Stat label="Đã xác nhận" value={stats.acked} />
      </div>
      {rows("Theo khoa", stats.by_faculty ?? [])}
      {rows("Theo khóa", stats.by_cohort ?? [])}
      <p className="text-xs text-[var(--text-secondary)]">Nhóm dưới 5 người được gộp vào &quot;Nhóm nhỏ&quot; để không lộ từng người.</p>
    </div>
  );
}

function Withdraw({ item, onDone }: { item: AnnouncementSummary; onDone: () => void }) {
  const confirm = useConfirm();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setError(null); setBusy(true);
    try {
      const preview = await announcementsApi.withdrawPreview(item.id, reason.trim());
      const ok = await confirm({
        title: "Xác nhận thu hồi thông báo",
        description: <>Thu hồi <strong>{item.title}</strong>: {preview.summary.delivered} người đã nhận sẽ thấy thông báo là đã thu hồi
          {preview.summary.knowledge_revoked ? "; bản trong kho tri thức cũng được gỡ" : ""}.</>,
        details: [{ label: "Mã", value: item.code }, { label: "Lý do", value: reason.trim() }],
        confirmLabel: "Xác nhận thu hồi", destructive: true,
      });
      if (!ok) return;
      await announcementsApi.withdrawConfirm(preview.preview_id, preview.confirmation_token);
      onDone();
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2 rounded-xl border border-[var(--color-danger-border)] bg-[var(--color-danger-subtle)] p-3">
      <h4 className="flex items-center gap-2 text-sm font-semibold text-[var(--color-danger)]"><Undo2 className="h-4 w-4" aria-hidden="true" />Thu hồi thông báo</h4>
      <label className={LABEL}>Lý do thu hồi<input className={FIELD} value={reason} maxLength={300} onChange={e => setReason(e.target.value)} placeholder="Ít nhất 10 ký tự, người nhận sẽ thấy" /></label>
      <button type="button" className="fluent-btn-secondary text-sm" disabled={busy || reason.trim().length < 10} onClick={() => void run()}>Xem trước khi thu hồi</button>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
    </div>
  );
}

function Revise({ item, onDone }: { item: AnnouncementSummary; onDone: () => void }) {
  const confirm = useConfirm();
  const [title, setTitle] = useState(item.title);
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [material, setMaterial] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setError(null); setBusy(true);
    const changes = { change_note: note.trim(), material, ...(title.trim() !== item.title ? { title: title.trim() } : {}), ...(body.trim() ? { body: body.trim() } : {}) };
    try {
      const preview = await announcementsApi.revisionPreview(item.id, changes);
      const ok = await confirm({
        title: "Xác nhận sửa thông báo",
        description: preview.summary.needs_approval
          ? `Bản sửa cần người thứ hai duyệt. Người nhận vẫn thấy bản hiện tại cho tới khi được duyệt${preview.summary.material ? ", sau đó được báo lại" : ""}.`
          : `Lưu thành lần cập nhật ${preview.summary.revision}${preview.summary.material ? "; người đã nhận sẽ được báo lại" : ""}.`,
        details: [{ label: "Mã", value: item.code }, { label: "Ghi chú thay đổi", value: note.trim() }],
        confirmLabel: "Xác nhận sửa",
      });
      if (!ok) return;
      await announcementsApi.revisionConfirm(preview.preview_id, preview.confirmation_token);
      onDone();
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };
  return (
    <fieldset className="space-y-2 rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-3">
      <legend className="flex items-center gap-2 px-1 text-sm font-semibold"><PencilLine className="h-4 w-4" aria-hidden="true" />Sửa thông báo đã gửi</legend>
      <label className={LABEL}>Tiêu đề<input className={FIELD} value={title} maxLength={200} onChange={e => setTitle(e.target.value)} /></label>
      <label className={LABEL}>Nội dung mới (để trống nếu giữ nguyên)<textarea className={FIELD} value={body} rows={4} onChange={e => setBody(e.target.value)} /></label>
      <label className={LABEL}>Ghi chú thay đổi (người nhận sẽ thấy)<input className={FIELD} value={note} maxLength={300} onChange={e => setNote(e.target.value)} /></label>
      <label className="inline-flex items-center gap-2 text-sm"><input type="checkbox" checked={material} onChange={e => setMaterial(e.target.checked)} /> Thay đổi quan trọng (báo lại cho người đã nhận)</label>
      <div><button type="button" className="fluent-btn-secondary text-sm" disabled={busy || note.trim().length < 5} onClick={() => void run()}>Xem trước bản sửa</button></div>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
    </fieldset>
  );
}

const ROLE_LABEL: Record<string, string> = { STUDENT: "Sinh viên", LECTURER: "Giảng viên", SUPPORT_OFFICER: "Cán bộ", KNOWLEDGE_ADMIN: "Quản trị tri thức",
  KNOWLEDGE_CONTRIBUTOR: "Cộng tác viên tri thức", SYSTEM_ADMIN: "Quản trị hệ thống", TRAINING_OFFICER: "Phòng Đào tạo", ACADEMIC_BOARD: "Hội đồng đào tạo", DEPARTMENT_HEAD: "Trưởng bộ môn" };

function audienceText(audience: Audience): string {
  const groups = audience.groups.map(g => [
    g.roles?.length ? g.roles.map(r => ROLE_LABEL[r] ?? r).join(", ") : "",
    g.faculty_codes?.length ? `khoa ${g.faculty_codes.join(", ")}` : "",
    g.cohorts?.length ? `khóa ${g.cohorts.join(", ")}` : "",
    g.class_codes?.length ? `lớp ${g.class_codes.join(", ")}` : "",
    g.offering_ids?.length ? `lớp học phần ${g.offering_ids.join(", ")}` : "",
    g.subjects?.length ? `${g.subjects.length} người được chọn đích danh` : "",
  ].filter(Boolean).join(" · ") || "Toàn trường");
  return groups.join("; hoặc ") + (audience.include_guests ? " (gồm cả khách)" : "");
}

interface Version { title: string; body: string; links: AnnouncementLink[]; expires_at: string; ack_deadline: string | null }

function Content({ label, version }: { label: string; version: Version }) {
  return (
    <section aria-label={label} className="min-w-0 space-y-1 rounded-lg bg-[var(--surface-subtle)] p-3 text-sm">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">{label}</h4>
      <p className="font-semibold break-words">{version.title}</p>
      <p className="whitespace-pre-wrap break-words">{version.body}</p>
      {version.links.length > 0 && (
        <ul className="break-all">{version.links.map((link, i) => <li key={i}>{link.url ? <>{link.label}: <a href={link.url} target="_blank" rel="noopener noreferrer">{link.url}</a></> : link.label}</li>)}</ul>
      )}
      <p className="text-xs text-[var(--text-secondary)]">Hết hạn: {dateTime(version.expires_at)}{version.ack_deadline ? ` · Hạn xác nhận: ${dateTime(version.ack_deadline)}` : ""}</p>
    </section>
  );
}

function Approval({ item, onDone }: { item: ApprovalItem; onDone: () => void }) {
  const confirm = useConfirm();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const revision = item.kind === "REVISION";
  const act = async (approve: boolean) => {
    setError(null);
    const what = revision ? "bản sửa" : "thông báo";
    const ok = await confirm({
      title: approve ? `Duyệt ${what}?` : `Từ chối ${what}?`,
      description: !approve ? "Người soạn sẽ thấy ghi chú từ chối của bạn."
        : revision ? "Bản sửa sẽ thay bản đang phát ngay sau khi duyệt." : "Thông báo sẽ được gửi tới người nhận ngay sau khi duyệt.",
      details: [{ label: "Tiêu đề", value: item.title }, { label: "Đơn vị", value: item.issuer_unit }, ...(note.trim() ? [{ label: "Ghi chú", value: note.trim() }] : [])],
      confirmLabel: approve ? "Duyệt" : "Từ chối", destructive: !approve,
    });
    if (!ok) return;
    try { await (approve ? announcementsApi.approve : announcementsApi.reject)(item.id, note.trim(), item.row_version); onDone(); }
    catch (e) { setError(message(e)); }
  };
  return (
    <li className="space-y-2 rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <strong className="text-sm">{item.title}</strong>
        {revision && <span className="campus-pill" data-tone="info">Bản sửa</span>}
        <span className="campus-pill" data-tone={item.priority === "URGENT" ? "danger" : item.priority === "IMPORTANT" ? "warning" : "neutral"}>{PRIORITY[item.priority] ?? item.priority}</span>
        <span className="text-xs text-[var(--text-secondary)]">{item.issuer_unit}</span>
      </div>
      <p className="text-xs text-[var(--text-secondary)]">Đối tượng nhận: {audienceText(item.audience)} ({item.audience_total} người)
        {item.publish_at && !revision ? ` · Hẹn gửi: ${dateTime(item.publish_at)}` : ""}{item.requires_ack ? " · Yêu cầu xác nhận đã đọc" : ""}</p>
      {(item.proposed ?? item).injection_flagged && <p className="campus-alert text-sm" data-tone="danger">Nội dung có dấu hiệu chèn lệnh cho trợ lý. Đọc kỹ trước khi duyệt.</p>}
      {item.proposed ? (
        <>
          <p className="text-sm">Ghi chú thay đổi: {item.proposed.change_note}{item.proposed.material ? " (báo lại cho người đã nhận)" : ""}</p>
          <div className="grid gap-2 sm:grid-cols-2"><Content label="Bản đang phát" version={item} /><Content label="Bản sửa đề nghị" version={item.proposed} /></div>
        </>
      ) : <Content label="Nội dung chờ duyệt" version={item} />}
      <label className={LABEL}>Ghi chú của người duyệt<input className={FIELD} value={note} maxLength={300} onChange={e => setNote(e.target.value)} placeholder="Bắt buộc khi từ chối (ít nhất 8 ký tự)" /></label>
      <div className="flex gap-2">
        <button type="button" className="fluent-btn-primary text-sm" onClick={() => void act(true)}>Duyệt</button>
        <button type="button" className="fluent-btn-secondary text-sm" disabled={note.trim().length < 8} onClick={() => void act(false)}>Từ chối</button>
      </div>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
    </li>
  );
}

/** For announcement authors and approvers: what they sent with reach numbers, withdraw with a confirm step, and the approval queue. */
export function AnnouncementManager() {
  const secondApproval = useFeature("announcements.second_approval");
  const [authored, setAuthored] = useState<AnnouncementSummary[] | null>(null);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    announcementsApi.authored().then(r => setAuthored(r.items)).catch(e => setError(message(e)));
    // The queue exists only while second approval is on (otherwise the route is closed, 404); 403 for authors who do not approve.
    if (secondApproval) announcementsApi.approvals().then(r => setApprovals(r.items)).catch(() => setApprovals([]));
    else setApprovals([]);
  }, [secondApproval]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    window.addEventListener(ANNOUNCEMENTS_CHANGED, load);
    return () => window.removeEventListener(ANNOUNCEMENTS_CHANGED, load);
  }, [load]);
  const changed = () => { setOpen(null); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); };
  return (
    <div className="space-y-6">
      {approvals.length > 0 && (
        <section aria-label="Chờ duyệt" className="campus-card max-w-3xl space-y-3 p-4 sm:p-6">
          <h2 className="text-base font-semibold">Chờ duyệt ({approvals.length})</h2>
          <ul className="space-y-3">{approvals.map(item => <Approval key={item.id} item={item} onDone={changed} />)}</ul>
        </section>
      )}
      <section aria-label="Thông báo đã soạn" className="campus-card max-w-3xl space-y-3 p-4 sm:p-6">
        <h2 className="flex items-center gap-2 text-base font-semibold"><Megaphone className="h-4 w-4" aria-hidden="true" />Thông báo đã soạn</h2>
        {error && <p role="alert" className="campus-alert text-sm" data-tone="danger">{error}</p>}
        {!authored ? <p role="status" className="text-sm text-[var(--text-secondary)]">Đang tải…</p> : authored.length === 0 ? (
          <p className="rounded-xl border border-dashed border-[var(--border-color)] p-4 text-center text-sm text-[var(--text-secondary)]">Chưa có thông báo nào.</p>
        ) : (
          <ul className="divide-y divide-[var(--border-color)]">{authored.map(item => (
            <li key={item.id} className="space-y-3 py-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <p className="font-semibold text-[var(--text-primary)] break-words">{item.title}</p>
                  <p className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                    <StatusPill status={item.status} />
                    {item.revision_pending && <span className="campus-pill" data-tone="warning">Bản sửa chờ duyệt</span>}
                    <span>{item.code}</span>
                    <span>Gửi: {dateTime(item.published_at)}</span>
                    <span>Hết hạn: {dateTime(item.expires_at)}</span>
                  </p>
                </div>
                {["PUBLISHED", "WITHDRAWN", "EXPIRED"].includes(item.status) && (
                  <button type="button" className="fluent-btn-secondary inline-flex items-center gap-1 text-sm" aria-expanded={open === item.id}
                    onClick={() => setOpen(open === item.id ? null : item.id)}>
                    <BarChart3 className="h-4 w-4" aria-hidden="true" />Số liệu và thao tác
                    <ChevronDown className={`h-4 w-4 transition-transform ${open === item.id ? "rotate-180" : ""}`} aria-hidden="true" />
                  </button>
                )}
              </div>
              {open === item.id && (
                <div className="space-y-3 rounded-xl bg-[var(--surface-subtle)] p-3">
                  <Stats id={item.id} />
                  {item.status === "PUBLISHED" && <Revise item={item} onDone={changed} />}
                  {item.status === "PUBLISHED" && <Withdraw item={item} onDone={changed} />}
                </div>
              )}
            </li>
          ))}</ul>
        )}
      </section>
    </div>
  );
}
