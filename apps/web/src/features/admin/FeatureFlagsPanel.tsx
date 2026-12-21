"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { featuresApi, type FeatureAdminList, type FeatureAuditRow, type FeatureItem, type FeaturePreview } from "../../lib/features-api";

type Filter = "all" | "off" | "override" | "restart";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Không thực hiện được. Thử lại sau.";
}

const SOURCE_LABEL: Record<string, string> = {
  default: "Mặc định", profile: "Hồ sơ cấu hình", env: "Biến môi trường", override: "Quản trị đặt", emergency_off: "Tắt khẩn cấp", locked: "Lõi, luôn bật",
};
// The registry's areas (campus247/features/registry.py AREAS) as section titles.
const AREA_LABEL: Record<string, string> = {
  core: "Lõi hệ thống", chat: "Trò chuyện", assistant: "Trợ lý cá nhân", services: "Dịch vụ học vụ", campus: "Khuôn viên", learning: "Học liệu",
  knowledge: "Kho tri thức", admin: "Quản trị", web: "Giao diện", ai: "Trí tuệ nhân tạo", announcements: "Thông báo", policy: "Quy chế",
  agent: "Trợ lý làm thủ tục", proactive: "Nhắc việc", input: "Nhập liệu", output: "Đầu ra", identity: "Danh tính", notifications: "Hộp thư",
  tickets: "Yêu cầu hỗ trợ", rooms: "Phòng học", schedule: "Lịch học", reminders: "Nhắc lịch", ops: "Vận hành",
};

/** The server's reason codes ("DEPENDENCY_OFF:chat.assistant") in words; a code we do not know stays readable, never raw. */
export function reasonText(code: string, titles: Record<string, string> = {}): string {
  const [kind, detail] = code.split(":", 2);
  switch (kind) {
    case "CONFIGURED_OFF": return "đang đặt tắt";
    case "EMERGENCY_OFF": return "tắt khẩn cấp";
    case "AUDIENCE_EXCLUDED": return "chỉ bật cho một nhóm";
    case "NOT_WIRED_RESTART_REQUIRED": return "cần khởi động lại";
    case "DEPENDENCY_OFF": return `phụ thuộc "${titles[detail] ?? detail}" đang tắt`;
    case "SYSTEM_STATE": return "hệ thống chưa sẵn sàng";
    default: return "tắt vì lý do khác";
  }
}

function statusLabel(item: FeatureItem): string {
  if (item.locked) return "Luôn bật";
  return item.effective_for_all ? "Bật" : "Tắt";
}

export function FeatureFlagsPanel() {
  const [data, setData] = useState<FeatureAdminList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [tab, setTab] = useState<"flags" | "history">("flags");
  const [audit, setAudit] = useState<FeatureAuditRow[]>([]);
  const [editing, setEditing] = useState<FeatureItem | null>(null);
  const [reason, setReason] = useState("");
  const [target, setTarget] = useState<string>("false");
  const [preview, setPreview] = useState<FeaturePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const dialog = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await featuresApi.adminList());
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (tab !== "history") return;
    featuresApi.audit().then(r => setAudit(r.items)).catch(e => setError(errorText(e)));
  }, [tab, data?.version]);

  const close = () => {
    setEditing(null); setPreview(null); setReason("");
    opener.current?.focus();  // focus goes back to the "Đổi" button that opened the dialog
  };
  useEffect(() => {
    if (!editing) return;
    dialog.current?.querySelector<HTMLElement>("select, input, button")?.focus();
  }, [editing]);

  const startPreview = async (remove = false) => {
    if (!editing || !data) return;
    setBusy(true);
    try {
      const value: boolean | string = editing.variants.length ? target : target === "true";
      setPreview(await featuresApi.preview(editing.key, { value: remove ? undefined : value, reason, expected_version: data.version, remove }));
      setError(null);
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };

  const confirm = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      await featuresApi.confirm(preview.preview_id, preview.confirmation_token, `ff-${preview.preview_id}`);
      setNotice("Đã lưu thay đổi. Dữ liệu của tính năng được giữ nguyên.");
      close();
      await load();
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };

  if (!data) {
    return <div className="campus-card" role="status">{error ?? "Đang tải danh sách tính năng…"}</div>;
  }
  const items = data.items.filter(item =>
    filter === "off" ? !item.effective_for_all : filter === "override" ? item.configured.source === "override"
      : filter === "restart" ? item.off_reasons.includes("NOT_WIRED_RESTART_REQUIRED") : true);
  const areas = Array.from(new Set(items.map(i => i.area)));
  const titles = Object.fromEntries(data.items.map(i => [i.key, i.title]));

  return (
    <section className="space-y-4" aria-label="Cờ tính năng">
      {error && <p role="alert" className="campus-alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {data.store_error && <p role="alert">Không đọc được kho cờ; đang dùng giá trị đã biết cuối cùng.</p>}
      <div role="tablist" className="flex gap-2">
        <button className="fluent-btn-secondary" role="tab" aria-selected={tab === "flags"} onClick={() => setTab("flags")}>Tính năng</button>
        <button className="fluent-btn-secondary" role="tab" aria-selected={tab === "history"} onClick={() => setTab("history")}>Lịch sử</button>
      </div>
      {tab === "history" ? (
        audit.length === 0 ? <p>Chưa có thay đổi nào.</p> : (
          <ul>{audit.map(row => (
            <li key={row.id}>{row.at} · {row.key} → {row.after.removed ? "gỡ ghi đè" : String(row.after.value)} · {row.reason}</li>
          ))}</ul>
        )
      ) : (
        <>
          <label>Lọc{" "}
            <select value={filter} onChange={e => setFilter(e.target.value as Filter)}>
              <option value="all">Tất cả</option><option value="off">Đang tắt</option>
              <option value="override">Có ghi đè</option><option value="restart">Cần khởi động lại</option>
            </select>
          </label>
          {items.length === 0 && <p>Không có tính năng nào khớp bộ lọc.</p>}
          {areas.map(area => (
            <div key={area}>
              <h2 className="text-base font-semibold">{AREA_LABEL[area] ?? "Khác"}</h2>
              <table className="campus-table">
                <thead><tr><th>Tính năng</th><th>Trạng thái</th><th>Nguồn</th><th>Lối vào</th><th /></tr></thead>
                <tbody>{items.filter(i => i.area === area).map(item => (
                  <tr key={item.key}>
                    <td>{item.title}<br /><code>{item.key}</code>
                      {item.limitation && <><br /><small className="campus-muted text-xs">Chưa có cài đặt đầy đủ: {item.limitation}</small></>}</td>
                    <td>{statusLabel(item)}{item.off_reasons.length > 0 && !item.locked ? ` (${item.off_reasons.map(r => reasonText(r, titles)).join("; ")})` : ""}</td>
                    <td>{SOURCE_LABEL[item.configured.source] ?? item.configured.source}</td>
                    <td>{[...item.entry_points.pages.map(p => "/" + p), ...item.entry_points.jobs].join(", ") || "—"}</td>
                    <td>{item.locked ? null : (
                      <button className="fluent-btn-secondary" aria-label={`Đổi ${item.title}`} onClick={e => { opener.current = e.currentTarget; setEditing(item); setPreview(null); setTarget(item.variants.length ? item.variants[0] : String(!item.effective_for_all)); }}>Đổi</button>
                    )}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ))}
        </>
      )}
      {editing && (
        <AccessibleDialog open onClose={close} labelledBy="feature-edit-title"
          className="relative w-full max-w-lg space-y-3 rounded-2xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 text-[var(--text-primary)] shadow-2xl">
          <div ref={dialog} className="space-y-3">
          <h2 id="feature-edit-title" className="text-base font-semibold">Đổi: {editing.title}</h2>
          {editing.limitation && <p role="note">Lưu ý: {editing.limitation}</p>}
          {editing.variants.length ? (
            <select className="fluent-input w-full px-3 py-2" aria-label="Giá trị" value={target} onChange={e => setTarget(e.target.value)}>{editing.variants.map(v => <option key={v}>{v}</option>)}</select>
          ) : (
            <select className="fluent-input w-full px-3 py-2" aria-label="Giá trị" value={target} onChange={e => setTarget(e.target.value)}><option value="true">Bật</option><option value="false">Tắt</option></select>
          )}
          <label className="block text-sm font-medium">Lý do (ít nhất 10 ký tự)
            <input className="fluent-input mt-1 w-full px-3 py-2" value={reason} onChange={e => setReason(e.target.value)} maxLength={300} />
          </label>
          {preview && (
            <div role="status" className="space-y-1 rounded-xl bg-[var(--surface-subtle)] p-3 text-sm">
              <p>Dữ liệu được giữ nguyên.</p>
              {preview.impact.also_off.length > 0 && <p>Cũng bị tắt theo: {preview.impact.also_off.map(k => titles[k] ?? k).join(", ")}</p>}
              {preview.impact.restart_required && <p>Cần khởi động lại để tính năng này được dựng.</p>}
            </div>
          )}
          <div className="flex gap-2">
            {!preview && <button className="fluent-btn-secondary" disabled={busy || reason.trim().length < 10} onClick={() => void startPreview()}>Xem trước</button>}
            {!preview && editing.configured.source === "override" && <button className="fluent-btn-secondary" disabled={busy || reason.trim().length < 10} onClick={() => void startPreview(true)}>Gỡ ghi đè</button>}
            {preview && <button className="fluent-btn-primary" disabled={busy} onClick={() => void confirm()}>Xác nhận</button>}
            <button className="fluent-btn-secondary" onClick={close}>Hủy</button>
          </div>
          </div>
        </AccessibleDialog>
      )}
    </section>
  );
}
