"use client";

import React, { useEffect, useMemo, useState } from "react";
import { announcementsApi, type Audience, type AudienceCount } from "../../lib/announcements-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { ANNOUNCEMENTS_CHANGED } from "./AnnouncementManager";

const ROLES = [["STUDENT", "Sinh viên"], ["LECTURER", "Giảng viên"], ["SUPPORT_OFFICER", "Cán bộ"]];
const CATEGORIES = [["ACADEMIC", "Học vụ"], ["EXAM", "Thi"], ["FINANCE", "Học phí"], ["STUDENT_AFFAIRS", "Công tác sinh viên"], ["FACILITIES", "Cơ sở vật chất"], ["EVENT", "Sự kiện"], ["SYSTEM", "Hệ thống"]];

const split = (text: string) => text.split(",").map(s => s.trim()).filter(Boolean);
const message = (error: unknown) => (error instanceof Error ? error.message : "Không thực hiện được.");

const LABEL = "block text-sm font-medium text-[var(--text-primary)]";
const FIELD = "fluent-input mt-1 block w-full px-3 py-2";
const CHECK = "inline-flex items-center gap-2 text-sm";

function Req() {
  return <span className="ml-0.5 text-[var(--color-danger)]" aria-hidden="true">*</span>;
}

export function AnnouncementCompose() {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [category, setCategory] = useState("ACADEMIC");
  const [priority, setPriority] = useState<"NORMAL" | "IMPORTANT" | "URGENT">("NORMAL");
  const [roles, setRoles] = useState<string[]>([]);
  const [faculties, setFaculties] = useState("");
  const [classes, setClasses] = useState("");
  const [everyone, setEveryone] = useState(false);
  const [expires, setExpires] = useState("");
  const [count, setCount] = useState<AudienceCount | null>(null);
  const [busy, setBusy] = useState(false);
  const confirm = useConfirm();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const audience: Audience = useMemo(() => ({
    groups: [everyone ? {} : { roles, faculty_codes: split(faculties), class_codes: split(classes) }],
  }), [everyone, roles, faculties, classes]);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      announcementsApi.audienceCount(audience).then(setCount).catch(() => setCount(null));
    }, 400);
    return () => window.clearTimeout(handle);
  }, [audience]);

  const toggleRole = (role: string) => setRoles(current => current.includes(role) ? current.filter(r => r !== role) : [...current, role]);

  const missing = [!title.trim() && "tiêu đề", !body.trim() && "nội dung", !expires && "thời điểm hết hạn",
    !everyone && roles.length === 0 && !faculties.trim() && !classes.trim() && "đối tượng nhận"].filter(Boolean) as string[];

  // One floating card: the server's preview (recipient count, approval, warnings) is the confirmation the author answers.
  const send = async () => {
    setError(null); setNotice(null); setBusy(true);
    try {
      const created = await announcementsApi.createDraft({ title, body, category, priority, audience, expires_at: new Date(expires).toISOString() });
      const preview = await announcementsApi.publishPreview(created.id);
      const ok = await confirm({
        title: "Gửi thông báo?",
        description: <>
          Gửi cho {preview.summary.total} người{preview.summary.needs_approval ? " — cần người thứ hai duyệt" : ""}.
          {preview.warnings.map(w => <span key={w} className="mt-1 block text-[var(--color-warning,#b45309)]">Cảnh báo: {w}</span>)}
        </>,
        details: [
          { label: "Tiêu đề", value: title },
          { label: "Mức độ", value: priority === "URGENT" ? "Khẩn" : priority === "IMPORTANT" ? "Quan trọng" : "Thường" },
          { label: "Hết hạn", value: new Date(expires).toLocaleString("vi-VN") },
        ],
        confirmLabel: "Xác nhận gửi", cancelLabel: "Quay lại sửa",
      });
      if (!ok) { setNotice("Đã lưu bản nháp, chưa gửi."); return; }
      const result = await announcementsApi.publishConfirm(preview.preview_id, preview.confirmation_token);
      setNotice(result.status === "PENDING_APPROVAL" ? "Đã gửi, đang chờ người thứ hai duyệt." : result.status === "SCHEDULED" ? "Đã hẹn giờ gửi." : "Đã gửi thông báo.");
      setTitle(""); setBody("");
      window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED));
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };

  return (
    <section className="campus-card max-w-3xl space-y-4 p-4 sm:p-6" aria-label="Soạn thông báo">
      {error && <p role="alert" className="campus-alert text-sm" data-tone="danger">{error}</p>}
      {notice && <p role="status" className="campus-alert text-sm" data-tone="success">{notice}</p>}
      <p className="text-xs text-[var(--text-secondary)]">Mục có dấu <span className="text-[var(--color-danger)]">*</span> là bắt buộc.</p>
      <label className={LABEL}>Tiêu đề<Req /><input className={FIELD} value={title} onChange={e => setTitle(e.target.value)} maxLength={200} required /></label>
      <label className={LABEL}>Nội dung<Req /><textarea className={FIELD} value={body} onChange={e => setBody(e.target.value)} rows={6} maxLength={10000} required /></label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className={LABEL}>Loại
          <select className={FIELD} value={category} onChange={e => setCategory(e.target.value)}>{CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </label>
        <label className={LABEL}>Mức độ
          <select className={FIELD} value={priority} onChange={e => setPriority(e.target.value as typeof priority)}>
            <option value="NORMAL">Thường</option><option value="IMPORTANT">Quan trọng</option><option value="URGENT">Khẩn</option>
          </select>
        </label>
      </div>
      <fieldset className="space-y-3 rounded-xl border border-[var(--border-color)] p-4">
        <legend className="px-1 text-sm font-semibold">Đối tượng nhận<Req /></legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          <label className={CHECK}><input type="checkbox" checked={everyone} onChange={e => setEveryone(e.target.checked)} /> Toàn trường</label>
          {!everyone && ROLES.map(([v, l]) => <label key={v} className={CHECK}><input type="checkbox" checked={roles.includes(v)} onChange={() => toggleRole(v)} /> {l}</label>)}
        </div>
        {!everyone && (
          <div className="grid gap-4 sm:grid-cols-2">
            <label className={LABEL}>Khoa (cách nhau bằng dấu phẩy)<input className={FIELD} value={faculties} onChange={e => setFaculties(e.target.value)} /></label>
            <label className={LABEL}>Lớp (cách nhau bằng dấu phẩy)<input className={FIELD} value={classes} onChange={e => setClasses(e.target.value)} /></label>
          </div>
        )}
        <p className="text-sm text-[var(--text-secondary)]" role="status" aria-live="polite">{count ? `Sẽ gửi cho ${count.total} người${count.warnings.includes("LARGE_AUDIENCE") ? " (nhóm lớn)" : ""}${count.total === 0 ? " — chưa có người nhận" : ""}.` : "Đang tính số người nhận…"}</p>
      </fieldset>
      <label className={LABEL}>Hết hạn lúc<Req /><input className={FIELD} type="datetime-local" value={expires} onChange={e => setExpires(e.target.value)} required />
        <span className="mt-1 block text-xs font-normal text-[var(--text-secondary)]">Sau thời điểm này thông báo tự ẩn khỏi hộp thư người nhận.</span>
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <button className="fluent-btn-primary" disabled={busy || missing.length > 0} onClick={() => void send()}>{busy ? "Đang chuẩn bị…" : "Xem trước khi gửi"}</button>
        {missing.length > 0 && <span className="text-xs text-[var(--text-secondary)]">Còn thiếu: {missing.join(", ")}.</span>}
      </div>
    </section>
  );
}
