import React from "react";

/** Vietnamese names for the keys that records carry most often; anything else is turned from snake_case into words. */
const KEY_LABELS: Record<string, string> = {
  ma_nguoi_thuc_hien: "Mã người thực hiện", ma_doi_tuong: "Mã đối tượng", actor_id: "Người thực hiện", id: "Mã",
  status: "Trạng thái", reason: "Lý do", note: "Ghi chú", title: "Tiêu đề", name: "Tên", code: "Mã", kind: "Loại",
  decision: "Quyết định", revision: "Phiên bản", version: "Phiên bản", created_at: "Tạo lúc", updated_at: "Cập nhật lúc",
  starts_at: "Bắt đầu", ends_at: "Kết thúc", room_id: "Phòng", room_code: "Mã phòng", ticket_id: "Hồ sơ", case_id: "Hồ sơ",
  student_id: "Sinh viên", recipient: "Người nhận", recipients: "Người nhận", audience: "Đối tượng nhận", count: "Số lượng",
  enabled: "Bật", flag: "Cờ tính năng", from: "Từ", to: "Đến", unit: "Đơn vị", role: "Vai trò", roles: "Vai trò",
  summary: "Tóm tắt", text: "Nội dung", body: "Nội dung", message: "Nội dung", source: "Nguồn", locator: "Vị trí nguồn",
  items: "Các mục", total: "Tổng", warnings: "Cảnh báo", missing: "Còn thiếu", payload: "Dữ liệu gửi đi",
};

export function detailLabel(key: string): string {
  if (KEY_LABELS[key]) return KEY_LABELS[key];
  const words = key.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_-]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : key;
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

function scalar(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (typeof value === "string" && ISO_DATE.test(value)) {
    const d = new Date(value);
    if (!Number.isNaN(d.getTime())) return d.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
  }
  return String(value);
}

function Value({ value, depth }: { value: unknown; depth: number }) {
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-[var(--text-secondary)]">Không có</span>;
    if (value.every((v) => v === null || typeof v !== "object")) return <>{value.map(scalar).join(", ")}</>;
    return <ol className="list-decimal space-y-2 pl-5">{value.map((v, i) => <li key={i}><Value value={v} depth={depth + 1} /></li>)}</ol>;
  }
  if (value && typeof value === "object") {
    if (depth >= 3) return <code className="break-all text-xs">{JSON.stringify(value)}</code>;
    return <DetailList data={value as Record<string, unknown>} depth={depth + 1} />;
  }
  return <>{scalar(value)}</>;
}

/**
 * A record (audit detail, preview payload, result) shown as labelled lines instead of raw JSON, so a person can read it.
 * Nested objects indent; long free text wraps.
 */
export function DetailList({ data, depth = 0, className = "" }: { data: Record<string, unknown>; depth?: number; className?: string }) {
  const entries = Object.entries(data ?? {}).filter(([, v]) => v !== undefined);
  if (entries.length === 0) return <p className="text-xs text-[var(--text-secondary)]">Không có thông tin thêm.</p>;
  return (
    <dl data-detail-list className={`grid gap-x-4 gap-y-1.5 text-xs sm:grid-cols-[minmax(8rem,max-content)_1fr] ${depth ? "border-l-2 border-[var(--border-color)] pl-3" : ""} ${className}`}>
      {entries.map(([key, value]) => (
        <React.Fragment key={key}>
          <dt className="font-medium text-[var(--text-secondary)]">{detailLabel(key)}</dt>
          <dd className="min-w-0 whitespace-pre-wrap break-words text-[var(--text-primary)]"><Value value={value} depth={depth} /></dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
