"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Search } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { ResultCount } from "@/components/shared/ResultCount";
import { useT } from "@/lib/i18n";
import { whenText } from "@/lib/vn-date";
import { featuresApi, type FeatureAdminList, type FeatureAudience, type FeatureAuditRow, type FeatureItem, type FeaturePreview } from "../../lib/features-api";
import { ROLE_LABEL } from "../../lib/role-labels";
import { searchKey } from "../knowledge/platform-model";
import { UUID } from "./AdminOverviewPanel";

type Filter = "all" | "off" | "override" | "restart";
const FILTERS: { key: Filter; label: string; has: (item: FeatureItem) => boolean }[] = [
  { key: "all", label: "Tất cả", has: () => true },
  { key: "off", label: "Đang tắt", has: (item) => !item.effective_for_all },
  { key: "override", label: "Quản trị đã đổi", has: (item) => item.configured.source === "override" || !!item.limited },
  { key: "restart", label: "Chờ khởi động lại", has: (item) => item.off_reasons.includes("NOT_WIRED_RESTART_REQUIRED") },
];
const MIN_REASON = 10;
const DAY = 86_400_000;
const PERIODS = [{ days: 0, label: "Đến khi đổi lại" }, { days: 1, label: "Trong 1 ngày" }, { days: 7, label: "Trong 7 ngày" }, { days: 30, label: "Trong 30 ngày" }];

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Không thực hiện được. Thử lại sau.";
}

const SOURCE_LABEL: Record<string, string> = {
  default: "Mặc định", profile: "Theo cấu hình máy chủ", env: "Đặt ở máy chủ", override: "Quản trị đặt", emergency_off: "Tắt khẩn cấp", locked: "Phần lõi, luôn bật",
};
// The registry's areas (campus247/features/registry.py AREAS) as section titles; a test holds the two together.
export const AREA_LABEL: Record<string, string> = {
  core: "Lõi hệ thống", chat: "Trò chuyện", assistant: "Trợ lý cá nhân", services: "Dịch vụ học vụ", campus: "Khuôn viên", learning: "Học liệu",
  knowledge: "Nguồn tài liệu", admin: "Quản trị", web: "Giao diện", ai: "Trí tuệ nhân tạo", announcements: "Thông báo", policy: "Quy chế",
  agent: "Trợ lý làm thủ tục", proactive: "Nhắc việc", input: "Nhập liệu", output: "Đầu ra", identity: "Danh tính", notifications: "Hộp thư",
  tickets: "Yêu cầu hỗ trợ", rooms: "Phòng học", schedule: "Lịch học", reminders: "Nhắc lịch", ops: "Vận hành",
  training: "Phòng Đào tạo", classes: "Lớp học phần", grades: "Điểm", account: "Tài khoản", advising: "Cố vấn học tập", exams: "Thi",
};
const VARIANT_LABEL: Record<string, string> = { off: "Tắt", shadow: "Chạy ngầm để so sánh", on: "Bật" };

/** The server's reason codes ("DEPENDENCY_OFF:chat.assistant") in words; a code we do not know stays readable, never raw. */
export function reasonText(code: string, titles: Record<string, string> = {}): string {
  const [kind, detail] = code.split(":", 2);
  switch (kind) {
    case "CONFIGURED_OFF": return "đang đặt tắt";
    case "EMERGENCY_OFF": return "tắt khẩn cấp";
    case "AUDIENCE_EXCLUDED": return "chỉ bật cho một nhóm";
    case "NOT_WIRED_RESTART_REQUIRED": return "cần khởi động lại";
    case "DEPENDENCY_OFF": return `cần “${titles[detail] ?? detail}”, đang tắt`;
    case "SYSTEM_STATE": return "hệ thống chưa sẵn sàng";
    default: return "tắt vì lý do khác";
  }
}

const valueText = (value: unknown): string => value === true ? "Bật" : value === false ? "Tắt" : typeof value === "string" ? VARIANT_LABEL[value] ?? value : "Mặc định";
/** "Sinh viên", "5 tài khoản", "20% người dùng": whom a change is for. */
export function audienceText({ roles = [], subjects = [], percent }: FeatureAudience): string {
  return [roles.map((role) => role === "GUEST" ? "khách chưa đăng nhập" : ROLE_LABEL[role] ?? role).join(", "), subjects.length ? `${subjects.length} tài khoản` : "",
    percent !== undefined ? `${percent}% người dùng` : ""].filter(Boolean).join(", ");
}
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export function FeatureFlagsPanel() {
  const t = useT();
  const [data, setData] = useState<FeatureAdminList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"flags" | "history">("flags");
  const [audit, setAudit] = useState<FeatureAuditRow[] | null>(null);
  const [older, setOlder] = useState<number | null>(null);
  const [editing, setEditing] = useState<FeatureItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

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
    if (view !== "history") return;
    featuresApi.audit().then((r) => { setAudit(r.items); setOlder(r.next_cursor); }).catch((e) => setError(errorText(e)));
  }, [view, data?.version]);
  const more = () => featuresApi.audit(older).then((r) => { setAudit((all) => [...(all ?? []), ...r.items]); setOlder(r.next_cursor); }).catch((e) => setError(errorText(e)));

  if (!data) {
    return error ? (
      <div role="alert" className="campus-panel campus-empty-state" data-tone="danger"><AlertTriangle aria-hidden="true" /><h2>Chưa tải được danh sách tính năng</h2><p>{error}</p><button type="button" className="fluent-btn-secondary" onClick={() => void load()}>Thử lại</button></div>
    ) : (
      <div role="status" className="campus-panel"><span className="sr-only">Đang tải danh sách tính năng…</span>{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</div>
    );
  }

  const titles = Object.fromEntries(data.items.map((item) => [item.key, item.title]));
  const needle = searchKey(search.trim());
  const found = data.items.filter((item) => !needle || searchKey(item.title).includes(needle) || item.key.includes(needle));
  const shown = found.filter((item) => !item.locked && FILTERS.find((option) => option.key === filter)!.has(item));
  const locked = filter === "all" ? found.filter((item) => item.locked) : [];
  /** "Tắt" already says that a feature is set to off; only another cause is worth a line. */
  const causes = (item: FeatureItem) => item.off_reasons.filter((code) => code !== "CONFIGURED_OFF").map((code) => reasonText(code, titles)).join("; ");
  const areas = Array.from(new Set(shown.map((item) => item.area)));

  return (
    <section className="adm" aria-label="Các tính năng">
      {error && <p role="alert" className="campus-alert" data-tone="danger"><AlertTriangle size={18} aria-hidden="true" /><span>{error}</span></p>}
      {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
      {data.store_error && <p role="alert" className="campus-alert" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" /><span>Chưa đọc được các thay đổi đã lưu. Hệ thống đang dùng giá trị đã biết lần cuối.</span></p>}

      <div className="adm-switchbar">
        <div className="campus-quick" role="group" aria-label="Xem">
          {FILTERS.map((option) => (
            <button key={option.key} type="button" aria-pressed={view === "flags" && filter === option.key} onClick={() => { setView("flags"); setFilter(option.key); }}>
              {option.label}<small>{data.items.filter(option.has).length}</small>
            </button>
          ))}
        </div>
        <button type="button" className="campus-text-button" aria-pressed={view === "history"} onClick={() => setView(view === "history" ? "flags" : "history")}>{view === "history" ? "Về danh sách tính năng" : "Lịch sử thay đổi"}</button>
        {view === "flags" && <span className="desk-search"><Search size={18} aria-hidden="true" /><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} aria-label="Tìm tính năng" placeholder="Tìm tính năng" /></span>}
      </div>

      <ResultCount count={view === "flags" && (needle || filter !== "all") ? shown.length + locked.length : null} />
      {view === "history" ? (
        <div className="campus-panel">
          {!audit ? <p role="status" className="case-none">Đang tải…</p> : audit.length === 0 ? <p className="case-none">Chưa có thay đổi nào.</p> : (
            <ul className="campus-entries">
              {audit.map((row) => (
                <li key={row.id} className="campus-entry">
                  <div className="campus-entry-what">
                    <strong>{titles[row.key] ?? row.key}</strong>
                    <span>{row.after.removed ? "Trả về mặc định" : `Chuyển sang: ${valueText(row.after.value).toLowerCase()}`}
                      {row.after.audience && audienceText(row.after.audience) && `, chỉ cho ${audienceText(row.after.audience)}`}
                      {row.after.expires_at && `, đến ${whenText(row.after.expires_at, t)}`}. Lý do: {row.reason}</span>
                    <small>{[row.by_name ?? (UUID.test(row.by) ? null : row.by.startsWith("system:") ? "Lệnh chạy trên máy chủ" : row.by), whenText(row.at, t)].filter(Boolean).join(", ")}</small>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {audit && older && <button type="button" className="fluent-btn-secondary adm-more" onClick={() => void more()}>Xem thay đổi cũ hơn</button>}
        </div>
      ) : (
        <>
          {shown.length === 0 && locked.length === 0 && <p className="campus-panel case-none">{needle ? `Không có tính năng nào khớp “${search.trim()}”.` : "Không có tính năng nào ở mục này."}</p>}
          <div className="adm-areas">{areas.map((area) => (
            <section key={area} className="campus-panel adm-flags" aria-labelledby={`area-${area}`}>
              <h2 id={`area-${area}`}>{AREA_LABEL[area] ?? "Khác"}</h2>
              <ul className="campus-entries">
                {shown.filter((item) => item.area === area).map((item) => (
                  <li key={item.key} className="campus-entry">
                    <div className="campus-entry-what">
                      <strong>{item.title}</strong>
                      {causes(item) && <span>{sentence(causes(item))}</span>}
                      {item.limitation && <span>Chưa có cài đặt đầy đủ: {item.limitation}</span>}
                      {item.limited && <span>Đặt riêng cho {audienceText(item.limited.audience)}: {valueText(item.limited.value).toLowerCase()}{item.limited.expires_at ? `, đến ${whenText(item.limited.expires_at, t)}` : ""}</span>}
                      {item.configured.source !== "default" && <small>{SOURCE_LABEL[item.configured.source] ?? item.configured.source}{item.configured.expires_at ? `, đến ${whenText(item.configured.expires_at, t)}` : ""}</small>}
                    </div>
                    <div className="adm-flag-side">
                      <span className="campus-pill" data-tone={item.effective_for_all ? "success" : "neutral"}>{item.effective_for_all ? (item.variants.length ? valueText(item.configured.value) : "Bật") : "Tắt"}</span>
                      <button type="button" className="fluent-btn-secondary" aria-label={`Đổi ${item.title}`} onClick={() => { setNotice(null); setEditing(item); }}>Đổi</button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          ))}</div>
          {locked.length > 0 && (
            <details className="campus-more adm-locked">
              <summary>Luôn bật, không đổi được ({locked.length})</summary>
              <ul>{locked.map((item) => <li key={item.key}>{item.title}</li>)}</ul>
            </details>
          )}
        </>
      )}
      {editing && <ChangeDialog key={editing.key} item={editing} version={data.version} titles={titles} onClose={() => setEditing(null)}
        onDone={async () => { setEditing(null); setNotice(`Đã đổi “${editing.title}”. Dữ liệu của tính năng được giữ nguyên.`); await load(); }} />}
    </section>
  );
}

/** Two steps, as the server asks: say what to change and why, then read what follows from it before it is saved. */
function ChangeDialog({ item, version, titles, onClose, onDone }: { item: FeatureItem; version: number; titles: Record<string, string>; onClose: () => void; onDone: () => Promise<void> }) {
  const options = item.variants.length ? item.variants : ["true", "false"];
  const now = String(item.configured.value);
  const [target, setTarget] = useState(options.find((option) => option !== now) ?? options[0]);
  const t = useT();
  const [reason, setReason] = useState("");
  const [days, setDays] = useState(0);
  const [preview, setPreview] = useState<FeaturePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field?: boolean; text: string } | null>(null);
  const change = item.configured.source === "override" ? item.configured : item.limited;
  const optionText = (option: string) => option === "true" ? "Bật" : option === "false" ? "Tắt" : valueText(option);

  const look = async (remove = false) => {
    if (reason.trim().length < MIN_REASON) { setError({ field: true, text: `Ghi lý do (ít nhất ${MIN_REASON} ký tự).` }); return; }
    try {
      setBusy(true);
      setError(null);
      const value: boolean | string = item.variants.length ? target : target === "true";
      setPreview(await featuresApi.preview(item.key, { value: remove ? undefined : value, reason, expected_version: version, remove,
        ...(!remove && days ? { expires_at: new Date(Date.now() + days * DAY).toISOString() } : {}) }));
    } catch (e) { setError({ text: errorText(e) }); } finally { setBusy(false); }
  };
  const save = async () => {
    if (!preview) return;
    try {
      setBusy(true);
      setError(null);
      await featuresApi.confirm(preview.preview_id, preview.confirmation_token, `ff-${preview.preview_id}`);
      await onDone();
    } catch (e) { setError({ text: errorText(e) }); setBusy(false); }
  };

  return (
    <AccessibleDialog closeOnBackdrop={false} open onClose={onClose} preventClose={busy} labelledBy="feature-edit-title" className="campus-sheet">
      <div className="campus-sheet-head"><h2 id="feature-edit-title">{item.title}</h2></div>
      {preview ? (
        <>
          <p className="campus-sheet-lead">{preview.change.remove ? <>Bỏ thay đổi của quản trị, trở về giá trị đã cấu hình: <strong>{valueText(preview.change.becomes).toLowerCase()}</strong>.</> : <>Chuyển từ <strong>{valueText(preview.change.from).toLowerCase()}</strong> sang <strong>{valueText(preview.change.to).toLowerCase()}</strong>{days ? `, ${PERIODS.find((period) => period.days === days)!.label.toLowerCase()} rồi tự trở về như đã cấu hình` : ""}.</>} Dữ liệu được giữ nguyên.</p>
          <div role="status" className="adm-impact">
            {preview.impact.also_off.length > 0 && <p>Cũng bị tắt theo: {preview.impact.also_off.map((key) => titles[key] ?? key).join(", ")}</p>}
            {preview.impact.restart_required && <p>Cần khởi động lại máy chủ thì thay đổi mới có tác dụng.</p>}
            {preview.impact.also_off.length === 0 && !preview.impact.restart_required && <p>Không ảnh hưởng tính năng nào khác.</p>}
          </div>
          {error && <p role="alert" className="campus-field-error">{error.text}</p>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => { setPreview(null); setError(null); }}>Sửa lại</button>
            <button type="button" className="fluent-btn-primary" disabled={busy} autoFocus onClick={() => void save()}>{busy ? "Đang lưu…" : "Xác nhận đổi"}</button>
          </div>
        </>
      ) : (
        <form noValidate className="campus-form" onSubmit={(event) => { event.preventDefault(); void look(); }}>
          {item.limitation && <p role="note" className="campus-alert" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" /><span>{item.limitation}</span></p>}
          {change && <p role="note" className="campus-note">{item.limited ? `Đang đặt riêng cho ${audienceText(item.limited.audience)}. Lưu thay đổi mới sẽ thay cho cài đặt này, với mọi người.` : "Quản trị đang đặt giá trị này."}{change.reason ? ` Lý do lần trước: ${change.reason}` : ""}{change.expires_at ? ` (đến ${whenText(change.expires_at, t)})` : ""}</p>}
          <fieldset className="desk-outcome">
            <legend>Chuyển sang</legend>
            <div className="campus-options">
              {options.map((option) => <label key={option}><input type="radio" name="feature-value" value={option} checked={target === option} onChange={() => setTarget(option)} />{optionText(option)}</label>)}
            </div>
          </fieldset>
          <div className="campus-field">
            <label htmlFor="feature-period">Áp dụng</label>
            <select id="feature-period" value={days} onChange={(event) => setDays(Number(event.target.value))}>{PERIODS.map((period) => <option key={period.days} value={period.days}>{period.label}</option>)}</select>
          </div>
          <div className="campus-field">
            <label htmlFor="feature-reason">Lý do</label>
            <input id="feature-reason" value={reason} onChange={(event) => { setReason(event.target.value); setError(null); }} maxLength={300} aria-invalid={error?.field || undefined} />
            <small>Ghi vào lịch sử thay đổi để người sau hiểu.</small>
            {error && <p role="alert" className="campus-field-error">{error.text}</p>}
          </div>
          <details className="campus-more">
            <summary>Thông tin kỹ thuật</summary>
            <dl className="campus-facts">
              <div><dt>Mã</dt><dd>{item.key}</dd></div>
              <div><dt>Giá trị hiện tại</dt><dd>{valueText(item.configured.value)}, {(SOURCE_LABEL[item.configured.source] ?? item.configured.source).toLowerCase()}</dd></div>
              {item.depends_on.length > 0 && <div><dt>Cần có</dt><dd>{item.depends_on.map((key) => titles[key] ?? key).join(", ")}</dd></div>}
              {item.entry_points.pages.length > 0 && <div><dt>Trang</dt><dd>{item.entry_points.pages.map((page) => `/${page}`).join(", ")}</dd></div>}
              {item.entry_points.jobs.length > 0 && <div><dt>Việc chạy nền</dt><dd>{item.entry_points.jobs.join(", ")}</dd></div>}
            </dl>
            {change && <button type="button" className="campus-text-button" disabled={busy} onClick={() => void look(true)}>Trả về mặc định</button>}
          </details>
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onClose}>Quay lại</button>
            <button type="submit" className="fluent-btn-primary" disabled={busy}>{busy ? "Đang kiểm tra…" : "Xem ảnh hưởng"}</button>
          </div>
        </form>
      )}
    </AccessibleDialog>
  );
}
